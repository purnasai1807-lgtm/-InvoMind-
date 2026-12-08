import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  Cpu,
  FileText,
  RefreshCw,
  TrendingUp,
} from 'lucide-react';
import { apiRequest, ApiClientError } from '../api/client';
import { useAuth } from '../context/AuthContext';
import type {
  AdminPlatformOverviewResponse,
  AnalyticsOverviewResponse,
  DetailedHealthResponse,
  InvoiceBreakdownResponse,
  ProcessingPerformanceResponse,
} from '../types/api';
import { Badge } from '../components/ui/Badge';
import { Card } from '../components/ui/Card';
import { Spinner } from '../components/ui/Spinner';
import { formatCurrency, formatDurationSeconds } from '../utils/format';

export function DashboardPage() {
  const { user, activeOrganizationId } = useAuth();
  const [platformOverview, setPlatformOverview] =
    useState<AdminPlatformOverviewResponse | null>(null);
  const [overview, setOverview] = useState<AnalyticsOverviewResponse | null>(null);
  const [breakdown, setBreakdown] = useState<InvoiceBreakdownResponse | null>(null);
  const [perf, setPerf] = useState<ProcessingPerformanceResponse | null>(null);
  const [health, setHealth] = useState<DetailedHealthResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const isSuperAdmin = user?.role_name === 'super_admin';

  const loadDashboard = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const orgParam = activeOrganizationId ? { organization_id: activeOrganizationId } : undefined;
      const canFetchOrgAnalytics = Boolean(activeOrganizationId);

      const [hl, plat, ov, br, pf] = await Promise.all([
        apiRequest<DetailedHealthResponse>('/api/v1/health', { auth: false }),
        isSuperAdmin
          ? apiRequest<AdminPlatformOverviewResponse>('/api/v1/admin/overview')
          : Promise.resolve(null),
        canFetchOrgAnalytics
          ? apiRequest<AnalyticsOverviewResponse>('/api/v1/analytics/overview', { params: orgParam })
          : Promise.resolve(null),
        canFetchOrgAnalytics
          ? apiRequest<InvoiceBreakdownResponse>('/api/v1/analytics/invoices', { params: orgParam })
          : Promise.resolve(null),
        canFetchOrgAnalytics
          ? apiRequest<ProcessingPerformanceResponse>('/api/v1/analytics/processing-performance', {
              params: orgParam,
            })
          : Promise.resolve(null),
      ]);
      setHealth(hl);
      setPlatformOverview(plat);
      setOverview(ov);
      setBreakdown(br);
      setPerf(pf);
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : 'Unable to load analytics.');
    } finally {
      setLoading(false);
    }
  }, [activeOrganizationId, isSuperAdmin]);

  useEffect(() => {
    void loadDashboard();
  }, [loadDashboard]);

  if (loading) return <Spinner label="Loading organization analytics..." />;
  if (error) {
    return (
      <div className="rounded-xl border border-rose-200 bg-rose-50 p-5 text-sm text-rose-800">
        {error}
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-900">Executive Overview</h1>
          <p className="text-sm text-slate-500">
            Live SQL-aggregated invoice processing, AI agent latency, and financial posture.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => void loadDashboard()}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </button>
          <Link
            to="/invoices"
            className="rounded-lg bg-blue-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-blue-700"
          >
            Upload Invoice
          </Link>
        </div>
      </div>

      {/* Super Admin Platform-Wide Strip */}
      {platformOverview && (
        <Card
          title="Platform-Wide Summary (Super Admin)"
          subtitle="Cross-tenant totals across all organizations on InvoMind"
        >
          <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-6 text-xs">
            <div className="rounded-lg bg-slate-50 p-3">
              <div className="text-slate-500">Organizations</div>
              <div className="mt-1 text-lg font-bold tabular-nums text-slate-900">
                {platformOverview.total_organizations}
              </div>
            </div>
            <div className="rounded-lg bg-slate-50 p-3">
              <div className="text-slate-500">Active Orgs</div>
              <div className="mt-1 text-lg font-bold tabular-nums text-emerald-700">
                {platformOverview.active_organizations}
              </div>
            </div>
            <div className="rounded-lg bg-slate-50 p-3">
              <div className="text-slate-500">Total Users</div>
              <div className="mt-1 text-lg font-bold tabular-nums text-slate-900">
                {platformOverview.total_users}
              </div>
            </div>
            <div className="rounded-lg bg-slate-50 p-3">
              <div className="text-slate-500">Active Users</div>
              <div className="mt-1 text-lg font-bold tabular-nums text-emerald-700">
                {platformOverview.active_users}
              </div>
            </div>
            <div className="rounded-lg bg-slate-50 p-3">
              <div className="text-slate-500">Platform Invoices</div>
              <div className="mt-1 text-lg font-bold tabular-nums text-slate-900">
                {platformOverview.total_invoices}
              </div>
            </div>
            <div className="rounded-lg bg-slate-50 p-3">
              <div className="text-slate-500">ERP Synced</div>
              <div className="mt-1 text-lg font-bold tabular-nums text-blue-700">
                {platformOverview.total_erp_synced_invoices}
              </div>
            </div>
          </div>
          {!activeOrganizationId && (
            <p className="mt-3 text-xs text-amber-700">
              No active organization selected yet. Create or select an organization from{' '}
              <Link to="/organization" className="font-semibold underline">
                Organization Settings
              </Link>{' '}
              to view tenant-level analytics.
            </p>
          )}
        </Card>
      )}

      {/* KPI Cards */}
      {overview && (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <div className="rounded-xl border border-slate-200 bg-white p-5">
            <div className="flex items-center justify-between text-xs font-medium text-slate-500">
              <span>Total Invoices</span>
              <FileText className="h-4 w-4 text-blue-600" />
            </div>
            <div className="mt-2 text-2xl font-bold tabular-nums text-slate-900">
              {overview.total_invoices}
            </div>
            <div className="mt-1 text-xs text-slate-500 tabular-nums">
              Gross Value: {formatCurrency(overview.total_amount)}
            </div>
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-5">
            <div className="flex items-center justify-between text-xs font-medium text-slate-500">
              <span>Pending Review</span>
              <Clock className="h-4 w-4 text-amber-600" />
            </div>
            <div className="mt-2 text-2xl font-bold tabular-nums text-amber-700">
              {overview.pending_review_count}
            </div>
            <div className="mt-1 text-xs text-slate-500">
              Duplicate flagged: {overview.duplicate_flagged_count}
            </div>
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-5">
            <div className="flex items-center justify-between text-xs font-medium text-slate-500">
              <span>Approved &amp; ERP Synced</span>
              <CheckCircle2 className="h-4 w-4 text-emerald-600" />
            </div>
            <div className="mt-2 text-2xl font-bold tabular-nums text-emerald-700">
              {overview.approved_count + overview.erp_synced_count}
            </div>
            <div className="mt-1 text-xs text-slate-500 tabular-nums">
              Cleared Spend: {formatCurrency(overview.approved_amount)}
            </div>
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-5">
            <div className="flex items-center justify-between text-xs font-medium text-slate-500">
              <span>Avg Confidence / Anomalies</span>
              <TrendingUp className="h-4 w-4 text-indigo-600" />
            </div>
            <div className="mt-2 text-2xl font-bold tabular-nums text-slate-900">
              {overview.average_extraction_confidence !== null
                ? `${Math.round(overview.average_extraction_confidence * 100)}%`
                : '—'}
            </div>
            <div className="mt-1 flex items-center gap-1 text-xs text-rose-700">
              <AlertTriangle className="h-3 w-3" />
              <span>{overview.high_risk_anomaly_count} high-risk invoice(s)</span>
            </div>
          </div>
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-2">
        {/* Status Distribution */}
        {overview && (
          <Card title="Invoice Lifecycle Breakdown" subtitle="Live counts grouped by current stage">
            {Object.keys(overview.status_breakdown).length === 0 ? (
              <p className="text-sm text-slate-500">No invoices uploaded yet.</p>
            ) : (
              <div className="space-y-3">
                {Object.entries(overview.status_breakdown).map(([statusKey, count]) => {
                  const pct = overview.total_invoices
                    ? Math.round((count / overview.total_invoices) * 100)
                    : 0;
                  return (
                    <div key={statusKey}>
                      <div className="mb-1 flex items-center justify-between text-xs">
                        <Badge>{statusKey}</Badge>
                        <span className="font-mono font-semibold text-slate-700 tabular-nums">
                          {count} ({pct}%)
                        </span>
                      </div>
                      <div className="h-2 overflow-hidden rounded-full bg-slate-100">
                        <div
                          className="h-full rounded-full bg-blue-600"
                          style={{ width: `${pct}%` }}
                        />
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </Card>
        )}

        {/* Top Vendors */}
        {breakdown && (
          <Card title="Top Vendors by Spend" subtitle="Aggregated across organization invoices">
            {breakdown.top_vendors.length === 0 ? (
              <p className="text-sm text-slate-500">No vendor spend recorded yet.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-slate-100 text-slate-500">
                      <th className="pb-2 font-semibold">Vendor</th>
                      <th className="pb-2 text-right font-semibold">Invoices</th>
                      <th className="pb-2 text-right font-semibold">Total Spend</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {breakdown.top_vendors.map((v, idx) => (
                      <tr key={`${v.vendor_id ?? 'none'}-${idx}`}>
                        <td className="py-2.5 font-medium text-slate-800">{v.vendor_name}</td>
                        <td className="py-2.5 text-right font-mono tabular-nums">{v.invoice_count}</td>
                        <td className="py-2.5 text-right font-mono font-semibold tabular-nums">
                          {formatCurrency(v.total_spend)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        )}
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        {/* Agent Performance */}
        {perf && (
          <Card
            title="Agentic Pipeline Performance"
            subtitle={`Validation runs: ${perf.total_validation_runs} (Passed: ${perf.validation_passed_count}, Failed: ${perf.validation_failed_count})`}
          >
            {perf.agent_performance.length === 0 ? (
              <p className="text-sm text-slate-500">Run an AI pipeline on an invoice to view agent metrics.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-slate-100 text-slate-500">
                      <th className="pb-2 font-semibold">Agent</th>
                      <th className="pb-2 text-right font-semibold">Runs</th>
                      <th className="pb-2 text-right font-semibold">Fallbacks</th>
                      <th className="pb-2 text-right font-semibold">Avg Time</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {perf.agent_performance.map((ag) => (
                      <tr key={ag.agent_name}>
                        <td className="py-2 font-medium text-slate-800">
                          <span className="inline-flex items-center gap-1.5">
                            <Cpu className="h-3.5 w-3.5 text-blue-600" />
                            {ag.agent_name}
                          </span>
                        </td>
                        <td className="py-2 text-right font-mono tabular-nums">{ag.runs}</td>
                        <td className="py-2 text-right font-mono tabular-nums">{ag.fallback_runs}</td>
                        <td className="py-2 text-right font-mono tabular-nums">
                          {ag.avg_duration_ms !== null ? `${ag.avg_duration_ms.toFixed(1)} ms` : '—'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        )}

        {/* System Health */}
        {health && (
          <Card title="Backend Subsystem Health" subtitle={`Environment: ${health.environment}`}>
            <div className="space-y-2.5">
              {Object.entries(health.checks).map(([key, check]) => (
                <div
                  key={key}
                  className="flex items-start justify-between gap-3 rounded-lg border border-slate-100 bg-slate-50 px-3 py-2 text-xs"
                >
                  <div>
                    <div className="font-semibold capitalize text-slate-800">
                      {key.replaceAll('_', ' ')}
                    </div>
                    <div className="mt-0.5 text-slate-500">{check.detail}</div>
                  </div>
                  <Badge>{check.status}</Badge>
                </div>
              ))}
            </div>
          </Card>
        )}
      </div>

      {/* Step 06 Operational Monitoring: Turnaround Times, Exception Breakdown & Bottlenecks */}
      {perf && (
        <div className="grid gap-6 lg:grid-cols-2">
          <Card
            title="Turnaround Time &amp; Exception Monitoring"
            subtitle="Measured directly from invoice arrival, AI processing, approval, and ERP timestamps"
          >
            <div className="space-y-4 text-xs">
              <div className="grid gap-3 sm:grid-cols-3">
                <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                  <div className="text-slate-500">Arrival &rarr; Processed</div>
                  <div className="mt-1 font-mono text-base font-bold text-slate-900">
                    {formatDurationSeconds(perf.avg_seconds_to_processed)}
                  </div>
                </div>
                <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                  <div className="text-slate-500">Arrival &rarr; Approved</div>
                  <div className="mt-1 font-mono text-base font-bold text-emerald-700">
                    {formatDurationSeconds(perf.avg_seconds_to_approved)}
                  </div>
                </div>
                <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                  <div className="text-slate-500">Approved &rarr; ERP Sync</div>
                  <div className="mt-1 font-mono text-base font-bold text-blue-700">
                    {formatDurationSeconds(perf.avg_seconds_to_erp_sync)}
                  </div>
                </div>
              </div>

              <div>
                <div className="mb-2 font-semibold text-slate-700">Active Exception Queue</div>
                <div className="flex flex-wrap gap-2">
                  {Object.entries(perf.exception_breakdown || {}).map(([key, count]) => (
                    <span
                      key={key}
                      className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 font-mono"
                    >
                      {key.replaceAll('_', ' ')}: <strong>{count}</strong>
                    </span>
                  ))}
                </div>
              </div>

              {perf.bottlenecks.length > 0 && (
                <div className="space-y-1.5 border-t border-slate-100 pt-3">
                  <div className="font-semibold text-amber-800">
                    Monitoring Agent Bottleneck Alerts
                  </div>
                  {perf.bottlenecks.map((alert, idx) => (
                    <div
                      key={idx}
                      className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-amber-900"
                    >
                      {alert}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </Card>

          <Card
            title="Recurring Failures &amp; Missing Fields"
            subtitle="Patterns identified from persisted validation and extraction records"
            actions={
              <Link
                to="/action-center"
                className="text-xs font-semibold text-blue-600 hover:underline"
              >
                Open Action Center
              </Link>
            }
          >
            <div className="grid gap-4 sm:grid-cols-2 text-xs">
              <div>
                <div className="mb-2 font-semibold text-slate-700">Top Validation Failures</div>
                {perf.top_validation_errors.length === 0 ? (
                  <p className="text-slate-500">No recurring validation failures recorded.</p>
                ) : (
                  <div className="space-y-1.5">
                    {perf.top_validation_errors.map((e) => (
                      <div
                        key={e.code}
                        className="flex items-center justify-between rounded bg-rose-50 px-2.5 py-1.5 text-rose-900"
                      >
                        <span className="font-mono font-semibold">{e.code}</span>
                        <span className="font-mono font-bold">{e.count}</span>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div>
                <div className="mb-2 font-semibold text-slate-700">Top Missing Fields</div>
                {perf.top_missing_fields.length === 0 ? (
                  <p className="text-slate-500">No missing fields recorded yet.</p>
                ) : (
                  <div className="space-y-1.5">
                    {perf.top_missing_fields.map((m) => (
                      <div
                        key={m.code}
                        className="flex items-center justify-between rounded bg-amber-50 px-2.5 py-1.5 text-amber-900"
                      >
                        <span className="font-mono font-semibold">{m.code}</span>
                        <span className="font-mono font-bold">{m.count}</span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          </Card>
        </div>
      )}
    </div>
  );
}
