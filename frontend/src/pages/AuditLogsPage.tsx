import { useCallback, useEffect, useState } from 'react';
import { apiRequest, ApiClientError } from '../api/client';
import { useAuth } from '../context/AuthContext';
import type { AuditLogResponse, Paginated } from '../types/api';
import { Badge } from '../components/ui/Badge';
import { Card } from '../components/ui/Card';
import { Spinner } from '../components/ui/Spinner';
import { useToast } from '../components/ui/Toast';
import { formatDateTime } from '../utils/format';

export function AuditLogsPage() {
  const { activeOrganizationId } = useAuth();
  const { notifyError } = useToast();

  const [logs, setLogs] = useState<AuditLogResponse[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [actionFilter, setActionFilter] = useState('');
  const [loading, setLoading] = useState(true);

  const loadLogs = useCallback(async () => {
    setLoading(true);
    try {
      const res = await apiRequest<Paginated<AuditLogResponse>>('/api/v1/audit-logs', {
        params: {
          page,
          page_size: 25,
          action: actionFilter.trim() || undefined,
          organization_id: activeOrganizationId || undefined,
        },
      });
      setLogs(res.items);
      setTotal(res.total);
    } catch (err) {
      notifyError(err instanceof ApiClientError ? err.message : 'Failed to load audit logs.');
    } finally {
      setLoading(false);
    }
  }, [page, actionFilter, activeOrganizationId, notifyError]);

  useEffect(() => {
    void loadLogs();
  }, [loadLogs]);

  const totalPages = Math.max(1, Math.ceil(total / 25));

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-900">Security &amp; Compliance Audit Logs</h1>
          <p className="text-sm text-slate-500">
            Immutable trail of authentication, invoice uploads, AI decisions, approvals, and ERP syncs.
          </p>
        </div>

        <input
          type="text"
          value={actionFilter}
          onChange={(e) => {
            setActionFilter(e.target.value);
            setPage(1);
          }}
          placeholder="Filter action (e.g. invoice.approved)"
          className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs"
        />
      </div>

      <Card>
        {loading ? (
          <Spinner label="Loading audit trail..." />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200 text-slate-500">
                  <th className="pb-2.5 font-semibold">Timestamp</th>
                  <th className="pb-2.5 font-semibold">Action</th>
                  <th className="pb-2.5 font-semibold">Resource</th>
                  <th className="pb-2.5 font-semibold">Actor</th>
                  <th className="pb-2.5 font-semibold">Details</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {logs.map((log) => (
                  <tr key={log.id}>
                    <td className="py-2.5 text-slate-500">{formatDateTime(log.created_at)}</td>
                    <td className="py-2.5">
                      <Badge tone="info">{log.action}</Badge>
                    </td>
                    <td className="py-2.5 font-mono text-slate-700">
                      {log.resource_type}
                      {log.resource_id ? `#${log.resource_id}` : ''}
                    </td>
                    <td className="py-2.5 font-mono text-slate-600">
                      {log.user_id ? `User #${log.user_id}` : 'System'}
                    </td>
                    <td className="py-2.5 font-mono text-[11px] text-slate-600">
                      {log.details ? JSON.stringify(log.details) : '—'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {totalPages > 1 && (
          <div className="mt-4 flex items-center justify-between border-t border-slate-100 pt-3 text-xs">
            <span className="text-slate-500">
              Page {page} of {totalPages} ({total} events)
            </span>
            <div className="flex gap-2">
              <button
                type="button"
                disabled={page <= 1}
                onClick={() => setPage((p) => p - 1)}
                className="rounded-md border border-slate-200 px-3 py-1 disabled:opacity-40"
              >
                Previous
              </button>
              <button
                type="button"
                disabled={page >= totalPages}
                onClick={() => setPage((p) => p + 1)}
                className="rounded-md border border-slate-200 px-3 py-1 disabled:opacity-40"
              >
                Next
              </button>
            </div>
          </div>
        )}
      </Card>
    </div>
  );
}
