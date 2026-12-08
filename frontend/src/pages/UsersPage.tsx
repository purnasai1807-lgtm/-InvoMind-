import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { Pencil, Plus, UserCheck, UserX, X } from 'lucide-react';
import { apiRequest, ApiClientError } from '../api/client';
import { useAuth } from '../context/AuthContext';
import type { AdminRoleSummary, Paginated, UserResponse } from '../types/api';
import { Badge } from '../components/ui/Badge';
import { Card } from '../components/ui/Card';
import { Spinner } from '../components/ui/Spinner';
import { useToast } from '../components/ui/Toast';
import { formatDateTime } from '../utils/format';

export function UsersPage() {
  const { user, activeOrganizationId, hasPermission } = useAuth();
  const { notifyError, notifySuccess } = useToast();

  const [users, setUsers] = useState<UserResponse[]>([]);
  const [roles, setRoles] = useState<AdminRoleSummary[]>([]);
  const [loading, setLoading] = useState(true);

  const [showCreate, setShowCreate] = useState(false);
  const [email, setEmail] = useState('');
  const [fullName, setFullName] = useState('');
  const [password, setPassword] = useState('');
  const [roleName, setRoleName] = useState('employee');
  const [creating, setCreating] = useState(false);

  // Edit existing user state
  const [editingUser, setEditingUser] = useState<UserResponse | null>(null);
  const [editFullName, setEditFullName] = useState('');
  const [editRoleName, setEditRoleName] = useState('employee');
  const [updating, setUpdating] = useState(false);

  const orgParam = activeOrganizationId ? { organization_id: activeOrganizationId } : {};

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const [usersRes, rolesRes] = await Promise.all([
        apiRequest<Paginated<UserResponse>>('/api/v1/users', {
          params: { page: 1, page_size: 100, ...orgParam },
        }),
        apiRequest<AdminRoleSummary[]>('/api/v1/admin/roles'),
      ]);
      setUsers(usersRes.items);
      setRoles(rolesRes);
    } catch (err) {
      notifyError(err instanceof ApiClientError ? err.message : 'Failed to load team users.');
    } finally {
      setLoading(false);
    }
  }, [activeOrganizationId, notifyError]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleCreateUser = async (e: FormEvent) => {
    e.preventDefault();
    setCreating(true);
    try {
      await apiRequest('/api/v1/users', {
        method: 'POST',
        body: {
          email,
          full_name: fullName,
          password,
          role_name: roleName,
          organization_id: activeOrganizationId ?? undefined,
        },
      });
      notifySuccess(`Created user ${email}.`);
      setEmail('');
      setFullName('');
      setPassword('');
      setShowCreate(false);
      void loadData();
    } catch (err) {
      notifyError(err instanceof ApiClientError ? err.message : 'Unable to create user.');
    } finally {
      setCreating(false);
    }
  };

  const startEditUser = (target: UserResponse) => {
    setEditingUser(target);
    setEditFullName(target.full_name);
    setEditRoleName(target.role_name);
  };

  const handleUpdateUser = async (e: FormEvent) => {
    e.preventDefault();
    if (!editingUser) return;
    setUpdating(true);
    try {
      await apiRequest(`/api/v1/users/${editingUser.id}`, {
        method: 'PATCH',
        body: {
          full_name: editFullName.trim(),
          role_name: editRoleName,
        },
      });
      notifySuccess(`Updated ${editingUser.email}.`);
      setEditingUser(null);
      void loadData();
    } catch (err) {
      notifyError(err instanceof ApiClientError ? err.message : 'Unable to update user.');
    } finally {
      setUpdating(false);
    }
  };

  const handleToggleActive = async (target: UserResponse) => {
    const endpoint = target.is_active ? 'deactivate' : 'activate';
    try {
      await apiRequest(`/api/v1/users/${target.id}/${endpoint}`, { method: 'POST' });
      notifySuccess(`User ${target.email} ${endpoint}d.`);
      void loadData();
    } catch (err) {
      notifyError(err instanceof ApiClientError ? err.message : 'Status update failed.');
    }
  };

  const assignableRoles = roles.filter(
    (r) => user?.role_name === 'super_admin' || r.name !== 'super_admin'
  );

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-900">Team &amp; RBAC Management</h1>
          <p className="text-sm text-slate-500">
            Manage organization members, assign role permissions, and activate/deactivate accounts.
          </p>
        </div>
        {hasPermission('users:manage') && (
          <button
            type="button"
            onClick={() => setShowCreate((s) => !s)}
            className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-blue-700"
          >
            <Plus className="h-3.5 w-3.5" />
            Invite / Add User
          </button>
        )}
      </div>

      {showCreate && (
        <Card title="Create Team Member">
          <form onSubmit={handleCreateUser} className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <input
              type="text"
              required
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              placeholder="Full Name"
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <input
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="user@company.com"
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <input
              type="password"
              required
              minLength={8}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Strong password (8+ chars)"
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <select
              value={roleName}
              onChange={(e) => setRoleName(e.target.value)}
              className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
            >
              {assignableRoles.map((r) => (
                <option key={r.name} value={r.name}>
                  {r.display_name}
                </option>
              ))}
            </select>
            <div className="sm:col-span-2 lg:col-span-4">
              <button
                type="submit"
                disabled={creating}
                className="rounded-lg bg-slate-900 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800"
              >
                {creating ? 'Creating...' : 'Create User'}
              </button>
            </div>
          </form>
        </Card>
      )}

      {editingUser && (
        <Card
          title={`Edit Member: ${editingUser.email}`}
          actions={
            <button
              type="button"
              onClick={() => setEditingUser(null)}
              className="rounded-md p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
            >
              <X className="h-4 w-4" />
            </button>
          }
        >
          <form onSubmit={handleUpdateUser} className="grid gap-4 sm:grid-cols-3 text-sm">
            <div>
              <label className="block text-xs font-semibold text-slate-600">Full Name</label>
              <input
                type="text"
                required
                minLength={2}
                value={editFullName}
                onChange={(e) => setEditFullName(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-600">Role</label>
              <select
                value={editRoleName}
                onChange={(e) => setEditRoleName(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
              >
                {assignableRoles.map((r) => (
                  <option key={r.name} value={r.name}>
                    {r.display_name}
                  </option>
                ))}
              </select>
            </div>
            <div className="flex items-end gap-2">
              <button
                type="submit"
                disabled={updating}
                className="rounded-lg bg-blue-600 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
              >
                {updating ? 'Saving...' : 'Save Role & Name'}
              </button>
              <button
                type="button"
                onClick={() => setEditingUser(null)}
                className="rounded-lg border border-slate-200 px-4 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
              >
                Cancel
              </button>
            </div>
          </form>
        </Card>
      )}

      <Card title="Organization Users">
        {loading ? (
          <Spinner label="Loading team members..." />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200 text-slate-500">
                  <th className="pb-2.5 font-semibold">User</th>
                  <th className="pb-2.5 font-semibold">Role</th>
                  <th className="pb-2.5 font-semibold">Status</th>
                  <th className="pb-2.5 font-semibold">Last Login</th>
                  <th className="pb-2.5 text-right font-semibold">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {users.map((u) => (
                  <tr key={u.id}>
                    <td className="py-3">
                      <div className="font-semibold text-slate-900">{u.full_name}</div>
                      <div className="text-slate-500">{u.email}</div>
                    </td>
                    <td className="py-3">
                      <Badge tone="info">{u.role_display_name}</Badge>
                    </td>
                    <td className="py-3">
                      <Badge tone={u.is_active ? 'success' : 'danger'}>
                        {u.is_active ? 'active' : 'inactive'}
                      </Badge>
                    </td>
                    <td className="py-3 text-slate-500">{formatDateTime(u.last_login_at)}</td>
                    <td className="py-3 text-right">
                      {hasPermission('users:manage') && u.id !== user?.id && (
                        <div className="flex items-center justify-end gap-1.5">
                          <button
                            type="button"
                            onClick={() => startEditUser(u)}
                            className="inline-flex items-center gap-1 rounded-md border border-slate-200 px-2.5 py-1 font-medium text-slate-700 hover:bg-slate-50"
                          >
                            <Pencil className="h-3 w-3" />
                            Edit
                          </button>
                          <button
                            type="button"
                            onClick={() => void handleToggleActive(u)}
                            className="inline-flex items-center gap-1 rounded-md border border-slate-200 px-2.5 py-1 font-medium text-slate-700 hover:bg-slate-50"
                          >
                            {u.is_active ? (
                              <>
                                <UserX className="h-3.5 w-3.5 text-rose-600" />
                                Deactivate
                              </>
                            ) : (
                              <>
                                <UserCheck className="h-3.5 w-3.5 text-emerald-600" />
                                Activate
                              </>
                            )}
                          </button>
                        </div>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <Card title="System RBAC Roles & Permissions">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {roles.map((r) => (
            <div key={r.id} className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs">
              <div className="font-bold text-slate-900">{r.display_name}</div>
              <p className="mt-0.5 text-slate-500">{r.description}</p>
              <div className="mt-2 flex flex-wrap gap-1">
                {r.permissions.map((p) => (
                  <code
                    key={p}
                    className="rounded bg-white px-1.5 py-0.5 font-mono text-[10px] text-slate-700 ring-1 ring-slate-200"
                  >
                    {p}
                  </code>
                ))}
              </div>
            </div>
          ))}
        </div>
      </Card>
    </div>
  );
}
