import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { ExternalLink, PlugZap, Plus, Send } from 'lucide-react';
import { apiRequest, ApiClientError } from '../api/client';
import { useAuth } from '../context/AuthContext';
import type { ERPIntegrationResponse, InvoiceListItem, Paginated } from '../types/api';
import { Badge } from '../components/ui/Badge';
import { Card } from '../components/ui/Card';
import { Spinner } from '../components/ui/Spinner';
import { useToast } from '../components/ui/Toast';
import { formatCurrency, formatDateTime, formatShortDate } from '../utils/format';

export function ERPPage() {
  const { activeOrganizationId, hasPermission } = useAuth();
  const { notifyError, notifySuccess } = useToast();

  const [integrations, setIntegrations] = useState<ERPIntegrationResponse[]>([]);
  const [approvedInvoices, setApprovedInvoices] = useState<InvoiceListItem[]>([]);
  const [syncedInvoices, setSyncedInvoices] = useState<InvoiceListItem[]>([]);
  const [exportingId, setExportingId] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [name, setName] = useState('');
  const [adapterType, setAdapterType] = useState<'mock_erp' | 'generic_webhook'>('mock_erp');
  const [baseUrl, setBaseUrl] = useState('');
  const [saving, setSaving] = useState(false);

  const orgParam = activeOrganizationId ? { organization_id: activeOrganizationId } : {};

  const loadIntegrations = useCallback(async () => {
    setLoading(true);
    try {
      const [cfgRes, approvedRes, syncedRes] = await Promise.all([
        apiRequest<ERPIntegrationResponse[]>('/api/v1/erp/integrations', {
          params: orgParam,
        }),
        apiRequest<Paginated<InvoiceListItem>>('/api/v1/invoices', {
          params: { status: 'approved', page: 1, page_size: 25, ...orgParam },
        }),
        apiRequest<Paginated<InvoiceListItem>>('/api/v1/invoices', {
          params: { status: 'erp_synced', page: 1, page_size: 25, ...orgParam },
        }),
      ]);
      setIntegrations(cfgRes);
      setApprovedInvoices(approvedRes.items);
      setSyncedInvoices(syncedRes.items);
    } catch (err) {
      notifyError(err instanceof ApiClientError ? err.message : 'Failed to load ERP data.');
    } finally {
      setLoading(false);
    }
  }, [activeOrganizationId, notifyError]);

  const handleExportInvoice = async (invoiceId: number) => {
    setExportingId(invoiceId);
    try {
      const res = await apiRequest<{ sync_status: string; external_reference_id: string | null }>(
        `/api/v1/erp/export/${invoiceId}`,
        { method: 'POST', params: orgParam }
      );
      notifySuccess(
        `Exported Invoice #${invoiceId}: ${res.sync_status}${
          res.external_reference_id ? ` (Ref ${res.external_reference_id})` : ''
        }`
      );
      void loadIntegrations();
    } catch (err) {
      notifyError(err instanceof ApiClientError ? err.message : 'ERP export failed.');
    } finally {
      setExportingId(null);
    }
  };

  useEffect(() => {
    void loadIntegrations();
  }, [loadIntegrations]);

  const handleCreate = async (e: FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      await apiRequest('/api/v1/erp/integrations', {
        method: 'POST',
        params: orgParam,
        body: {
          name,
          adapter_type: adapterType,
          base_url: baseUrl.trim() || undefined,
          auth_type: adapterType === 'mock_erp' ? 'none' : 'api_key',
        },
      });
      notifySuccess('ERP adapter profile created.');
      setName('');
      setBaseUrl('');
      void loadIntegrations();
    } catch (err) {
      notifyError(err instanceof ApiClientError ? err.message : 'Failed to create integration.');
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold text-slate-900">ERP Integrations</h1>
        <p className="text-sm text-slate-500">
          Configure pluggable ERP adapters (`Mock ERP` or `Generic Webhook`). Approved invoices export directly from the Invoice Workbench.
        </p>
      </div>

      {hasPermission('erp:configure') && (
        <Card title="Add ERP Adapter Profile">
          <form onSubmit={handleCreate} className="grid gap-4 sm:grid-cols-3">
            <input
              type="text"
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Connection Name (e.g. Sandbox Mock ERP)"
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <select
              value={adapterType}
              onChange={(e) => setAdapterType(e.target.value as 'mock_erp' | 'generic_webhook')}
              className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
            >
              <option value="mock_erp">Mock ERP Adapter (Testing)</option>
              <option value="generic_webhook">Generic Webhook REST ERP</option>
            </select>
            <input
              type="url"
              disabled={adapterType === 'mock_erp'}
              value={baseUrl}
              onChange={(e) => setBaseUrl(e.target.value)}
              placeholder="https://erp.company.com/api (Webhook only)"
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-100"
            />
            <div className="sm:col-span-3">
              <button
                type="submit"
                disabled={saving}
                className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
              >
                <Plus className="h-3.5 w-3.5" />
                {saving ? 'Saving...' : 'Create Integration'}
              </button>
            </div>
          </form>
        </Card>
      )}

      <Card title="Configured Adapters">
        {loading ? (
          <Spinner label="Loading ERP integrations..." />
        ) : integrations.length === 0 ? (
          <p className="text-sm text-slate-500">
            No custom ERP integration configured yet. Exporting an approved invoice will automatically provision the default Mock ERP adapter.
          </p>
        ) : (
          <div className="space-y-3">
            {integrations.map((cfg) => (
              <div
                key={cfg.id}
                className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-200 bg-slate-50 p-4 text-xs"
              >
                <div className="flex items-center gap-3">
                  <PlugZap className="h-5 w-5 text-blue-600" />
                  <div>
                    <div className="font-semibold text-slate-900">{cfg.name}</div>
                    <div className="text-slate-500">
                      Adapter: <code className="font-mono">{cfg.adapter_type}</code> · Auth:{' '}
                      {cfg.auth_type}
                      {cfg.base_url ? ` · ${cfg.base_url}` : ''}
                    </div>
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <Badge tone={cfg.is_active ? 'success' : 'neutral'}>
                    {cfg.is_active ? 'active' : 'inactive'}
                  </Badge>
                  <span className="text-slate-400">
                    Last tested: {formatDateTime(cfg.last_tested_at)}
                  </span>
                </div>
              </div>
            ))}
          </div>
        )}
      </Card>
      <Card
        title={`Ready for ERP Export (${approvedInvoices.length})`}
        subtitle="Approved invoices awaiting ERP synchronization"
      >
        {approvedInvoices.length === 0 ? (
          <p className="text-xs text-slate-500">
            No approved invoices waiting for export right now.
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200 text-slate-500">
                  <th className="pb-2 font-semibold">Invoice</th>
                  <th className="pb-2 font-semibold">Date</th>
                  <th className="pb-2 text-right font-semibold">Total</th>
                  <th className="pb-2 text-right font-semibold">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {approvedInvoices.map((inv) => (
                  <tr key={inv.id}>
                    <td className="py-2.5">
                      <Link
                        to={`/invoices/${inv.id}`}
                        className="font-semibold text-blue-600 hover:underline"
                      >
                        {inv.invoice_number || `Invoice #${inv.id}`}
                      </Link>
                    </td>
                    <td className="py-2.5 font-mono text-slate-600">
                      {formatShortDate(inv.invoice_date)}
                    </td>
                    <td className="py-2.5 text-right font-mono font-semibold tabular-nums">
                      {formatCurrency(inv.total_amount, inv.currency)}
                    </td>
                    <td className="py-2.5 text-right">
                      <div className="flex items-center justify-end gap-2">
                        <Link
                          to={`/invoices/${inv.id}`}
                          className="inline-flex items-center gap-1 rounded-md border border-slate-200 px-2.5 py-1 font-medium text-slate-700 hover:bg-slate-50"
                        >
                          <ExternalLink className="h-3 w-3" />
                          Inspect
                        </Link>
                        <button
                          type="button"
                          disabled={exportingId === inv.id}
                          onClick={() => void handleExportInvoice(inv.id)}
                          className="inline-flex items-center gap-1 rounded-md bg-blue-600 px-2.5 py-1 font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
                        >
                          <Send className="h-3 w-3" />
                          {exportingId === inv.id ? 'Exporting...' : 'Export to ERP'}
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {syncedInvoices.length > 0 && (
        <Card
          title={`Recently ERP Synced (${syncedInvoices.length})`}
          subtitle="Completed ERP exports with audit trail"
        >
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200 text-slate-500">
                  <th className="pb-2 font-semibold">Invoice</th>
                  <th className="pb-2 text-right font-semibold">Amount</th>
                  <th className="pb-2 font-semibold">Updated</th>
                  <th className="pb-2 text-right font-semibold">Details</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {syncedInvoices.map((inv) => (
                  <tr key={inv.id}>
                    <td className="py-2 font-semibold text-slate-900">
                      {inv.invoice_number || `Invoice #${inv.id}`}
                    </td>
                    <td className="py-2 text-right font-mono tabular-nums">
                      {formatCurrency(inv.total_amount, inv.currency)}
                    </td>
                    <td className="py-2 text-slate-500">{formatDateTime(inv.updated_at)}</td>
                    <td className="py-2 text-right">
                      <Link
                        to={`/invoices/${inv.id}`}
                        className="font-semibold text-blue-600 hover:underline"
                      >
                        View Sync Log
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </div>
  );
}
