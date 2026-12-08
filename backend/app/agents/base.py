"""
Base Agent abstraction with retry handling, rule-based fallback, and DB execution logging.

Why this file exists:
- Every one of our 8 agents follows the exact same execution discipline:
  1. Receive a validated Pydantic input schema.
  2. Attempt AI/primary execution with configurable retries (`AI_MAX_RETRIES`).
  3. Automatically fall back to deterministic rule-based logic if AI is offline.
  4. Record execution duration, model used, fallback flag, and output into
     `agent_executions` for complete observability.
"""

from abc import ABC, abstractmethod
import time
from typing import Generic, TypeVar

from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.logging import get_logger
from app.db.base import utc_now
from app.db.models.analysis import AgentExecution

InputT = TypeVar("InputT", bound=BaseModel)
OutputT = TypeVar("OutputT", bound=BaseModel)

logger = get_logger(__name__)


class BaseAgent(ABC, Generic[InputT, OutputT]):
    """Abstract base class for all InvoMind agents."""

    agent_name: str = "BaseAgent"

    def __init__(self, db: Session, settings: Settings) -> None:
        self.db = db
        self.settings = settings

    @abstractmethod
    def run_primary(self, agent_input: InputT) -> tuple[OutputT, str]:
        """
        Attempt primary execution (e.g., local Ollama LLM or core engine).

        Returns:
            `(output_schema, model_used_label)`
        """

    def run_fallback(self, agent_input: InputT) -> tuple[OutputT, str]:
        """
        Deterministic rule-based fallback used if `run_primary` fails or AI is offline.
        Override in AI-powered agents.
        """
        raise NotImplementedError(f"{self.agent_name} does not implement fallback.")

    def execute(
        self,
        agent_input: InputT,
        *,
        organization_id: int,
        invoice_id: int | None = None,
    ) -> tuple[OutputT, AgentExecution]:
        """
        Run the agent with retries, fallback, and full audit logging in `agent_executions`.
        """
        started_at = utc_now()
        start_clock = time.perf_counter()
        max_attempts = max(1, 1 + self.settings.AI_MAX_RETRIES)

        last_error: str | None = None
        used_fallback = False
        model_used = "rule_based_fallback"
        status_label = "completed"
        output: OutputT | None = None
        attempts_made = 0

        for attempt in range(1, max_attempts + 1):
            attempts_made = attempt
            try:
                output, model_used = self.run_primary(agent_input)
                break
            except Exception as exc:
                last_error = f"{type(exc).__name__}: {exc}"
                logger.warning(
                    "Agent %s attempt %d/%d failed (%s)",
                    self.agent_name,
                    attempt,
                    max_attempts,
                    type(exc).__name__,
                )

        if output is None:
            try:
                output, model_used = self.run_fallback(agent_input)
                used_fallback = True
                status_label = "fallback_used"
            except Exception as fallback_exc:
                duration_ms = round((time.perf_counter() - start_clock) * 1000, 2)
                failed_exec = AgentExecution(
                    organization_id=organization_id,
                    invoice_id=invoice_id,
                    agent_name=self.agent_name,
                    execution_status="failed",
                    model_used=None,
                    used_fallback=True,
                    input_payload=agent_input.model_dump(mode="json"),
                    output_payload=None,
                    error_message=f"Primary: {last_error} | Fallback: {fallback_exc}",
                    attempt_count=attempts_made,
                    duration_ms=duration_ms,
                    started_at=started_at,
                    completed_at=utc_now(),
                )
                self.db.add(failed_exec)
                self.db.flush()
                raise

        duration_ms = round((time.perf_counter() - start_clock) * 1000, 2)
        exec_record = AgentExecution(
            organization_id=organization_id,
            invoice_id=invoice_id,
            agent_name=self.agent_name,
            execution_status=status_label,
            model_used=model_used,
            used_fallback=used_fallback,
            input_payload=agent_input.model_dump(mode="json"),
            output_payload=output.model_dump(mode="json"),
            error_message=last_error if used_fallback else None,
            attempt_count=attempts_made,
            duration_ms=duration_ms,
            started_at=started_at,
            completed_at=utc_now(),
        )
        self.db.add(exec_record)
        self.db.flush()
        return output, exec_record
