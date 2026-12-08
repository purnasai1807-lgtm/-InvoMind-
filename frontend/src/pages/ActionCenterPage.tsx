import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertTriangle,
  CheckCircle2,
  ExternalLink,
  FileSearch,
  RefreshCw,
  ShieldAlert,
  Wrench,
} from 'lucide-react';
import { apiDownloadBlob, apiRequest, ApiClientError } from '../api/client';
import { useAuth } from '../context/AuthContext';
import type {
  AnomalyResultResponse,
  ApprovalWorkflowResponse,
  DuplicateCheckResponse,
  ExtractionResponse,
  InvoiceDetailResponse,
  InvoiceListItem,
  Paginated,
  UserResponse,
  ValidationResponse,
} from '../types/api';
import { Badge } from '../components/ui/Badge';
import { Card } from '../components/ui/Card';
import { Spinner } from '../components/ui/Spinner';
import { useToast } from '../components/ui/Toast';
import { formatCurrency, formatDateTime, formatShortDate } from '../utils/format';

const EXCEPTION_STATUSES = [
  'validation_failed',
  'duplicate_flagged',
  'changes_requested',
  'pending_review',
] as const;

type FilterKey = 'all' | (typeof EXCEPTION_STATUSES)[number];

export function ActionCenterPage() {
  const { activeOrganizationId, hasPermission } = useAuth();
  const { notifyError, notifySuccess } = useToast();

  const [queue, setQueue] = useState<InvoiceListItem[]>([]);
  const [filter, setFilter] = useState<FilterKey>('all');
  const [loadingQueue, setLoadingQueue] = useState(true);
  const [selectedId, setSelectedId] = useState<number | null>(null);

  const [detail, setDetail] = useState<InvoiceDetailResponse | null>(null);
  const [extraction, setExtraction] = useState<ExtractionResponse | null>(null);
  const [validation, setValidation] = useState<ValidationResponse | null>(null);
  const [duplicates, setDuplicates] = useState<DuplicateCheckResponse[]>([]);
  const [anomaly, setAnomaly] = useState<AnomalyResultResponse | null>(null);
  const [workflow, setWorkflow] = useState<ApprovalWorkflowResponse | null>(null);
  const [orgUsers, setOrgUsers] = useState<UserResponse[]>([]);
  const [docUrl, setDocUrl] = useState<string | null>(null);
  const [docMime, setDocMime] = useState('');
  const [loadingCase, setLoadingCase] = useState(false);
  const [actionBusy, setActionBusy] = useState(false);

  // Authorized correction inputs
  const [invNum, setInvNum] = useState('');
  const [poNum, setPoNum] = useState('');
  const [invDate, setInvDate] = useState('');
  const [dueDate, setDueDate] = useState('');
  const [subtotal, setSubtotal] = useState('');
  const [totalTax, setTotalTax] = useState('');
  const [totalAmount, setTotalAmount] = useState('');
  const [correctionNote, setCorrectionNote] = useState('');

  // Duplicate & reviewer decision state
  const [dupNotes, setDupNotes] = useState('');
  const [dupChoice, setDupChoice] = useState<'not_duplicate' | 'confirmed_duplicate'>(
    'not_duplicate'
  );
  const [decisionComment, setDecisionComment] = useState('');
  const [assigneeId, setAssigneeId] = useState('');

  const orgParam = activeOrganizationId ? { organization_id: activeOrganizationId } : {};

  const safeOptional = async <T,>(fn: () => Promise<T>): Promise<T | null> => {
    try {
      return await fn();
    } catch {
      return null;
    }
  };

  const loadQueue = useCallback(async () => {
    setLoadingQueue(true);
    try {
      const res = await apiRequest<Paginated<InvoiceListItem>>('/api/v1/invoices', {
        params: {
          page: 1,
          page_size: 100,
          status: filter === 'all' ? undefined : filter,
          ...orgParam,
        },
      });
      const filtered =
        filter === 'all'
          ? res.items.filter(
              (inv) =>
                EXCEPTION_STATUSES.includes(inv.status as (typeof EXCEPTION_STATUSES)[number]) ||
                inv.requires_manual_review
            )
          : res.items;
      setQueue(filtered);
      setSelectedId((prev) => {
        if (prev && filtered.some((i) => i.id === prev)) return prev;
        return filtered[0]?.id ?? null;
      });
    } catch (err) {
      notifyError(err instanceof ApiClientError ? err.message : 'Failed to load Action Center queue.');
    } finally {
      setLoadingQueue(false);
    }
  }, [filter, activeOrganizationId, notifyError]);

  useEffect(() => {
    void loadQueue();
  }, [loadQueue]);

  useEffect(() => {
    return () => {
      if (docUrl) URL.revokeObjectURL(docUrl);
    };
  }, [docUrl]);

  const loadSelectedCase = useCallback(
    async (invoiceId: number) => {
      setLoadingCase(true);
      setDocUrl((prev) => {
        if (prev) URL.revokeObjectURL(prev);
        return null;
      });
      try {
        const [inv, ext, val, dups, anom, wf, usersRes] = await Promise.all([
          apiRequest<InvoiceDetailResponse>(`/api/v1/invoices/${invoiceId}`, { params: orgParam }),
          safeOptional(() =>
            apiRequest<ExtractionResponse>(`/api/v1/invoices/${invoiceId}/extraction`, {
              params: orgParam,
            })
          ),
          safeOptional(() =>
            apiRequest<ValidationResponse>(`/api/v1/invoices/${invoiceId}/validation`, {
              params: orgParam,
            })
          ),
          safeOptional(() =>
            apiRequest<DuplicateCheckResponse[]>(`/api/v1/invoices/${invoiceId}/duplicates`, {
              params: orgParam,
            })
          ),
          safeOptional(() =>
            apiRequest<AnomalyResultResponse>(`/api/v1/invoices/${invoiceId}/anomalies`, {
              params: orgParam,
            })
          ),
          safeOptional(() =>
            apiRequest<ApprovalWorkflowResponse>(`/api/v1/approvals/${invoiceId}/history`, {
              params: orgParam,
            })
          ),
          hasPermission('users:read')
            ? safeOptional(() =>
                apiRequest<Paginated<UserResponse>>('/api/v1/users', {
                  params: { page: 1, page_size: 100, is_active: true, ...orgParam },
                })
              )
            : Promise.resolve(null),
        ]);

        setDetail(inv);
        setExtraction(ext);
        setValidation(val);
        setDuplicates(dups ?? []);
        setAnomaly(anom);
        setWorkflow(wf);
        setOrgUsers(usersRes?.items ?? []);

        setInvNum(inv.invoice_number ?? '');
        setPoNum(inv.purchase_order_number ?? '');
        setInvDate(inv.invoice_date ?? '');
        setDueDate(inv.due_date ?? '');
        setSubtotal(inv.subtotal_amount ?? '0.00');
        setTotalTax(inv.total_tax_amount ?? '0.00');
        setTotalAmount(inv.total_amount ?? '0.00');
        setCorrectionNote('');
        setAssigneeId(wf?.assigned_reviewer_id ? String(wf.assigned_reviewer_id) : '');

        if (inv.documents[0]) {
          try {
            const { blob } = await apiDownloadBlob(
              `/api/v1/invoices/${invoiceId}/documents/${inv.documents[0].id}/download`,
              orgParam
            );
            setDocMime(inv.documents[0].mime_type);
            setDocUrl(URL.createObjectURL(blob));
          } catch {
            setDocUrl(null);
          }
        }
      } catch (err) {
        notifyError(err instanceof ApiClientError ? err.message : 'Unable to load exception case.');
      } finally {
        setLoadingCase(false);
      }
    },
    [activeOrganizationId, hasPermission, notifyError]
  );

  useEffect(() => {
    if (selectedId) {
      void loadSelectedCase(selectedId);
    } else {
      setDetail(null);
    }
  }, [selectedId, loadSelectedCase]);

  const handleSaveAndValidate = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedId) return;
    setActionBusy(true);
    try {
      await apiRequest(`/api/v1/invoices/${selectedId}`, {
        method: 'PATCH',
        params: orgParam,
        body: {
          invoice_number: invNum.trim() || undefined,
          purchase_order_number: poNum.trim() || undefined,
          invoice_date: invDate || undefined,
          due_date: dueDate || undefined,
          subtotal_amount: subtotal || undefined,
          total_tax_amount: totalTax || undefined,
          total_amount: totalAmount || undefined,
          correction_note: correctionNote.trim() || undefined,
        },
      });
      await apiRequest(`/api/v1/invoices/${selectedId}/validate`, {
        method: 'POST',
        params: orgParam,
      });
      notifySuccess(`Saved corrections and re-validated Invoice #${selectedId}.`);
      await loadQueue();
      await loadSelectedCase(selectedId);
    } catch (err) {
      notifyError(err instanceof ApiClientError ? err.message : 'Correction update failed.');
    } finally {
      setActionBusy(false);
    }
  };

  const handleResolveDuplicate = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedId) return;
    setActionBusy(true);
    try {
      await apiRequest(`/api/v1/invoices/${selectedId}/duplicate/resolve`, {
        method: 'POST',
        params: orgParam,
        body: { resolution: dupChoice, resolution_notes: dupNotes },
      });
      notifySuccess('Duplicate status updated.');
      setDupNotes('');
      await loadQueue();
      await loadSelectedCase(selectedId);
    } catch (err) {
      notifyError(err instanceof ApiClientError ? err.message : 'Duplicate resolution failed.');
    } finally {
      setActionBusy(false);
    }
  };

  const handleAssign = async () => {
    if (!selectedId || !assigneeId) return;
    setActionBusy(true);
    try {
      await apiRequest(`/api/v1/approvals/${selectedId}/assign`, {
        method: 'POST',
        params: orgParam,
        body: { reviewer_user_id: Number(assigneeId) },
      });
      notifySuccess(`Routed Invoice #${selectedId} to reviewer.`);
      await loadSelectedCase(selectedId);
    } catch (err) {
      notifyError(err instanceof ApiClientError ? err.message : 'Reviewer assignment failed.');
    } finally {
      setActionBusy(false);
    }
  };

  const handleDecision = async (action: 'approve' | 'reject' | 'request-corrections') => {
    if (!selectedId) return;
    if (!decisionComment.trim()) {
      notifyError('Enter an audit decision note first.');
      return;
    }
    setActionBusy(true);
    try {
      await apiRequest(`/api/v1/approvals/${selectedId}/${action}`, {
        method: 'POST',
        params: orgParam,
        body: { comment: decisionComment.trim() },
      });
      notifySuccess(`Decision "${action}" recorded.`);
      setDecisionComment('');
      await loadQueue();
      if (selectedId) await loadSelectedCase(selectedId);
    } catch (err) {
      notifyError(err instanceof ApiClientError ? err.message : `Failed to ${action}.`);
    } finally {
      setActionBusy(false);
    }
  };

  const renderConfidence = (fieldKey: string) => {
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

  const latestDup = duplicates[0] ?? null;
  const isLocked = detail ? ['approved', 'erp_synced'].includes(detail.status) : false;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-900">Action Center &amp; Exception Review</h1>
          <p className="text-sm text-slate-500">
            Inspect original invoice documents beside extracted values, resolve warnings/duplicates,
            make audited corrections, and route approvals.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-lg border border-slate-200 bg-white p-1 text-xs font-medium">
            {(
              [
                ['all', 'All Exceptions'],
                ['validation_failed', 'Validation Failed'],
                ['duplicate_flagged', 'Duplicates'],
                ['changes_requested', 'Changes Req.'],
                ['pending_review', 'Pending Review'],
              ] as [FilterKey, string][]
            ).map(([k, label]) => (
              <button
                key={k}
                type="button"
                onClick={() => setFilter(k)}
                className={`rounded-md px-2.5 py-1 ${
                  filter === k ? 'bg-blue-600 text-white' : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                {label}
              </button>
            ))}
          </div>
          <button
            type="button"
            onClick={() => void loadQueue()}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </button>
        </div>
      </div>

      <div className="grid gap-5 lg:grid-cols-12">
        {/* Left Queue */}
        <Card title={`Exception Queue (${queue.length})`} className="lg:col-span-3">
          {loadingQueue ? (
            <Spinner label="Loading exceptions..." />
          ) : queue.length === 0 ? (
            <div className="py-8 text-center text-xs text-slate-500">
              <CheckCircle2 className="mx-auto mb-2 h-7 w-7 text-emerald-500" />
              No exception invoices waiting in this filter.
            </div>
          ) : (
            <div className="max-h-[680px] space-y-2 overflow-y-auto pr-1">
              {queue.map((item) => {
                const active = item.id === selectedId;
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => setSelectedId(item.id)}
                    className={`w-full rounded-xl border p-3 text-left text-xs transition-all ${
                      active
                        ? 'border-blue-500 bg-blue-50/70 ring-1 ring-blue-500/30'
                        : 'border-slate-200 bg-white hover:border-slate-300'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold text-slate-900">
                        {item.invoice_number || `Invoice #${item.id}`}
                      </span>
                      <Badge>{item.status}</Badge>
                    </div>
                    <div className="mt-1.5 flex items-center justify-between font-mono text-[11px] text-slate-600">
                      <span>{formatCurrency(item.total_amount, item.currency)}</span>
                      <span>
                        {item.overall_confidence !== null
                          ? `${Math.round(item.overall_confidence * 100)}% conf`
                          : 'No OCR'}
                      </span>
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </Card>

        {/* Split-Screen Case Workbench */}
        <div className="lg:col-span-9 space-y-5">
          {!selectedId ? (
            <Card>
              <div className="py-16 text-center text-sm text-slate-500">
                Select an exception case on the left to inspect its document alongside extracted
                fields.
              </div>
            </Card>
          ) : loadingCase || !detail ? (
            <Spinner label="Loading split-screen review workbench..." />
          ) : (
            <div className="grid gap-5 xl:grid-cols-2">
              {/* Pane 1: Original Document & Evidence */}
              <Card
                title={`Original Document: ${detail.documents[0]?.original_filename || `Invoice #${detail.id}`}`}
                subtitle={
                  extraction
                    ? `Method: ${extraction.extraction_method} · Overall Confidence: ${Math.round(extraction.confidence_score * 100)}%`
                    : 'Not extracted yet'
                }
                actions={
                  <Link
                    to={`/invoices/${detail.id}`}
                    className="inline-flex items-center gap-1 text-xs font-semibold text-blue-600 hover:underline"
                  >
                    <ExternalLink className="h-3.5 w-3.5" />
                    Full Workbench
                  </Link>
                }
              >
                <div className="space-y-4">
                  {docUrl ? (
                    docMime === 'application/pdf' ? (
                      <iframe
                        src={docUrl}
                        title="Original Invoice PDF"
                        className="h-[460px] w-full rounded-lg border border-slate-200"
                      />
                    ) : (
                      <div className="flex justify-center rounded-lg bg-slate-100 p-3">
                        <img
                          src={docUrl}
                          alt={detail.documents[0]?.original_filename}
                          className="max-h-[460px] rounded object-contain"
                        />
                      </div>
                    )
                  ) : (
                    <div className="flex h-48 flex-col items-center justify-center rounded-lg border border-dashed border-slate-300 bg-slate-50 text-xs text-slate-500">
                      <FileSearch className="mb-2 h-6 w-6 text-slate-400" />
                      Document preview unavailable. Open Full Workbench to download.
                    </div>
                  )}

                  {extraction?.raw_text_preview && (
                    <div>
                      <div className="mb-1 text-xs font-semibold text-slate-600">
                        Extracted Source Evidence (Raw Preview)
                      </div>
                      <pre className="max-h-40 overflow-auto rounded-lg bg-slate-900 p-3 text-[11px] text-slate-100">
                        {extraction.raw_text_preview}
                      </pre>
                    </div>
                  )}
                </div>
              </Card>

              {/* Pane 2: Warnings, Confidence, Authorized Corrections & Approval Controls */}
              <div className="space-y-5">
                {/* Explained Validation Errors & Warnings */}
                <Card
                  title="Validation & Risk Explanations"
                  subtitle={
                    validation
                      ? `Status: ${validation.validation_status}`
                      : 'Validation has not run yet'
                  }
                >
                  <div className="space-y-3 text-xs">
                    {validation && validation.errors.length > 0 && (
                      <div className="space-y-1.5">
                        {validation.errors.map((err, i) => (
                          <div
                            key={`${err.code}-${i}`}
                            className="flex items-start gap-2 rounded-lg border border-rose-200 bg-rose-50 p-2.5 text-rose-900"
                          >
                            <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-rose-600" />
                            <div>
                              <span className="font-mono font-semibold">{err.code}</span>:{' '}
                              {err.message}
                            </div>
                          </div>
                        ))}
                      </div>
                    )}

                    {validation && validation.warnings.length > 0 && (
                      <div className="space-y-1.5">
                        {validation.warnings.map((w, i) => (
                          <div
                            key={`${w.code}-${i}`}
                            className="flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 p-2.5 text-amber-900"
                          >
                            <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-600" />
                            <div>
                              <span className="font-mono font-semibold">{w.code}</span>: {w.message}
                            </div>
                          </div>
                        ))}
                      </div>
                    )}

                    {anomaly && anomaly.risk_score > 0 && (
                      <div className="rounded-lg border border-slate-200 bg-slate-50 p-2.5">
                        <div className="flex items-center justify-between font-semibold text-slate-800">
                          <span>Anomaly Risk Score: {Math.round(anomaly.risk_score * 100)}/100</span>
                          <Badge>{anomaly.risk_level}</Badge>
                        </div>
                        {anomaly.explanation && (
                          <p className="mt-1 text-slate-600">{anomaly.explanation}</p>
                        )}
                      </div>
                    )}

                    {latestDup && latestDup.status !== 'no_duplicate' && (
                      <form
                        onSubmit={handleResolveDuplicate}
                        className="space-y-2 rounded-lg border border-amber-200 bg-amber-50/50 p-3"
                      >
                        <div className="font-semibold text-amber-900">
                          Duplicate Alert: {latestDup.summary_label} (
                          {Math.round(latestDup.duplicate_probability * 100)}%)
                        </div>
                        {hasPermission('approvals:decide') && (
                          <div className="flex flex-wrap gap-2">
                            <select
                              value={dupChoice}
                              onChange={(e) =>
                                setDupChoice(
                                  e.target.value as 'not_duplicate' | 'confirmed_duplicate'
                                )
                              }
                              className="rounded border border-slate-300 bg-white px-2 py-1 text-xs"
                            >
                              <option value="not_duplicate">Not a Duplicate</option>
                              <option value="confirmed_duplicate">Confirm Duplicate</option>
                            </select>
                            <input
                              type="text"
                              required
                              minLength={3}
                              value={dupNotes}
                              onChange={(e) => setDupNotes(e.target.value)}
                              placeholder="Resolution note..."
                              className="flex-1 rounded border border-slate-300 bg-white px-2 py-1 text-xs"
                            />
                            <button
                              type="submit"
                              disabled={actionBusy}
                              className="rounded bg-slate-900 px-2.5 py-1 font-semibold text-white hover:bg-slate-800"
                            >
                              Resolve
                            </button>
                          </div>
                        )}
                      </form>
                    )}
                  </div>
                </Card>

                {/* Authorized Correction Form with Notes */}
                <Card title="Authorized Field Correction & Re-Validation">
                  <form onSubmit={handleSaveAndValidate} className="space-y-3 text-xs">
                    <div className="grid gap-3 sm:grid-cols-2">
                      <div>
                        <label className="block font-semibold text-slate-600">
                          Invoice Number {renderConfidence('invoice_number')}
                        </label>
                        <input
                          type="text"
                          disabled={isLocked}
                          value={invNum}
                          onChange={(e) => setInvNum(e.target.value)}
                          className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 font-mono"
                        />
                      </div>
                      <div>
                        <label className="block font-semibold text-slate-600">
                          PO Reference {renderConfidence('purchase_order_number')}
                        </label>
                        <input
                          type="text"
                          disabled={isLocked}
                          value={poNum}
                          onChange={(e) => setPoNum(e.target.value)}
                          className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 font-mono"
                        />
                      </div>
                      <div>
                        <label className="block font-semibold text-slate-600">
                          Invoice Date {renderConfidence('invoice_date')}
                        </label>
                        <input
                          type="date"
                          disabled={isLocked}
                          value={invDate}
                          onChange={(e) => setInvDate(e.target.value)}
                          className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 font-mono"
                        />
                      </div>
                      <div>
                        <label className="block font-semibold text-slate-600">
                          Due Date {renderConfidence('due_date')}
                        </label>
                        <input
                          type="date"
                          disabled={isLocked}
                          value={dueDate}
                          onChange={(e) => setDueDate(e.target.value)}
                          className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 font-mono"
                        />
                      </div>
                      <div>
                        <label className="block font-semibold text-slate-600">
                          Subtotal {renderConfidence('subtotal')}
                        </label>
                        <input
                          type="text"
                          disabled={isLocked}
                          value={subtotal}
                          onChange={(e) => setSubtotal(e.target.value)}
                          className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 font-mono"
                        />
                      </div>
                      <div>
                        <label className="block font-semibold text-slate-600">
                          Total Tax {renderConfidence('total_tax')}
                        </label>
                        <input
                          type="text"
                          disabled={isLocked}
                          value={totalTax}
                          onChange={(e) => setTotalTax(e.target.value)}
                          className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 font-mono"
                        />
                      </div>
                      <div className="sm:col-span-2">
                        <label className="block font-semibold text-slate-600">
                          Grand Total {renderConfidence('total_amount')}
                        </label>
                        <input
                          type="text"
                          disabled={isLocked}
                          value={totalAmount}
                          onChange={(e) => setTotalAmount(e.target.value)}
                          className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 font-mono font-bold"
                        />
                      </div>
                      <div className="sm:col-span-2">
                        <label className="block font-semibold text-slate-600">
                          Correction Audit Note
                        </label>
                        <input
                          type="text"
                          disabled={isLocked}
                          value={correctionNote}
                          onChange={(e) => setCorrectionNote(e.target.value)}
                          placeholder="Document why you corrected extracted fields..."
                          className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5"
                        />
                      </div>
                    </div>

                    {!isLocked && hasPermission('invoices:process') && (
                      <button
                        type="submit"
                        disabled={actionBusy}
                        className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-3.5 py-2 font-semibold text-white hover:bg-slate-800 disabled:opacity-50"
                      >
                        <Wrench className="h-3.5 w-3.5" />
                        Save Corrections &amp; Re-Validate
                      </button>
                    )}
                  </form>
                </Card>

                {/* Routing & Human Decision Controls */}
                <Card title="Route Reviewer & Human Decision">
                  <div className="space-y-3 text-xs">
                    {orgUsers.length > 0 && hasPermission('approvals:assign') && (
                      <div className="flex flex-wrap items-center gap-2">
                        <select
                          value={assigneeId}
                          onChange={(e) => setAssigneeId(e.target.value)}
                          className="flex-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5"
                        >
                          <option value="">Assign / Route Reviewer...</option>
                          {orgUsers.map((u) => (
                            <option key={u.id} value={u.id}>
                              {u.full_name} ({u.role_display_name})
                            </option>
                          ))}
                        </select>
                        <button
                          type="button"
                          disabled={actionBusy || !assigneeId}
                          onClick={() => void handleAssign()}
                          className="rounded-lg border border-slate-300 px-3 py-1.5 font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                        >
                          Route Case
                        </button>
                      </div>
                    )}

                    {(hasPermission('approvals:decide') || hasPermission('approvals:review')) &&
                      !isLocked && (
                        <>
                          <textarea
                            rows={2}
                            value={decisionComment}
                            onChange={(e) => setDecisionComment(e.target.value)}
                            placeholder="Required decision reason & audit note..."
                            className="w-full rounded-lg border border-slate-300 p-2"
                          />
                          <div className="flex flex-wrap gap-2">
                            {hasPermission('approvals:decide') && (
                              <>
                                <button
                                  type="button"
                                  disabled={actionBusy}
                                  onClick={() => void handleDecision('approve')}
                                  className="rounded-lg bg-emerald-600 px-3 py-1.5 font-semibold text-white hover:bg-emerald-700 disabled:opacity-50"
                                >
                                  Approve Invoice
                                </button>
                                <button
                                  type="button"
                                  disabled={actionBusy}
                                  onClick={() => void handleDecision('reject')}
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
                                onClick={() => void handleDecision('request-corrections')}
                                className="rounded-lg border border-amber-300 bg-amber-50 px-3 py-1.5 font-semibold text-amber-800 hover:bg-amber-100 disabled:opacity-50"
                              >
                                Request Corrections
                              </button>
                            )}
                          </div>
                        </>
                      )}

                    {workflow && workflow.history_entries.length > 0 && (
                      <div className="space-y-1.5 border-t border-slate-100 pt-2">
                        <div className="font-semibold text-slate-600">Recorded Audit Timeline</div>
                        {workflow.history_entries.map((h) => (
                          <div
                            key={h.id}
                            className="flex items-start justify-between gap-2 rounded bg-slate-50 px-2.5 py-1.5"
                          >
                            <div>
                              <Badge>{h.action}</Badge>
                              {h.comment && <span className="ml-2 text-slate-700">{h.comment}</span>}
                            </div>
                            <span className="shrink-0 font-mono text-[10px] text-slate-400">
                              {formatShortDate(h.created_at)} · {formatDateTime(h.created_at)}
                            </span>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                </Card>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
