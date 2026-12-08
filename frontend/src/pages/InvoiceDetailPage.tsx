import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { Link, useParams } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  Cpu,
  Download,
  Eye,
  EyeOff,
  FileSearch,
  PlugZap,
  Plus,
  RefreshCw,
  ShieldAlert,
  Trash2,
  Wrench,
} from 'lucide-react';
import { apiDownloadBlob, apiRequest, ApiClientError } from '../api/client';
import { useAuth } from '../context/AuthContext';
import type {
  AgentExecutionResponse,
  AnomalyResultResponse,
  ApprovalWorkflowResponse,
  DuplicateCheckResponse,
  ERPSyncStatusSummaryResponse,
  ExtractionResponse,
  InvoiceDetailResponse,
  Paginated,
  ProcessingStatusResponse,
  ValidationResponse,
  VendorResponse,
} from '../types/api';
import { Badge } from '../components/ui/Badge';
import { Card } from '../components/ui/Card';
import { Spinner } from '../components/ui/Spinner';
import { useToast } from '../components/ui/Toast';
import { formatCurrency, formatDateTime, formatShortDate } from '../utils/format';

interface EditableLineItem {
  line_number: number;
  description: string;
  hsn_sac_code: string;
  quantity: string;
  unit_price: string;
  tax_percentage: string;
  cgst_amount: string;
  sgst_amount: string;
  igst_amount: string;
  line_total: string;
}

type DetailTab = 'overview' | 'validation' | 'anomalies' | 'agents' | 'approval_erp';

export function InvoiceDetailPage() {
  const { invoiceId } = useParams<{ invoiceId: string }>();
  const idNum = Number(invoiceId);
  const { activeOrganizationId, hasPermission } = useAuth();
  const { notifyError, notifySuccess } = useToast();

  const [activeTab, setActiveTab] = useState<DetailTab>('overview');
  const [invoice, setInvoice] = useState<InvoiceDetailResponse | null>(null);
  const [procStatus, setProcStatus] = useState<ProcessingStatusResponse | null>(null);
  const [extraction, setExtraction] = useState<ExtractionResponse | null>(null);
  const [validation, setValidation] = useState<ValidationResponse | null>(null);
  const [duplicates, setDuplicates] = useState<DuplicateCheckResponse[]>([]);
  const [anomaly, setAnomaly] = useState<AnomalyResultResponse | null>(null);
  const [agents, setAgents] = useState<AgentExecutionResponse[]>([]);
  const [workflow, setWorkflow] = useState<ApprovalWorkflowResponse | null>(null);
  const [erpStatus, setErpStatus] = useState<ERPSyncStatusSummaryResponse | null>(null);
  const [vendors, setVendors] = useState<VendorResponse[]>([]);
  const [loading, setLoading] = useState(true);
  const [actionBusy, setActionBusy] = useState(false);

  // Manual correction form fields
  const [editInvNum, setEditInvNum] = useState('');
  const [editPoNum, setEditPoNum] = useState('');
  const [editInvDate, setEditInvDate] = useState('');
  const [editDueDate, setEditDueDate] = useState('');
  const [editVendorId, setEditVendorId] = useState('');
  const [editSubtotal, setEditSubtotal] = useState('');
  const [editCgst, setEditCgst] = useState('');
  const [editSgst, setEditSgst] = useState('');
  const [editIgst, setEditIgst] = useState('');
  const [editTotalTax, setEditTotalTax] = useState('');
  const [editTotal, setEditTotal] = useState('');
  const [editTerms, setEditTerms] = useState('');
  const [editCorrectionNote, setEditCorrectionNote] = useState('');
  const [editItems, setEditItems] = useState<EditableLineItem[]>([]);

  // Inline document preview state
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [previewMime, setPreviewMime] = useState<string>('');
  const [previewLoading, setPreviewLoading] = useState(false);

  // Duplicate resolve & Approval decision comments
  const [dupResChoice, setDupResChoice] = useState<'not_duplicate' | 'confirmed_duplicate'>(
    'not_duplicate'
  );
  const [dupResNotes, setDupResNotes] = useState('');
  const [decisionComment, setDecisionComment] = useState('');

  const orgParam = activeOrganizationId ? { organization_id: activeOrganizationId } : {};

  const safeOptional = async <T,>(fn: () => Promise<T>): Promise<T | null> => {
    try {
      return await fn();
    } catch {
      return null;
    }
  };

  const loadAll = useCallback(async () => {
    if (!idNum) return;
    setLoading(true);
    try {
      const [
        invRes,
        stRes,
        extRes,
        valRes,
        dupRes,
        anomRes,
        agRes,
        wfRes,
        erpRes,
        vendRes,
      ] = await Promise.all([
        apiRequest<InvoiceDetailResponse>(`/api/v1/invoices/${idNum}`, { params: orgParam }),
        apiRequest<ProcessingStatusResponse>(`/api/v1/invoices/${idNum}/status`, { params: orgParam }),
        safeOptional(() =>
          apiRequest<ExtractionResponse>(`/api/v1/invoices/${idNum}/extraction`, { params: orgParam })
        ),
        safeOptional(() =>
          apiRequest<ValidationResponse>(`/api/v1/invoices/${idNum}/validation`, { params: orgParam })
        ),
        safeOptional(() =>
          apiRequest<DuplicateCheckResponse[]>(`/api/v1/invoices/${idNum}/duplicates`, {
            params: orgParam,
          })
        ),
        safeOptional(() =>
          apiRequest<AnomalyResultResponse>(`/api/v1/invoices/${idNum}/anomalies`, {
            params: orgParam,
          })
        ),
        safeOptional(() =>
          apiRequest<AgentExecutionResponse[]>(`/api/v1/invoices/${idNum}/agents`, {
            params: orgParam,
          })
        ),
        safeOptional(() =>
          apiRequest<ApprovalWorkflowResponse>(`/api/v1/approvals/${idNum}/history`, {
            params: orgParam,
          })
        ),
        safeOptional(() =>
          apiRequest<ERPSyncStatusSummaryResponse>(`/api/v1/erp/sync-status/${idNum}`, {
            params: orgParam,
          })
        ),
        safeOptional(() =>
          apiRequest<Paginated<VendorResponse>>('/api/v1/vendors', {
            params: { page: 1, page_size: 100, ...orgParam },
          })
        ),
      ]);

      setInvoice(invRes);
      setProcStatus(stRes);
      setExtraction(extRes);
      setValidation(valRes);
      setDuplicates(dupRes ?? []);
      setAnomaly(anomRes);
      setAgents(agRes ?? []);
      setWorkflow(wfRes);
      setErpStatus(erpRes);
      setVendors(vendRes?.items ?? []);

      // Sync editable correction fields
      setEditInvNum(invRes.invoice_number ?? '');
      setEditPoNum(invRes.purchase_order_number ?? '');
      setEditInvDate(invRes.invoice_date ?? '');
      setEditDueDate(invRes.due_date ?? '');
      setEditVendorId(invRes.vendor_id ? String(invRes.vendor_id) : '');
      setEditSubtotal(invRes.subtotal_amount ?? '0.00');
      setEditCgst(invRes.cgst_amount ?? '0.00');
      setEditSgst(invRes.sgst_amount ?? '0.00');
      setEditIgst(invRes.igst_amount ?? '0.00');
      setEditTotalTax(invRes.total_tax_amount ?? '0.00');
      setEditTotal(invRes.total_amount ?? '0.00');
      setEditTerms(invRes.payment_terms ?? '');
      setEditItems(
        invRes.items.map((it) => ({
          line_number: it.line_number,
          description: it.description,
          hsn_sac_code: it.hsn_sac_code ?? '',
          quantity: it.quantity,
          unit_price: it.unit_price,
          tax_percentage: it.tax_percentage,
          cgst_amount: it.cgst_amount,
          sgst_amount: it.sgst_amount,
          igst_amount: it.igst_amount,
          line_total: it.line_total,
        }))
      );
    } catch (err) {
      notifyError(err instanceof ApiClientError ? err.message : 'Unable to load invoice details.');
    } finally {
      setLoading(false);
    }
  }, [idNum, activeOrganizationId, notifyError]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  useEffect(() => {
    return () => {
      if (previewUrl) URL.revokeObjectURL(previewUrl);
    };
  }, [previewUrl]);

  const handleTogglePreview = async (docId: number, mimeType: string) => {
    if (previewUrl) {
      URL.revokeObjectURL(previewUrl);
      setPreviewUrl(null);
      setPreviewMime('');
      return;
    }
    setPreviewLoading(true);
    try {
      const { blob } = await apiDownloadBlob(
        `/api/v1/invoices/${idNum}/documents/${docId}/download`,
        orgParam
      );
      const url = URL.createObjectURL(blob);
      setPreviewMime(mimeType);
      setPreviewUrl(url);
    } catch (err) {
      notifyError(err instanceof ApiClientError ? err.message : 'Unable to load preview.');
    } finally {
      setPreviewLoading(false);
    }
  };

  const runAction = async (label: string, fn: () => Promise<unknown>) => {
    setActionBusy(true);
    try {
      await fn();
      notifySuccess(`${label} completed.`);
      await loadAll();
    } catch (err) {
      notifyError(err instanceof ApiClientError ? err.message : `${label} failed.`);
    } finally {
      setActionBusy(false);
    }
  };

  const handleDownload = async (docId: number) => {
    try {
      const { blob, filename } = await apiDownloadBlob(
        `/api/v1/invoices/${idNum}/documents/${docId}/download`,
        orgParam
      );
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = filename;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      notifyError(err instanceof ApiClientError ? err.message : 'Download failed.');
    }
  };

  const handleSaveCorrections = async (e: FormEvent) => {
    e.preventDefault();
    await runAction('Invoice manual correction', () =>
      apiRequest(`/api/v1/invoices/${idNum}`, {
        method: 'PATCH',
        params: orgParam,
        body: {
          invoice_number: editInvNum.trim() || undefined,
          purchase_order_number: editPoNum.trim() || undefined,
          invoice_date: editInvDate || undefined,
          due_date: editDueDate || undefined,
          vendor_id: editVendorId ? Number(editVendorId) : undefined,
          subtotal_amount: editSubtotal || undefined,
          cgst_amount: editCgst || undefined,
          sgst_amount: editSgst || undefined,
          igst_amount: editIgst || undefined,
          total_tax_amount: editTotalTax || undefined,
          total_amount: editTotal || undefined,
          payment_terms: editTerms.trim() || undefined,
          correction_note: editCorrectionNote.trim() || undefined,
          items: editItems
            .filter((it) => it.description.trim().length > 0)
            .map((it, idx) => ({
              line_number: idx + 1,
              description: it.description.trim(),
              hsn_sac_code: it.hsn_sac_code.trim() || null,
              quantity: it.quantity || '1.000',
              unit_price: it.unit_price || '0.00',
              tax_percentage: it.tax_percentage || '0.00',
              cgst_amount: it.cgst_amount || '0.00',
              sgst_amount: it.sgst_amount || '0.00',
              igst_amount: it.igst_amount || '0.00',
              line_total: it.line_total || '0.00',
            })),
        },
      })
    );
  };

  const handleRecalcTotalsFromItems = () => {
    const subtotalSum = editItems.reduce((acc, it) => {
      const qty = Number(it.quantity) || 0;
      const price = Number(it.unit_price) || 0;
      return acc + qty * price;
    }, 0);
    const cgst = Number(editCgst) || 0;
    const sgst = Number(editSgst) || 0;
    const igst = Number(editIgst) || 0;
    const taxSum = cgst + sgst + igst || Number(editTotalTax) || 0;
    setEditSubtotal(subtotalSum.toFixed(2));
    setEditTotalTax(taxSum.toFixed(2));
    setEditTotal((subtotalSum + taxSum).toFixed(2));
  };

  const handleResolveDuplicate = async (e: FormEvent) => {
    e.preventDefault();
    await runAction('Duplicate resolution', () =>
      apiRequest(`/api/v1/invoices/${idNum}/duplicate/resolve`, {
        method: 'POST',
        params: orgParam,
        body: { resolution: dupResChoice, resolution_notes: dupResNotes },
      })
    );
    setDupResNotes('');
  };

  const handleApprovalAction = async (endpoint: 'approve' | 'reject' | 'request-corrections') => {
    if (!decisionComment.trim()) {
      notifyError('Please enter a comment/reason before submitting a review decision.');
      return;
    }
    await runAction(`Invoice ${endpoint}`, () =>
      apiRequest(`/api/v1/approvals/${idNum}/${endpoint}`, {
        method: 'POST',
        params: orgParam,
        body: { comment: decisionComment.trim() },
      })
    );
    setDecisionComment('');
  };

  const renderFieldConf = (fieldKey: string) => {
    const score = extraction?.field_confidences?.[fieldKey];
    if (score === undefined || score === null) return null;
    if (score <= 0) {
      return (
        <span className="ml-1.5 rounded bg-rose-100 px-1.5 py-0.5 text-[10px] font-semibold text-rose-700">
          Missing
        </span>
      );
    }
    const pct = Math.round(score * 100);
    const tone =
      pct >= 80
        ? 'bg-emerald-100 text-emerald-700'
        : pct >= 60
          ? 'bg-amber-100 text-amber-800'
          : 'bg-rose-100 text-rose-700';
    return (
      <span className={`ml-1.5 rounded px-1.5 py-0.5 font-mono text-[10px] font-semibold ${tone}`}>
        {pct}%
      </span>
    );
  };

  if (loading) return <Spinner label="Loading invoice workbench..." />;
  if (!invoice) {
    return (
      <div className="rounded-xl border border-rose-200 bg-rose-50 p-6 text-sm text-rose-800">
        Invoice #{invoiceId} could not be found.
      </div>
    );
  }

  const isLocked = ['approved', 'erp_synced'].includes(invoice.status);
  const latestDup = duplicates[0] ?? null;

  return (
    <div className="space-y-6">
      {/* Top Bar */}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <Link
            to="/invoices"
            className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-500 hover:text-slate-900"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Back to Invoices
          </Link>
          <div className="mt-2 flex flex-wrap items-center gap-2.5">
            <h1 className="text-xl font-bold text-slate-900">
              {invoice.invoice_number || `Invoice #${invoice.id}`}
            </h1>
            <Badge>{invoice.status}</Badge>
            {invoice.requires_manual_review && <Badge tone="warning">Requires Manual Review</Badge>}
            {invoice.overall_confidence !== null && (
              <Badge tone="info">
                Confidence {Math.round(invoice.overall_confidence * 100)}%
              </Badge>
            )}
          </div>
          <p className="mt-1 text-xs text-slate-500">
            Stage: {procStatus?.current_stage} · Total:{' '}
            <strong className="font-mono text-slate-800">
              {formatCurrency(invoice.total_amount, invoice.currency)}
            </strong>{' '}
            · Created {formatDateTime(invoice.created_at)}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {invoice.documents[0] && (
            <>
              <button
                type="button"
                disabled={previewLoading}
                onClick={() =>
                  void handleTogglePreview(invoice.documents[0].id, invoice.documents[0].mime_type)
                }
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
              >
                {previewUrl ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
                {previewLoading ? 'Loading Preview...' : previewUrl ? 'Hide Preview' : 'Preview Document'}
              </button>
              <button
                type="button"
                onClick={() => void handleDownload(invoice.documents[0].id)}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
              >
                <Download className="h-3.5 w-3.5" />
                Download File
              </button>
            </>
          )}
          {hasPermission('invoices:process') && !isLocked && (
            <>
              <button
                type="button"
                disabled={actionBusy}
                onClick={() =>
                  void runAction('Full AI Pipeline', () =>
                    apiRequest(`/api/v1/invoices/${idNum}/run-pipeline`, {
                      method: 'POST',
                      params: orgParam,
                    })
                  )
                }
                className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
              >
                <Cpu className="h-3.5 w-3.5" />
                Run Full AI Pipeline
              </button>
              <button
                type="button"
                disabled={actionBusy}
                onClick={() =>
                  void runAction('OCR/PDF Extraction', () =>
                    apiRequest(`/api/v1/invoices/${idNum}/process`, {
                      method: 'POST',
                      params: orgParam,
                    })
                  )
                }
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50"
              >
                <FileSearch className="h-3.5 w-3.5" />
                Extract
              </button>
              <button
                type="button"
                disabled={actionBusy}
                onClick={() =>
                  void runAction('Validation Engine', () =>
                    apiRequest(`/api/v1/invoices/${idNum}/validate`, {
                      method: 'POST',
                      params: orgParam,
                    })
                  )
                }
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50"
              >
                <CheckCircle2 className="h-3.5 w-3.5" />
                Validate
              </button>
              <button
                type="button"
                disabled={actionBusy}
                onClick={() =>
                  void runAction('Duplicate Check', () =>
                    apiRequest(`/api/v1/invoices/${idNum}/check-duplicate`, {
                      method: 'POST',
                      params: orgParam,
                    })
                  )
                }
                className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50"
              >
                Check Duplicate
              </button>
              <button
                type="button"
                disabled={actionBusy}
                onClick={() =>
                  void runAction('Anomaly Detection', () =>
                    apiRequest(`/api/v1/invoices/${idNum}/detect-anomalies`, {
                      method: 'POST',
                      params: orgParam,
                    })
                  )
                }
                className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50"
              >
                Check Risk
              </button>
            </>
          )}
        </div>
      </div>

      {invoice.processing_error && (
        <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-xs text-amber-900">
          <strong>Processing Note:</strong> {invoice.processing_error}
        </div>
      )}

      {previewUrl && invoice.documents[0] && (
        <Card
          title={`Document Preview: ${invoice.documents[0].original_filename}`}
          actions={
            <button
              type="button"
              onClick={() => {
                URL.revokeObjectURL(previewUrl);
                setPreviewUrl(null);
              }}
              className="text-xs font-semibold text-slate-500 hover:text-slate-900"
            >
              Close Preview
            </button>
          }
        >
          {previewMime === 'application/pdf' ? (
            <iframe
              src={previewUrl}
              title="Invoice PDF Preview"
              className="h-[520px] w-full rounded-lg border border-slate-200"
            />
          ) : (
            <div className="flex justify-center rounded-lg bg-slate-100 p-4">
              <img
                src={previewUrl}
                alt={invoice.documents[0].original_filename}
                className="max-h-[520px] rounded border border-slate-200 object-contain"
              />
            </div>
          )}
        </Card>
      )}

      {/* Navigation Tabs */}
      <div className="flex flex-wrap gap-1 border-b border-slate-200">
        {(
          [
            ['overview', 'Extracted Data & Edit'],
            ['validation', 'Validation & Duplicates'],
            ['anomalies', 'Fraud & Anomaly Risk'],
            ['agents', `AI Agents (${agents.length})`],
            ['approval_erp', 'Approval & ERP Sync'],
          ] as [DetailTab, string][]
        ).map(([key, label]) => (
          <button
            key={key}
            type="button"
            onClick={() => setActiveTab(key)}
            className={`border-b-2 px-4 py-2.5 text-xs font-semibold transition-colors ${
              activeTab === key
                ? 'border-blue-600 text-blue-700'
                : 'border-transparent text-slate-500 hover:text-slate-900'
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {/* TAB 1: Extracted Data & Manual Correction */}
      {activeTab === 'overview' && (
        <div className="grid gap-6 lg:grid-cols-3">
          <Card
            title="Edit / Correct Invoice Fields"
            subtitle={
              isLocked
                ? 'Approved/ERP-synced invoices are locked against modification.'
                : 'Fix OCR errors, link a verified vendor, then click Validate.'
            }
            className="lg:col-span-2"
          >
            <form onSubmit={handleSaveCorrections} className="space-y-4">
              <div className="grid gap-4 sm:grid-cols-3">
                <div>
                  <label className="block text-xs font-semibold text-slate-600">
                    Invoice Number {renderFieldConf('invoice_number')}
                  </label>
                  <input
                    type="text"
                    disabled={isLocked}
                    value={editInvNum}
                    onChange={(e) => setEditInvNum(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 font-mono text-xs disabled:bg-slate-100"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-600">
                    PO Number {renderFieldConf('purchase_order_number')}
                  </label>
                  <input
                    type="text"
                    disabled={isLocked}
                    value={editPoNum}
                    onChange={(e) => setEditPoNum(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 font-mono text-xs disabled:bg-slate-100"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-600">Vendor</label>
                  <select
                    disabled={isLocked}
                    value={editVendorId}
                    onChange={(e) => setEditVendorId(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs disabled:bg-slate-100"
                  >
                    <option value="">Unassigned</option>
                    {vendors.map((v) => (
                      <option key={v.id} value={v.id}>
                        {v.name} {v.gstin ? `(${v.gstin})` : ''}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-600">
                    Invoice Date {renderFieldConf('invoice_date')}
                  </label>
                  <input
                    type="date"
                    disabled={isLocked}
                    value={editInvDate}
                    onChange={(e) => setEditInvDate(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 font-mono text-xs disabled:bg-slate-100"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-600">
                    Due Date {renderFieldConf('due_date')}
                  </label>
                  <input
                    type="date"
                    disabled={isLocked}
                    value={editDueDate}
                    onChange={(e) => setEditDueDate(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 font-mono text-xs disabled:bg-slate-100"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-600">Payment Terms</label>
                  <input
                    type="text"
                    disabled={isLocked}
                    value={editTerms}
                    onChange={(e) => setEditTerms(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs disabled:bg-slate-100"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-600">
                    Subtotal {renderFieldConf('subtotal')}
                  </label>
                  <input
                    type="text"
                    disabled={isLocked}
                    value={editSubtotal}
                    onChange={(e) => setEditSubtotal(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 font-mono text-xs disabled:bg-slate-100"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-600">CGST / SGST</label>
                  <div className="mt-1 flex gap-1.5">
                    <input
                      type="text"
                      disabled={isLocked}
                      value={editCgst}
                      onChange={(e) => setEditCgst(e.target.value)}
                      className="w-1/2 rounded-lg border border-slate-300 px-2 py-2 font-mono text-xs disabled:bg-slate-100"
                    />
                    <input
                      type="text"
                      disabled={isLocked}
                      value={editSgst}
                      onChange={(e) => setEditSgst(e.target.value)}
                      className="w-1/2 rounded-lg border border-slate-300 px-2 py-2 font-mono text-xs disabled:bg-slate-100"
                    />
                  </div>
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-600">IGST / Total Tax</label>
                  <div className="mt-1 flex gap-1.5">
                    <input
                      type="text"
                      disabled={isLocked}
                      value={editIgst}
                      onChange={(e) => setEditIgst(e.target.value)}
                      className="w-1/2 rounded-lg border border-slate-300 px-2 py-2 font-mono text-xs disabled:bg-slate-100"
                    />
                    <input
                      type="text"
                      disabled={isLocked}
                      value={editTotalTax}
                      onChange={(e) => setEditTotalTax(e.target.value)}
                      className="w-1/2 rounded-lg border border-slate-300 px-2 py-2 font-mono text-xs disabled:bg-slate-100"
                    />
                  </div>
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-600">
                    Grand Total {renderFieldConf('total_amount')}
                  </label>
                  <input
                    type="text"
                    disabled={isLocked}
                    value={editTotal}
                    onChange={(e) => setEditTotal(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 font-mono text-xs font-bold disabled:bg-slate-100"
                  />
                </div>
                <div className="sm:col-span-3">
                  <label className="block text-xs font-semibold text-slate-600">
                    Correction / Audit Note (Optional)
                  </label>
                  <input
                    type="text"
                    disabled={isLocked}
                    value={editCorrectionNote}
                    onChange={(e) => setEditCorrectionNote(e.target.value)}
                    placeholder="Reason for adjusting extracted fields..."
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs disabled:bg-slate-100"
                  />
                </div>
              </div>

              {!isLocked && hasPermission('invoices:process') && (
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="submit"
                    disabled={actionBusy}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-50"
                  >
                    <Wrench className="h-3.5 w-3.5" />
                    Save Corrections
                  </button>
                  <button
                    type="button"
                    onClick={handleRecalcTotalsFromItems}
                    className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                  >
                    Recalculate Totals from Line Items
                  </button>
                </div>
              )}
            </form>

            {/* Editable Line Items */}
            <div className="mt-6 border-t border-slate-100 pt-4">
              <div className="mb-2 flex items-center justify-between">
                <h3 className="text-xs font-semibold text-slate-700">
                  Extracted Line Items ({editItems.length})
                </h3>
                {!isLocked && hasPermission('invoices:process') && (
                  <button
                    type="button"
                    onClick={() =>
                      setEditItems((prev) => [
                        ...prev,
                        {
                          line_number: prev.length + 1,
                          description: '',
                          hsn_sac_code: '',
                          quantity: '1.000',
                          unit_price: '0.00',
                          tax_percentage: '18.00',
                          cgst_amount: '0.00',
                          sgst_amount: '0.00',
                          igst_amount: '0.00',
                          line_total: '0.00',
                        },
                      ])
                    }
                    className="inline-flex items-center gap-1 rounded-md border border-slate-200 px-2.5 py-1 text-[11px] font-semibold text-slate-700 hover:bg-slate-50"
                  >
                    <Plus className="h-3 w-3" />
                    Add Line Item
                  </button>
                )}
              </div>
              {editItems.length === 0 ? (
                <p className="text-xs text-slate-500">No line items extracted.</p>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-slate-200 text-slate-500">
                        <th className="pb-2">#</th>
                        <th className="pb-2">Description</th>
                        <th className="pb-2 text-right">Qty</th>
                        <th className="pb-2 text-right">Unit Price</th>
                        <th className="pb-2 text-right">Tax %</th>
                        <th className="pb-2 text-right">Total</th>
                        {!isLocked && hasPermission('invoices:process') && <th className="pb-2" />}
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {editItems.map((item, idx) => (
                        <tr key={idx}>
                          <td className="py-1.5 pr-2 font-mono">{idx + 1}</td>
                          <td className="py-1.5 pr-2">
                            <input
                              type="text"
                              disabled={isLocked}
                              value={item.description}
                              onChange={(e) => {
                                const val = e.target.value;
                                setEditItems((prev) =>
                                  prev.map((row, i) =>
                                    i === idx ? { ...row, description: val } : row
                                  )
                                );
                              }}
                              className="w-full min-w-[160px] rounded border border-slate-200 px-2 py-1 text-xs disabled:border-transparent disabled:bg-transparent"
                            />
                          </td>
                          <td className="py-1.5 pr-2 text-right">
                            <input
                              type="text"
                              disabled={isLocked}
                              value={item.quantity}
                              onChange={(e) => {
                                const val = e.target.value;
                                setEditItems((prev) =>
                                  prev.map((row, i) =>
                                    i === idx
                                      ? {
                                          ...row,
                                          quantity: val,
                                          line_total: (
                                            (Number(val) || 0) * (Number(row.unit_price) || 0)
                                          ).toFixed(2),
                                        }
                                      : row
                                  )
                                );
                              }}
                              className="w-16 rounded border border-slate-200 px-1.5 py-1 text-right font-mono text-xs tabular-nums disabled:border-transparent disabled:bg-transparent"
                            />
                          </td>
                          <td className="py-1.5 pr-2 text-right">
                            <input
                              type="text"
                              disabled={isLocked}
                              value={item.unit_price}
                              onChange={(e) => {
                                const val = e.target.value;
                                setEditItems((prev) =>
                                  prev.map((row, i) =>
                                    i === idx
                                      ? {
                                          ...row,
                                          unit_price: val,
                                          line_total: (
                                            (Number(row.quantity) || 0) * (Number(val) || 0)
                                          ).toFixed(2),
                                        }
                                      : row
                                  )
                                );
                              }}
                              className="w-24 rounded border border-slate-200 px-1.5 py-1 text-right font-mono text-xs tabular-nums disabled:border-transparent disabled:bg-transparent"
                            />
                          </td>
                          <td className="py-1.5 pr-2 text-right">
                            <input
                              type="text"
                              disabled={isLocked}
                              value={item.tax_percentage}
                              onChange={(e) => {
                                const val = e.target.value;
                                setEditItems((prev) =>
                                  prev.map((row, i) =>
                                    i === idx ? { ...row, tax_percentage: val } : row
                                  )
                                );
                              }}
                              className="w-16 rounded border border-slate-200 px-1.5 py-1 text-right font-mono text-xs tabular-nums disabled:border-transparent disabled:bg-transparent"
                            />
                          </td>
                          <td className="py-1.5 pr-2 text-right">
                            <input
                              type="text"
                              disabled={isLocked}
                              value={item.line_total}
                              onChange={(e) => {
                                const val = e.target.value;
                                setEditItems((prev) =>
                                  prev.map((row, i) =>
                                    i === idx ? { ...row, line_total: val } : row
                                  )
                                );
                              }}
                              className="w-24 rounded border border-slate-200 px-1.5 py-1 text-right font-mono text-xs font-semibold tabular-nums disabled:border-transparent disabled:bg-transparent"
                            />
                          </td>
                          {!isLocked && hasPermission('invoices:process') && (
                            <td className="py-1.5 text-right">
                              <button
                                type="button"
                                onClick={() =>
                                  setEditItems((prev) => prev.filter((_, i) => i !== idx))
                                }
                                title="Remove line item"
                                className="rounded p-1 text-rose-500 hover:bg-rose-50"
                              >
                                <Trash2 className="h-3.5 w-3.5" />
                              </button>
                            </td>
                          )}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </Card>

          <Card title="OCR / Extraction Snapshot" subtitle={extraction?.extraction_method || 'Not yet extracted'}>
            {extraction ? (
              <div className="space-y-3 text-xs">
                <div>
                  <span className="font-semibold text-slate-600">Vendor GSTIN:</span>{' '}
                  <span className="font-mono">{extraction.vendor_gstin || '—'}</span>
                </div>
                <div>
                  <span className="font-semibold text-slate-600">Buyer:</span>{' '}
                  {extraction.buyer_name || '—'} ({extraction.buyer_gstin || 'No GSTIN'})
                </div>
                <div>
                  <div className="mb-1 font-semibold text-slate-600">Missing Fields:</div>
                  {extraction.missing_fields.length === 0 ? (
                    <Badge tone="success">All tracked fields extracted</Badge>
                  ) : (
                    <div className="flex flex-wrap gap-1">
                      {extraction.missing_fields.map((f) => (
                        <Badge key={f} tone="warning">
                          {f}
                        </Badge>
                      ))}
                    </div>
                  )}
                </div>
                {extraction.raw_text_preview && (
                  <div>
                    <div className="mb-1 font-semibold text-slate-600">Raw Text Preview:</div>
                    <pre className="max-h-60 overflow-auto rounded-lg bg-slate-900 p-3 text-[11px] text-slate-100">
                      {extraction.raw_text_preview}
                    </pre>
                  </div>
                )}
              </div>
            ) : (
              <p className="text-xs text-slate-500">Click Extract or Run Full AI Pipeline to inspect extracted data.</p>
            )}
          </Card>
        </div>
      )}

      {/* TAB 2: Validation & Duplicates */}
      {activeTab === 'validation' && (
        <div className="grid gap-6 lg:grid-cols-2">
          <Card
            title="Validation Engine Results"
            subtitle={validation ? `Checks: ${validation.checks_executed.join(', ')}` : 'Not run yet'}
          >
            {validation ? (
              <div className="space-y-4 text-xs">
                <div className="flex items-center gap-2">
                  <Badge>{validation.validation_status}</Badge>
                  <span className="text-slate-500">
                    Confidence: {Math.round(validation.confidence_score * 100)}%
                  </span>
                </div>

                {validation.errors.length > 0 && (
                  <div className="space-y-2">
                    <div className="font-semibold text-rose-700">
                      Errors ({validation.errors.length})
                    </div>
                    {validation.errors.map((err, i) => (
                      <div
                        key={`${err.code}-${i}`}
                        className="rounded-lg border border-rose-200 bg-rose-50 p-2.5 text-rose-900"
                      >
                        <div className="font-mono font-semibold">{err.code}</div>
                        <div>{err.message}</div>
                      </div>
                    ))}
                  </div>
                )}

                {validation.warnings.length > 0 && (
                  <div className="space-y-2">
                    <div className="font-semibold text-amber-700">
                      Warnings ({validation.warnings.length})
                    </div>
                    {validation.warnings.map((w, i) => (
                      <div
                        key={`${w.code}-${i}`}
                        className="rounded-lg border border-amber-200 bg-amber-50 p-2.5 text-amber-900"
                      >
                        <div className="font-mono font-semibold">{w.code}</div>
                        <div>{w.message}</div>
                      </div>
                    ))}
                  </div>
                )}

                {validation.errors.length === 0 && validation.warnings.length === 0 && (
                  <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-emerald-900">
                    All validation checks passed without errors or warnings.
                  </div>
                )}
              </div>
            ) : (
              <p className="text-xs text-slate-500">No validation run recorded yet.</p>
            )}
          </Card>

          <Card title="Duplicate Detection & Resolution">
            {latestDup ? (
              <div className="space-y-4 text-xs">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge>{latestDup.status}</Badge>
                  <span className="font-mono text-slate-600">
                    Probability: {Math.round(latestDup.duplicate_probability * 100)}%
                  </span>
                  {latestDup.hash_matched && <Badge tone="danger">SHA-256 Match</Badge>}
                </div>
                <p className="text-slate-700">{latestDup.summary_label}</p>
                {latestDup.matched_invoice_id && (
                  <div>
                    Matched Invoice:{' '}
                    <Link
                      to={`/invoices/${latestDup.matched_invoice_id}`}
                      className="font-semibold text-blue-600 hover:underline"
                    >
                      Invoice #{latestDup.matched_invoice_id}
                    </Link>
                  </div>
                )}
                {latestDup.match_reasons.length > 0 && (
                  <ul className="list-disc space-y-1 pl-4 text-slate-600">
                    {latestDup.match_reasons.map((r, i) => (
                      <li key={i}>{r}</li>
                    ))}
                  </ul>
                )}
                {latestDup.resolution_notes && (
                  <div className="rounded-lg bg-slate-50 p-3 text-slate-700">
                    <strong>Resolution Note:</strong> {latestDup.resolution_notes}
                  </div>
                )}

                {hasPermission('approvals:decide') && latestDup.status !== 'no_duplicate' && (
                  <form
                    onSubmit={handleResolveDuplicate}
                    className="space-y-3 border-t border-slate-100 pt-4"
                  >
                    <div className="font-semibold text-slate-800">Resolve Duplicate Flag</div>
                    <select
                      value={dupResChoice}
                      onChange={(e) =>
                        setDupResChoice(
                          e.target.value as 'not_duplicate' | 'confirmed_duplicate'
                        )
                      }
                      className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs"
                    >
                      <option value="not_duplicate">Mark False Positive (Not a Duplicate)</option>
                      <option value="confirmed_duplicate">Confirm Duplicate</option>
                    </select>
                    <input
                      type="text"
                      required
                      minLength={3}
                      value={dupResNotes}
                      onChange={(e) => setDupResNotes(e.target.value)}
                      placeholder="Enter audit justification..."
                      className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                    />
                    <button
                      type="submit"
                      disabled={actionBusy}
                      className="rounded-lg bg-slate-900 px-3.5 py-2 text-xs font-semibold text-white hover:bg-slate-800"
                    >
                      Save Resolution
                    </button>
                  </form>
                )}
              </div>
            ) : (
              <p className="text-xs text-slate-500">Click Check Duplicate to scan historical records.</p>
            )}
          </Card>
        </div>
      )}

      {/* TAB 3: Fraud & Anomaly Risk */}
      {activeTab === 'anomalies' && (
        <Card
          title="Fraud & Anomaly Risk Assessment"
          subtitle="Objective risk indicators for human review (never auto-accuses vendors)"
        >
          {anomaly ? (
            <div className="space-y-4 text-xs">
              <div className="flex flex-wrap items-center gap-3">
                <Badge>{anomaly.risk_level}</Badge>
                <span className="font-mono text-sm font-bold text-slate-800">
                  Risk Score: {Math.round(anomaly.risk_score * 100)} / 100
                </span>
              </div>
              <div className="h-2.5 w-full overflow-hidden rounded-full bg-slate-100">
                <div
                  className={`h-full rounded-full ${
                    anomaly.risk_score >= 0.5 ? 'bg-rose-600' : anomaly.risk_score >= 0.25 ? 'bg-amber-500' : 'bg-emerald-500'
                  }`}
                  style={{ width: `${Math.round(anomaly.risk_score * 100)}%` }}
                />
              </div>
              <p className="text-slate-700">{anomaly.explanation}</p>
              {anomaly.flags.length > 0 && (
                <div className="space-y-2">
                  {anomaly.flags.map((flag, i) => (
                    <div
                      key={`${flag.code}-${i}`}
                      className="flex items-start gap-2 rounded-lg border border-slate-200 bg-slate-50 p-3"
                    >
                      <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
                      <div>
                        <div className="flex items-center gap-2">
                          <span className="font-mono font-semibold text-slate-900">{flag.code}</span>
                          <Badge>{flag.severity}</Badge>
                        </div>
                        <p className="mt-0.5 text-slate-600">{flag.description}</p>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          ) : (
            <p className="text-xs text-slate-500">Run Check Risk or Full AI Pipeline to assess anomalies.</p>
          )}
        </Card>
      )}

      {/* TAB 4: AI Agent Execution Trace */}
      {activeTab === 'agents' && (
        <Card title="Agent Execution History" subtitle="Every AI and rule-based fallback invocation">
          {agents.length === 0 ? (
            <p className="text-xs text-slate-500">No agent runs recorded yet for this invoice.</p>
          ) : (
            <div className="space-y-3">
              {agents.map((ag) => (
                <div
                  key={ag.id}
                  className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="font-semibold text-slate-900">{ag.agent_name}</span>
                      <Badge>{ag.execution_status}</Badge>
                      {ag.used_fallback && <Badge tone="warning">fallback</Badge>}
                    </div>
                    <div className="font-mono text-[11px] text-slate-500">
                      {ag.model_used} · {ag.attempt_count} attempt(s) ·{' '}
                      {ag.duration_ms !== null ? `${ag.duration_ms} ms` : '—'}
                    </div>
                  </div>
                  {ag.output_payload && (
                    <pre className="mt-2 max-h-40 overflow-auto rounded-md bg-white p-2 text-[11px] text-slate-700 ring-1 ring-slate-200">
                      {JSON.stringify(ag.output_payload, null, 2)}
                    </pre>
                  )}
                </div>
              ))}
            </div>
          )}
        </Card>
      )}

      {/* TAB 5: Approval & ERP Sync */}
      {activeTab === 'approval_erp' && (
        <div className="grid gap-6 lg:grid-cols-2">
          <Card
            title="Approval Workflow & Audit Trail"
            subtitle={workflow ? `Priority: ${workflow.priority} · Role: ${workflow.required_role}` : ''}
          >
            <div className="space-y-4 text-xs">
              {workflow && (
                <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                  <div className="flex items-center gap-2">
                    <span className="font-semibold">Workflow Status:</span>
                    <Badge>{workflow.status}</Badge>
                  </div>
                  {workflow.auto_routed_reason && (
                    <p className="mt-1 text-slate-600">{workflow.auto_routed_reason}</p>
                  )}
                </div>
              )}

              {(hasPermission('approvals:decide') || hasPermission('approvals:review')) &&
                invoice.status !== 'erp_synced' && (
                  <div className="space-y-2.5 border-t border-slate-100 pt-3">
                    <label className="block font-semibold text-slate-700">
                      Reviewer Decision Comment
                    </label>
                    <textarea
                      rows={2}
                      value={decisionComment}
                      onChange={(e) => setDecisionComment(e.target.value)}
                      placeholder="Required reason for approval, rejection, or correction request..."
                      className="w-full rounded-lg border border-slate-300 p-2.5 text-xs"
                    />
                    <div className="flex flex-wrap gap-2">
                      {hasPermission('approvals:decide') && (
                        <>
                          <button
                            type="button"
                            disabled={actionBusy}
                            onClick={() => void handleApprovalAction('approve')}
                            className="rounded-lg bg-emerald-600 px-3 py-1.5 font-semibold text-white hover:bg-emerald-700 disabled:opacity-50"
                          >
                            Approve Invoice
                          </button>
                          <button
                            type="button"
                            disabled={actionBusy}
                            onClick={() => void handleApprovalAction('reject')}
                            className="rounded-lg bg-rose-600 px-3 py-1.5 font-semibold text-white hover:bg-rose-700 disabled:opacity-50"
                          >
                            Reject
                          </button>
                        </>
                      )}
                      {hasPermission('approvals:review') && (
                        <button
                          type="button"
                          disabled={actionBusy}
                          onClick={() => void handleApprovalAction('request-corrections')}
                          className="rounded-lg border border-amber-300 bg-amber-50 px-3 py-1.5 font-semibold text-amber-800 hover:bg-amber-100 disabled:opacity-50"
                        >
                          Request Corrections
                        </button>
                      )}
                    </div>
                  </div>
                )}

              {workflow && workflow.history_entries.length > 0 && (
                <div className="space-y-2 border-t border-slate-100 pt-3">
                  <div className="font-semibold text-slate-700">History Timeline</div>
                  {workflow.history_entries.map((h) => (
                    <div
                      key={h.id}
                      className="rounded-lg border border-slate-100 bg-slate-50 px-3 py-2"
                    >
                      <div className="flex items-center justify-between">
                        <Badge>{h.action}</Badge>
                        <span className="text-[11px] text-slate-400">
                          {formatShortDate(h.created_at)}
                        </span>
                      </div>
                      {h.comment && <p className="mt-1 text-slate-700">{h.comment}</p>}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </Card>

          <Card
            title="ERP Export & Sync History"
            actions={
              hasPermission('erp:export') &&
              invoice.status === 'approved' && (
                <button
                  type="button"
                  disabled={actionBusy}
                  onClick={() =>
                    void runAction('ERP Export', () =>
                      apiRequest(`/api/v1/erp/export/${idNum}`, {
                        method: 'POST',
                        params: orgParam,
                      })
                    )
                  }
                  className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
                >
                  <PlugZap className="h-3.5 w-3.5" />
                  Export to ERP
                </button>
              )
            }
          >
            <div className="space-y-3 text-xs">
              {invoice.status !== 'approved' && invoice.status !== 'erp_synced' && (
                <div className="flex items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 p-3 text-slate-600">
                  <AlertTriangle className="h-4 w-4 text-amber-500" />
                  <span>Only approved invoices can be exported to an ERP system.</span>
                </div>
              )}

              {erpStatus && erpStatus.attempts.length > 0 ? (
                erpStatus.attempts.map((attempt) => (
                  <div
                    key={attempt.id}
                    className="rounded-lg border border-slate-200 bg-slate-50 p-3"
                  >
                    <div className="flex items-center justify-between">
                      <Badge>{attempt.sync_status}</Badge>
                      <span className="font-mono text-[11px] text-slate-500">
                        Retries: {attempt.retry_count} · {formatDateTime(attempt.created_at)}
                      </span>
                    </div>
                    {attempt.external_reference_id && (
                      <div className="mt-1 font-mono font-semibold text-emerald-700">
                        ERP Ref: {attempt.external_reference_id}
                      </div>
                    )}
                    {attempt.error_message && (
                      <div className="mt-1 text-rose-700">{attempt.error_message}</div>
                    )}
                    {attempt.sync_status === 'failed' && hasPermission('erp:export') && (
                      <button
                        type="button"
                        disabled={actionBusy}
                        onClick={() =>
                          void runAction('ERP Retry', () =>
                            apiRequest(`/api/v1/erp/retry/${attempt.id}`, {
                              method: 'POST',
                              params: orgParam,
                            })
                          )
                        }
                        className="mt-2 inline-flex items-center gap-1 rounded-md border border-slate-300 bg-white px-2.5 py-1 font-medium text-slate-700 hover:bg-slate-100"
                      >
                        <RefreshCw className="h-3 w-3" />
                        Retry Export
                      </button>
                    )}
                  </div>
                ))
              ) : (
                <p className="text-slate-500">No ERP synchronization attempts recorded yet.</p>
              )}
            </div>
          </Card>
        </div>
      )}
    </div>
  );
}
