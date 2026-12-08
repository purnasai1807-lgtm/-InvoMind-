"""
LangGraph Multi-Agent Invoice Processing Pipeline (Phases 8 & 9).

Orchestrates:
1. Data Extraction (PyMuPDF / OpenCV + Tesseract)
2. Agent 1 – ClassificationAgent (Ollama with rule-based fallback)
3. Agent 4 – DuplicateDetectionAgent (runs before final validation so duplicates fail validation!)
4. Agent 3 – ValidationAgent
5. Agent 5 – FraudAnomalyAgent
6. Agent 6 – ApprovalAgent (routes to authorized reviewer / creates pending workflow)
"""

from typing import Any, Callable, TypedDict

try:
    from langgraph.graph import END, START, StateGraph
except ImportError:
    # Pure-Python directed state graph fallback when native C-extensions (e.g. ormsgpack)
    # are blocked by host OS Application Control policies.
    START = "__start__"
    END = "__end__"

    class _CompiledFallbackGraph:
        def __init__(
            self,
            nodes: dict[str, Callable[[dict[str, Any]], dict[str, Any]]],
            edges: dict[str, str],
        ) -> None:
            self._nodes = nodes
            self._edges = edges

        def invoke(self, initial_state: dict[str, Any]) -> dict[str, Any]:
            state = dict(initial_state)
            current = self._edges.get(START, END)
            visited = 0
            while current != END and visited < 50:
                visited += 1
                updates = self._nodes[current](state)
                if updates:
                    state.update(updates)
                current = self._edges.get(current, END)
            return state

    class StateGraph:  # type: ignore[no-redef]
        """Minimal LangGraph-compatible directed state graph."""

        def __init__(self, _state_schema: Any) -> None:
            self._nodes: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {}
            self._edges: dict[str, str] = {}

        def add_node(self, name: str, fn: Callable[[dict[str, Any]], dict[str, Any]]) -> None:
            self._nodes[name] = fn

        def add_edge(self, src: str, dst: str) -> None:
            self._edges[src] = dst

        def compile(self) -> _CompiledFallbackGraph:
            return _CompiledFallbackGraph(self._nodes, self._edges)
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.invoice_agents import (
    ApprovalAgent,
    ClassificationAgent,
    DuplicateDetectionAgent,
    FraudAnomalyAgent,
    ValidationAgent,
)
from app.agents.schemas import (
    AgentExecutionResponse,
    AnomalyAgentInput,
    AnomalyAgentOutput,
    ApprovalAgentInput,
    ApprovalAgentOutput,
    ClassificationInput,
    ClassificationOutput,
    DuplicateAgentInput,
    DuplicateAgentOutput,
    PipelineRunResponse,
    ValidationAgentInput,
    ValidationAgentOutput,
)
from app.api.dependencies import RequestContextMeta
from app.core.config import Settings
from app.core.exceptions import BadRequestException, NotFoundException
from app.db.models.analysis import AgentExecution
from app.db.models.invoice import ExtractedInvoiceData, Invoice
from app.db.models.system import Notification
from app.db.models.user import User
from app.db.models.workflow import ApprovalHistory, ApprovalWorkflow
from app.repositories.audit_repository import AuditLogRepository
from app.repositories.invoice_repository import InvoiceRepository
from app.services.extraction_service import InvoiceExtractionService


class PipelineGraphState(TypedDict, total=False):
    invoice_id: int
    organization_id: int
    raw_text: str
    document_type: str
    vendor_name: str | None
    vendor_gstin: str | None
    confidence_score: float
    total_amount_str: str
    classification: dict[str, Any]
    duplicate: dict[str, Any]
    validation: dict[str, Any]
    anomaly: dict[str, Any]
    approval: dict[str, Any]
    execution_ids: list[int]


class InvoiceAgentPipeline:
    """Executes the full LangGraph multi-agent workflow for a single invoice."""

    def __init__(self, db: Session, settings: Settings) -> None:
        self.db = db
        self.settings = settings
        self.invoices = InvoiceRepository(db)
        self.audit = AuditLogRepository(db)

    def run(
        self,
        current_user: User,
        invoice_id: int,
        *,
        meta: RequestContextMeta,
        organization_id: int | None = None,
    ) -> PipelineRunResponse:
        org_id = (
            current_user.organization_id
            if current_user.organization_id is not None
            else organization_id
        )
        if org_id is None:
            raise BadRequestException(
                "Super Admin must specify `organization_id` to run the agent pipeline."
            )

        invoice = self.invoices.get_by_id_for_org(invoice_id, org_id, include_children=True)
        if invoice is None:
            raise NotFoundException(f"Invoice {invoice_id} was not found.")

        # Step 1: Extract document text & structured fields via Phase 5 processor
        extraction_resp = InvoiceExtractionService(self.db, self.settings).extract_invoice(
            current_user, invoice_id, meta=meta, organization_id=org_id
        )
        latest_ext = self.db.scalar(
            select(ExtractedInvoiceData)
            .where(ExtractedInvoiceData.id == extraction_resp.id)
        )
        refreshed_inv = self.invoices.get_by_id_for_org(invoice_id, org_id, include_children=True)
        assert refreshed_inv is not None

        execution_ids: list[int] = []

        # Define LangGraph nodes
        def node_classify(state: PipelineGraphState) -> PipelineGraphState:
            agent = ClassificationAgent(self.db, self.settings)
            out, exec_rec = agent.execute(
                ClassificationInput(
                    invoice_id=state["invoice_id"],
                    document_type=state["document_type"],
                    raw_text=state["raw_text"],
                    vendor_name=state.get("vendor_name"),
                    vendor_gstin=state.get("vendor_gstin"),
                ),
                organization_id=org_id,
                invoice_id=invoice_id,
            )
            execution_ids.append(exec_rec.id)
            return {"classification": out.model_dump()}

        def node_duplicate(state: PipelineGraphState) -> PipelineGraphState:
            agent = DuplicateDetectionAgent(self.db, self.settings, actor_user=current_user)
            out, exec_rec = agent.execute(
                DuplicateAgentInput(invoice_id=invoice_id, organization_id=org_id),
                organization_id=org_id,
                invoice_id=invoice_id,
            )
            execution_ids.append(exec_rec.id)
            return {"duplicate": out.model_dump()}

        def node_validate(state: PipelineGraphState) -> PipelineGraphState:
            agent = ValidationAgent(self.db, self.settings, actor_user=current_user)
            out, exec_rec = agent.execute(
                ValidationAgentInput(invoice_id=invoice_id, organization_id=org_id),
                organization_id=org_id,
                invoice_id=invoice_id,
            )
            execution_ids.append(exec_rec.id)
            return {"validation": out.model_dump()}

        def node_anomaly(state: PipelineGraphState) -> PipelineGraphState:
            agent = FraudAnomalyAgent(self.db, self.settings, actor_user=current_user)
            out, exec_rec = agent.execute(
                AnomalyAgentInput(invoice_id=invoice_id, organization_id=org_id),
                organization_id=org_id,
                invoice_id=invoice_id,
            )
            execution_ids.append(exec_rec.id)
            return {"anomaly": out.model_dump()}

        def node_approval_route(state: PipelineGraphState) -> PipelineGraphState:
            inv_now = self.invoices.get_by_id_for_org(invoice_id, org_id, include_children=False)
            assert inv_now is not None
            val_out = state["validation"]
            dup_out = state["duplicate"]
            anom_out = state["anomaly"]

            agent = ApprovalAgent(self.db, self.settings)
            out, exec_rec = agent.execute(
                ApprovalAgentInput(
                    invoice_id=invoice_id,
                    organization_id=org_id,
                    total_amount=inv_now.total_amount,
                    validation_status=val_out["validation_status"],
                    duplicate_status=dup_out["status"],
                    anomaly_risk_score=anom_out["risk_score"],
                    confidence_score=val_out["confidence_score"],
                ),
                organization_id=org_id,
                invoice_id=invoice_id,
            )
            execution_ids.append(exec_rec.id)
            return {"approval": out.model_dump()}

        graph_builder = StateGraph(PipelineGraphState)
        graph_builder.add_node("classify", node_classify)
        graph_builder.add_node("duplicate", node_duplicate)
        graph_builder.add_node("validate", node_validate)
        graph_builder.add_node("anomaly", node_anomaly)
        graph_builder.add_node("route_approval", node_approval_route)

        graph_builder.add_edge(START, "classify")
        graph_builder.add_edge("classify", "duplicate")
        graph_builder.add_edge("duplicate", "validate")
        graph_builder.add_edge("validate", "anomaly")
        graph_builder.add_edge("anomaly", "route_approval")
        graph_builder.add_edge("route_approval", END)

        compiled_graph = graph_builder.compile()

        doc_type = (
            refreshed_inv.documents[-1].document_type if refreshed_inv.documents else "unknown"
        )
        final_state = compiled_graph.invoke(
            {
                "invoice_id": invoice_id,
                "organization_id": org_id,
                "raw_text": (latest_ext.raw_text if latest_ext else "") or "",
                "document_type": doc_type,
                "vendor_name": latest_ext.vendor_name if latest_ext else None,
                "vendor_gstin": latest_ext.vendor_gstin if latest_ext else None,
                "confidence_score": extraction_resp.confidence_score,
            }
        )

        # Create/update ApprovalWorkflow in pending review state (never auto-approve!)
        approval_out = ApprovalAgentOutput(**final_state["approval"])
        val_out = ValidationAgentOutput(**final_state["validation"])
        dup_out = DuplicateAgentOutput(**final_state["duplicate"])
        anom_out = AnomalyAgentOutput(**final_state["anomaly"])
        class_out = ClassificationOutput(**final_state["classification"])

        workflow = self.db.scalar(
            select(ApprovalWorkflow).where(
                ApprovalWorkflow.invoice_id == invoice_id,
                ApprovalWorkflow.organization_id == org_id,
            )
        )
        if workflow is None:
            workflow = ApprovalWorkflow(
                organization_id=org_id,
                invoice_id=invoice_id,
                assigned_reviewer_id=approval_out.assigned_reviewer_id,
                status="pending",
                required_role=approval_out.required_role,
                priority=approval_out.priority,
                auto_routed_reason=approval_out.routing_reason,
            )
            self.db.add(workflow)
            self.db.flush()
            self.db.add(
                ApprovalHistory(
                    organization_id=org_id,
                    workflow_id=workflow.id,
                    invoice_id=invoice_id,
                    actor_user_id=current_user.id,
                    action="assigned",
                    previous_status=None,
                    new_status="pending",
                    comment=approval_out.routing_reason,
                )
            )
        else:
            workflow.assigned_reviewer_id = approval_out.assigned_reviewer_id
            workflow.required_role = approval_out.required_role
            workflow.priority = approval_out.priority
            workflow.auto_routed_reason = approval_out.routing_reason
            if workflow.status not in ("approved", "rejected"):
                workflow.status = "pending"

        # Update invoice status cleanly
        needs_manual = (
            val_out.requires_manual_review
            or dup_out.status != "no_duplicate"
            or anom_out.requires_manual_review
        )
        refreshed_inv.requires_manual_review = needs_manual
        if dup_out.status == "confirmed_duplicate":
            refreshed_inv.status = "duplicate_flagged"
        elif val_out.validation_status == "failed":
            refreshed_inv.status = "validation_failed"
        else:
            refreshed_inv.status = "pending_review"
        refreshed_inv.current_stage = "approval_routing"

        if approval_out.assigned_reviewer_id:
            self.db.add(
                Notification(
                    organization_id=org_id,
                    user_id=approval_out.assigned_reviewer_id,
                    invoice_id=invoice_id,
                    notification_type="approval_assigned",
                    title=f"Invoice #{invoice_id} assigned for review",
                    message=approval_out.routing_reason,
                )
            )

        self.audit.log_event(
            action="invoice.pipeline_completed",
            resource_type="invoice",
            resource_id=invoice_id,
            organization_id=org_id,
            user_id=current_user.id,
            ip_address=meta.ip_address,
            user_agent=meta.user_agent,
            request_id=meta.request_id,
            details={
                "final_status": refreshed_inv.status,
                "agent_count": len(execution_ids),
                "risk_level": anom_out.risk_level,
            },
        )
        self.db.commit()

        exec_rows = list(
            self.db.scalars(
                select(AgentExecution)
                .where(AgentExecution.id.in_(execution_ids))
                .order_by(AgentExecution.id.asc())
            ).all()
        )
        return PipelineRunResponse(
            invoice_id=invoice_id,
            final_invoice_status=refreshed_inv.status,
            requires_manual_review=needs_manual,
            classification=class_out,
            validation=val_out,
            duplicate=dup_out,
            anomaly=anom_out,
            approval_routing=approval_out,
            agent_executions=[AgentExecutionResponse.model_validate(e) for e in exec_rows],
        )

    def list_agent_executions(
        self,
        current_user: User,
        invoice_id: int,
        *,
        organization_id: int | None = None,
    ) -> list[AgentExecutionResponse]:
        org_id = (
            current_user.organization_id
            if current_user.organization_id is not None
            else organization_id
        )
        if org_id is None:
            raise BadRequestException("Super Admin must specify `organization_id`.")

        if self.invoices.get_by_id_for_org(invoice_id, org_id, include_children=False) is None:
            raise NotFoundException(f"Invoice {invoice_id} was not found.")

        rows = list(
            self.db.scalars(
                select(AgentExecution)
                .where(
                    AgentExecution.invoice_id == invoice_id,
                    AgentExecution.organization_id == org_id,
                )
                .order_by(AgentExecution.id.asc())
            ).all()
        )
        return [AgentExecutionResponse.model_validate(r) for r in rows]
