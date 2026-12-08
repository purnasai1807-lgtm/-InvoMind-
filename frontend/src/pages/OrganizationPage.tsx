import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { apiRequest, ApiClientError } from '../api/client';
import { useAuth } from '../context/AuthContext';
import type { OrganizationResponse, Paginated } from '../types/api';
import { Badge } from '../components/ui/Badge';
import { Card } from '../components/ui/Card';
import { Spinner } from '../components/ui/Spinner';
import { useToast } from '../components/ui/Toast';

export function OrganizationPage() {
  const { user, refreshProfile } = useAuth();
  const { notifyError, notifySuccess } = useToast();

  const [myOrg, setMyOrg] = useState<OrganizationResponse | null>(null);
  const [allOrgs, setAllOrgs] = useState<OrganizationResponse[]>([]);
  const [loading, setLoading] = useState(true);

  const [name, setName] = useState('');
  const [gstin, setGstin] = useState('');
  const [email, setEmail] = useState('');
  const [phone, setPhone] = useState('');
  const [address, setAddress] = useState('');
  const [saving, setSaving] = useState(false);

  // Super Admin create organization form
  const [newName, setNewName] = useState('');
  const [newGstin, setNewGstin] = useState('');
  const [newEmail, setNewEmail] = useState('');
  const [creatingOrg, setCreatingOrg] = useState(false);

  const isSuperAdmin = user?.role_name === 'super_admin';
  const canEditOrg = isSuperAdmin || user?.role_name === 'organization_admin';

  const loadOrg = useCallback(async () => {
    setLoading(true);
    try {
      if (isSuperAdmin) {
        const res = await apiRequest<Paginated<OrganizationResponse>>('/api/v1/organizations', {
          params: { page: 1, page_size: 100 },
        });
        setAllOrgs(res.items);
      } else {
        const org = await apiRequest<OrganizationResponse>('/api/v1/organizations/me');
        setMyOrg(org);
        setName(org.name);
        setGstin(org.gstin || '');
        setEmail(org.email || '');
        setPhone(org.phone || '');
        setAddress(org.address || '');
      }
    } catch (err) {
      notifyError(err instanceof ApiClientError ? err.message : 'Unable to load organization.');
    } finally {
      setLoading(false);
    }
  }, [isSuperAdmin, notifyError]);

  useEffect(() => {
    void loadOrg();
  }, [loadOrg]);

  const handleCreateOrg = async (e: FormEvent) => {
    e.preventDefault();
    setCreatingOrg(true);
    try {
      await apiRequest('/api/v1/organizations', {
        method: 'POST',
        body: {
          name: newName.trim(),
          gstin: newGstin.trim() || undefined,
          email: newEmail.trim() || undefined,
        },
      });
      notifySuccess(`Organization "${newName.trim()}" created.`);
      setNewName('');
      setNewGstin('');
      setNewEmail('');
      await refreshProfile();
      await loadOrg();
    } catch (err) {
      notifyError(err instanceof ApiClientError ? err.message : 'Failed to create organization.');
    } finally {
      setCreatingOrg(false);
    }
  };

  const handleToggleOrgActive = async (org: OrganizationResponse) => {
    try {
      await apiRequest(`/api/v1/organizations/${org.id}`, {
        method: 'PATCH',
        body: { is_active: !org.is_active },
      });
      notifySuccess(`${org.name} ${org.is_active ? 'deactivated' : 'activated'}.`);
      await refreshProfile();
      await loadOrg();
    } catch (err) {
      notifyError(err instanceof ApiClientError ? err.message : 'Failed to update status.');
    }
  };

  const handleSave = async (e: FormEvent) => {
    e.preventDefault();
    if (!myOrg) return;
    setSaving(true);
    try {
      await apiRequest(`/api/v1/organizations/${myOrg.id}`, {
        method: 'PATCH',
        body: {
          name,
          gstin: gstin.trim() || undefined,
          email: email.trim() || undefined,
          phone: phone.trim() || undefined,
          address: address.trim() || undefined,
        },
      });
      notifySuccess('Organization settings updated.');
      await refreshProfile();
      await loadOrg();
    } catch (err) {
      notifyError(err instanceof ApiClientError ? err.message : 'Failed to update organization.');
    } finally {
      setSaving(false);
    }
  };

  if (loading) return <Spinner label="Loading organization settings..." />;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold text-slate-900">Organization Settings</h1>
        <p className="text-sm text-slate-500">
          Multi-tenant company details used for GSTIN buyer matching and data isolation.
        </p>
      </div>

      {isSuperAdmin ? (
        <div className="space-y-6">
          <Card title="Create Organization (Super Admin)">
            <form onSubmit={handleCreateOrg} className="grid gap-4 sm:grid-cols-3 text-sm">
              <input
                type="text"
                required
                minLength={2}
                value={newName}
                onChange={(e) => setNewName(e.target.value)}
                placeholder="Organization Name"
                className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
              <input
                type="text"
                maxLength={20}
                value={newGstin}
                onChange={(e) => setNewGstin(e.target.value.toUpperCase())}
                placeholder="GSTIN (optional)"
                className="rounded-lg border border-slate-300 px-3 py-2 font-mono text-sm"
              />
              <input
                type="email"
                value={newEmail}
                onChange={(e) => setNewEmail(e.target.value)}
                placeholder="Billing Email (optional)"
                className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
              <div className="sm:col-span-3">
                <button
                  type="submit"
                  disabled={creatingOrg}
                  className="rounded-lg bg-blue-600 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
                >
                  {creatingOrg ? 'Creating...' : 'Create Organization'}
                </button>
              </div>
            </form>
          </Card>

          <Card title="All Registered Organizations (Super Admin)">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-200 text-slate-500">
                    <th className="pb-2">ID</th>
                    <th className="pb-2">Name</th>
                    <th className="pb-2">Slug</th>
                    <th className="pb-2">GSTIN</th>
                    <th className="pb-2">Status</th>
                    <th className="pb-2 text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {allOrgs.map((org) => (
                    <tr key={org.id}>
                      <td className="py-2.5 font-mono">{org.id}</td>
                      <td className="py-2.5 font-semibold text-slate-900">{org.name}</td>
                      <td className="py-2.5 font-mono text-slate-600">{org.slug}</td>
                      <td className="py-2.5 font-mono">{org.gstin || '—'}</td>
                      <td className="py-2.5">
                        <Badge tone={org.is_active ? 'success' : 'danger'}>
                          {org.is_active ? 'active' : 'inactive'}
                        </Badge>
                      </td>
                      <td className="py-2.5 text-right">
                        <button
                          type="button"
                          onClick={() => void handleToggleOrgActive(org)}
                          className="rounded-md border border-slate-200 px-2.5 py-1 font-medium text-slate-700 hover:bg-slate-50"
                        >
                          {org.is_active ? 'Deactivate' : 'Activate'}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
        </div>
      ) : (
        myOrg && (
          <Card title={`${myOrg.name} (${myOrg.slug})`}>
            <form onSubmit={handleSave} className="grid gap-4 sm:grid-cols-2">
              <div>
                <label className="block text-xs font-semibold text-slate-700">Name</label>
                <input
                  type="text"
                  disabled={!canEditOrg}
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-100"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-700">GSTIN</label>
                <input
                  type="text"
                  disabled={!canEditOrg}
                  value={gstin}
                  onChange={(e) => setGstin(e.target.value.toUpperCase())}
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 font-mono text-sm disabled:bg-slate-100"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-700">Billing Email</label>
                <input
                  type="email"
                  disabled={!canEditOrg}
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-100"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-700">Phone</label>
                <input
                  type="text"
                  disabled={!canEditOrg}
                  value={phone}
                  onChange={(e) => setPhone(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-100"
                />
              </div>
              <div className="sm:col-span-2">
                <label className="block text-xs font-semibold text-slate-700">Address</label>
                <input
                  type="text"
                  disabled={!canEditOrg}
                  value={address}
                  onChange={(e) => setAddress(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-100"
                />
              </div>
              {canEditOrg && (
                <div className="sm:col-span-2">
                  <button
                    type="submit"
                    disabled={saving}
                    className="rounded-lg bg-blue-600 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
                  >
                    {saving ? 'Saving...' : 'Update Organization'}
                  </button>
                </div>
              )}
            </form>
          </Card>
        )
      )}
    </div>
  );
}
