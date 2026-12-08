import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { CheckCircle2, UserCheck, XCircle } from 'lucide-react';
import { apiRequest, ApiClientError } from '../api/client';
import { useAuth } from '../context/AuthContext';
import type { Paginated, PendingApprovalItem, UserResponse } from '../types/api';
import { Badge } from '../components/ui/Badge';
import { Card } from '../components/ui/Card';
import { Spinner } from '../components/ui/Spinner';
import { useToast } from '../components/ui/Toast';
import { formatCurrency, formatShortDate } from '../utils/format';

export function ApprovalsPage() {
  const { activeOrganizationId, hasPermission } = useAuth();
  const { notifyError, notifySuccess } = useToast();

  const [items, setItems] = useState<PendingApprovalItem[]>([]);
  const [total, setTotal] = useState(0);
  const [priority, setPriority] = useState('');
  const [assignedToMe, setAssignedToMe] = useState(false);
  const [orgUsers, setOrgUsers] = useState<UserResponse[]>([]);
  const [commentByInvoice, setCommentByInvoice] = useState<Record<number, string>>({});
  const [assigneeByInvoice, setAssigneeByInvoice] = useState<Record<number, string>>({});
  const [loading, setLoading] = useState(true);

  const orgParam = activeOrganizationId ? { organization_id: activeOrganizationId } : {};

  const loadQueue = useCallback(async () => {
    setLoading(true);
    try {
      const res = await apiRequest<Paginated<PendingApprovalItem>>('/api/v1/approvals/pending', {
        params: {
          page: 1,
          page_size: 50,
          priority: priority || undefined,
          assigned_to_me: assignedToMe,
          ...orgParam,
        },
      });
      setItems(res.items);
      setTotal(res.total);

      if (hasPermission('users:read')) {
        const usersRes = await apiRequest<Paginated<UserResponse>>('/api/v1/users', {
          params: { page: 1, page_size: 100, is_active: true, ...orgParam },
        });
        setOrgUsers(usersRes.items);
      }
    } catch (err) {
      notifyError(err instanceof ApiClientError ? err.message : 'Failed to load approvals.');
    } finally {
      setLoading(false);
    }
  }, [priority, assignedToMe, activeOrganizationId, hasPermission, notifyError]);

  useEffect(() => {
    void loadQueue();
  }, [loadQueue]);

  const handleDecision = async (invoiceId: number, action: 'approve' | 'reject') => {
    const comment = (commentByInvoice[invoiceId] || '').trim();
    if (!comment) {
      notifyError('Please provide a comment before approving or rejecting.');
      return;
    }
    try {
      await apiRequest(`/api/v1/approvals/${invoiceId}/${action}`, {
        method: 'POST',
        params: orgParam,
        body: { comment },
      });
      notifySuccess(`Invoice #${invoiceId} ${action === 'approve' ? 'approved' : 'rejected'}.`);
      void loadQueue();
    } catch (err) {
      notifyError(err instanceof ApiClientError ? err.message : `Unable to ${action}.`);
    }
  };

  const handleAssign = async (invoiceId: number) => {
    const selectedId = Number(assigneeByInvoice[invoiceId]);
    if (!selectedId) {
      notifyError('Select a reviewer first.');
      return;
    }
    try {
      await apiRequest(`/api/v1/approvals/${invoiceId}/assign`, {
        method: 'POST',
        params: orgParam,
        body: { reviewer_user_id: selectedId },
      });
      notifySuccess(`Assigned Invoice #${invoiceId}.`);
      void loadQueue();
    } catch (err) {
      notifyError(err instanceof ApiClientError ? err.message : 'Assignment failed.');
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-900">Approval Queue ({total})</h1>
          <p className="text-sm text-slate-500">
            High-risk, duplicate-flagged, or failed-validation invoices are routed here for human oversight.
          </p>
        </div>

        <div className="flex items-center gap-3 text-xs">
          <label className="inline-flex items-center gap-2 font-medium text-slate-700">
            <input
              type="checkbox"
              checked={assignedToMe}
              onChange={(e) => setAssignedToMe(e.target.checked)}
              className="rounded border-slate-300"
            />
            Assigned to me
          </label>
          <select
            value={priority}
            onChange={(e) => setPriority(e.target.value)}
            className="rounded-lg border border-slate-300 bg-white px-3 py-2 font-medium text-slate-700"
          >
            <option value="">All Priorities</option>
            <option value="urgent">Urgent</option>
            <option value="high">High</option>
            <option value="normal">Normal</option>
            <option value="low">Low</option>
          </select>
        </div>
      </div>

      {loading ? (
        <Spinner label="Loading pending approvals..." />
      ) : items.length === 0 ? (
        <Card>
          <p className="py-6 text-center text-sm text-slate-500">
            No pending invoices in the approval queue right now.
          </p>
        </Card>
      ) : (
        <div className="space-y-4">
          {items.map((item) => (
            <Card key={item.workflow_id}>
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <Link
                      to={`/invoices/${item.invoice_id}`}
                      className="text-sm font-bold text-blue-600 hover:underline"
                    >
                      {item.invoice_number || `Invoice #${item.invoice_id}`}
                    </Link>
                    <Badge>{item.invoice_status}</Badge>
                    <Badge>{item.priority}</Badge>
                    {item.required_role && (
                      <Badge tone="neutral">Role: {item.required_role}</Badge>
                    )}
                  </div>
                  <p className="text-xs text-slate-600">
                    {item.auto_routed_reason || 'Pending reviewer action'}
                  </p>
                  <p className="text-[11px] text-slate-400">
                    Queued {formatShortDate(item.created_at)}
                  </p>
                </div>

                <div className="text-right">
                  <div className="font-mono text-base font-bold text-slate-900 tabular-nums">
                    {formatCurrency(item.total_amount, item.currency)}
                  </div>
                  <Link
                    to={`/invoices/${item.invoice_id}`}
                    className="mt-1 inline-block text-xs font-medium text-blue-600 hover:underline"
                  >
                    Inspect Full Workbench →
                  </Link>
                </div>
              </div>

              <div className="mt-4 flex flex-wrap items-center gap-3 border-t border-slate-100 pt-4 text-xs">
                {hasPermission('approvals:decide') && (
                  <>
                    <input
                      type="text"
                      value={commentByInvoice[item.invoice_id] || ''}
                      onChange={(e) =>
                        setCommentByInvoice((prev) => ({
                          ...prev,
                          [item.invoice_id]: e.target.value,
                        }))
                      }
                      placeholder="Review comment / reason..."
                      className="min-w-[220px] flex-1 rounded-lg border border-slate-300 px-3 py-1.5"
                    />
                    <button
                      type="button"
                      onClick={() => void handleDecision(item.invoice_id, 'approve')}
                      className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-3 py-1.5 font-semibold text-white hover:bg-emerald-700"
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      Approve
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleDecision(item.invoice_id, 'reject')}
                      className="inline-flex items-center gap-1 rounded-lg bg-rose-600 px-3 py-1.5 font-semibold text-white hover:bg-rose-700"
                    >
                      <XCircle className="h-3.5 w-3.5" />
                      Reject
                    </button>
                  </>
                )}

                {orgUsers.length > 0 && (
                  <div className="flex items-center gap-1.5">
                    <select
                      value={assigneeByInvoice[item.invoice_id] ?? String(item.assigned_reviewer_id || '')}
                      onChange={(e) =>
                        setAssigneeByInvoice((prev) => ({
                          ...prev,
                          [item.invoice_id]: e.target.value,
                        }))
                      }
                      className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5"
                    >
                      <option value="">Assign reviewer...</option>
                      {orgUsers.map((u) => (
                        <option key={u.id} value={u.id}>
                          {u.full_name} ({u.role_name})
                        </option>
                      ))}
                    </select>
                    <button
                      type="button"
                      onClick={() => void handleAssign(item.invoice_id)}
                      className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1.5 font-medium text-slate-700 hover:bg-slate-50"
                    >
                      <UserCheck className="h-3.5 w-3.5" />
                      Assign
                    </button>
                  </div>
                )}
              </div>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
