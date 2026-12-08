import { useCallback, useEffect, useState } from 'react';
import { NavLink, Outlet, useNavigate } from 'react-router-dom';
import {
  Activity,
  AlertTriangle,
  Bell,
  Building2,
  CheckCheck,
  CheckSquare,
  FileSpreadsheet,
  LayoutDashboard,
  LogOut,
  Menu,
  PlugZap,
  ShieldCheck,
  UserCircle,
  Users,
  X,
} from 'lucide-react';
import { apiRequest } from '../../api/client';
import { useAuth } from '../../context/AuthContext';
import type { DetailedHealthResponse, NotificationResponse } from '../../types/api';
import { formatDateTime } from '../../utils/format';

interface NavItem {
  to: string;
  label: string;
  icon: typeof LayoutDashboard;
  permission?: string;
}

const NAV_ITEMS: NavItem[] = [
  { to: '/dashboard', label: 'Dashboard', icon: LayoutDashboard, permission: 'analytics:read' },
  { to: '/invoices', label: 'Invoices & Intake', icon: FileSpreadsheet, permission: 'invoices:read' },
  { to: '/action-center', label: 'Action Center', icon: AlertTriangle, permission: 'invoices:read' },
  { to: '/approvals', label: 'Approvals Queue', icon: CheckSquare, permission: 'approvals:review' },
  { to: '/vendors', label: 'Vendors', icon: Building2, permission: 'invoices:read' },
  { to: '/erp', label: 'ERP Sync', icon: PlugZap, permission: 'erp:export' },
  { to: '/users', label: 'Team & RBAC', icon: Users, permission: 'users:read' },
  { to: '/organization', label: 'Organization', icon: ShieldCheck },
  { to: '/audit-logs', label: 'Audit Logs', icon: Activity, permission: 'audit:read' },
  { to: '/profile', label: 'Profile & Security', icon: UserCircle },
];

export function AppLayout() {
  const {
    user,
    logout,
    hasPermission,
    activeOrganizationId,
    availableOrganizations,
    setActiveOrganizationId,
  } = useAuth();
  const navigate = useNavigate();

  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [notifOpen, setNotifOpen] = useState(false);
  const [notifications, setNotifications] = useState<NotificationResponse[]>([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [health, setHealth] = useState<DetailedHealthResponse | null>(null);

  const loadHeaderSignals = useCallback(async () => {
    try {
      const [notifRes, healthRes] = await Promise.all([
        apiRequest<{ items: NotificationResponse[]; unread_count: number }>(
          '/api/v1/notifications',
          { params: { limit: 15 } }
        ),
        apiRequest<DetailedHealthResponse>('/api/v1/health', { auth: false }),
      ]);
      setNotifications(notifRes.items);
      setUnreadCount(notifRes.unread_count);
      setHealth(healthRes);
    } catch {
      // Keep UI responsive even if polling fails temporarily
    }
  }, []);

  useEffect(() => {
    void loadHeaderSignals();
    const timer = window.setInterval(() => {
      void loadHeaderSignals();
    }, 30000);
    return () => window.clearInterval(timer);
  }, [loadHeaderSignals]);

  const handleMarkRead = async (id: number) => {
    try {
      await apiRequest(`/api/v1/notifications/${id}/read`, { method: 'POST' });
      setNotifications((prev) =>
        prev.map((n) => (n.id === id ? { ...n, is_read: true } : n))
      );
      setUnreadCount((c) => Math.max(0, c - 1));
    } catch {
      // ignore
    }
  };

  const handleMarkAllRead = async () => {
    try {
      await apiRequest('/api/v1/notifications/read-all', { method: 'POST' });
      setNotifications((prev) => prev.map((n) => ({ ...n, is_read: true })));
      setUnreadCount(0);
    } catch {
      // ignore
    }
  };

  const handleLogout = async () => {
    await logout();
    navigate('/login');
  };

  const visibleNav = NAV_ITEMS.filter(
    (item) => !item.permission || hasPermission(item.permission)
  );

  return (
    <div className="flex min-h-screen bg-slate-50 text-slate-900">
      {/* Mobile backdrop */}
      {sidebarOpen && (
        <div
          className="fixed inset-0 z-30 bg-slate-900/40 lg:hidden"
          onClick={() => setSidebarOpen(false)}
        />
      )}

      {/* Left Sidebar (PPT Navy Theme) */}
      <aside
        className={`fixed inset-y-0 left-0 z-40 flex w-64 flex-col border-r border-slate-800 bg-[#0B1528] text-slate-200 transition-transform lg:static lg:translate-x-0 ${
          sidebarOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        <div className="flex h-16 items-center justify-between border-b border-slate-800/80 px-5">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-emerald-500 text-sm font-bold text-slate-950">
              IM
            </div>
            <div>
              <div className="text-sm font-bold tracking-tight text-white">InvoMind</div>
              <div className="text-[11px] font-medium text-emerald-400">Agentic Invoice AI</div>
            </div>
          </div>
          <button
            type="button"
            onClick={() => setSidebarOpen(false)}
            className="rounded-md p-1 text-slate-400 hover:bg-slate-800 lg:hidden"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <nav className="flex-1 space-y-1 overflow-y-auto px-3 py-4">
          {visibleNav.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                onClick={() => setSidebarOpen(false)}
                className={({ isActive }) =>
                  `flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors ${
                    isActive
                      ? 'bg-blue-600/20 text-emerald-300 ring-1 ring-blue-500/30'
                      : 'text-slate-300 hover:bg-slate-800/70 hover:text-white'
                  }`
                }
              >
                <Icon className="h-4 w-4 shrink-0" />
                <span>{item.label}</span>
              </NavLink>
            );
          })}
        </nav>

        <div className="border-t border-slate-800/80 p-4">
          <div className="rounded-lg bg-slate-900/80 p-3 text-xs ring-1 ring-slate-800">
            <div className="font-semibold text-white">{user?.full_name}</div>
            <div className="mt-0.5 truncate text-slate-400">{user?.email}</div>
            <div className="mt-2 flex items-center justify-between">
              <span className="inline-flex items-center rounded-full bg-emerald-500/15 px-2 py-0.5 text-[11px] font-semibold text-emerald-300">
                {user?.role_display_name || user?.role_name}
              </span>
            </div>
          </div>
          <button
            type="button"
            onClick={handleLogout}
            className="mt-3 flex w-full items-center justify-center gap-2 rounded-lg border border-slate-700 px-3 py-2 text-xs font-medium text-slate-300 hover:bg-slate-800 hover:text-white"
          >
            <LogOut className="h-3.5 w-3.5" />
            Sign Out
          </button>
        </div>
      </aside>

      {/* Main Content Area */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 flex h-16 items-center justify-between border-b border-slate-200 bg-white/95 px-4 backdrop-blur-xs sm:px-6">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setSidebarOpen(true)}
              className="rounded-lg border border-slate-200 p-2 text-slate-600 hover:bg-slate-100 lg:hidden"
            >
              <Menu className="h-4 w-4" />
            </button>

            {user?.organization ? (
              <div className="flex items-center gap-2 text-sm">
                <Building2 className="h-4 w-4 text-slate-400" />
                <span className="font-semibold text-slate-800">{user.organization.name}</span>
                <span className="hidden text-xs text-slate-400 sm:inline">
                  ({user.organization.slug})
                </span>
              </div>
            ) : (
              availableOrganizations.length > 0 && (
                <div className="flex items-center gap-2 text-sm">
                  <Building2 className="h-4 w-4 text-blue-600" />
                  <select
                    value={activeOrganizationId ?? ''}
                    onChange={(e) =>
                      setActiveOrganizationId(e.target.value ? Number(e.target.value) : null)
                    }
                    className="rounded-lg border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-800"
                  >
                    {availableOrganizations.map((org) => (
                      <option key={org.id} value={org.id}>
                        {org.name} (#{org.id})
                      </option>
                    ))}
                  </select>
                </div>
              )
            )}
          </div>

          <div className="flex items-center gap-3">
            {health && (
              <div className="hidden items-center gap-2 rounded-full border border-slate-200 bg-slate-50 px-3 py-1 text-xs sm:flex">
                <span
                  className={`h-2 w-2 rounded-full ${
                    health.status === 'ok' ? 'bg-emerald-500' : 'bg-amber-500'
                  }`}
                />
                <span className="font-medium text-slate-600">
                  API {health.status.toUpperCase()}
                </span>
              </div>
            )}

            {/* Notifications Popover */}
            <div className="relative">
              <button
                type="button"
                onClick={() => setNotifOpen((o) => !o)}
                className="relative rounded-lg border border-slate-200 p-2 text-slate-600 hover:bg-slate-100"
                aria-label="Notifications"
              >
                <Bell className="h-4 w-4" />
                {unreadCount > 0 && (
                  <span className="absolute -right-1 -top-1 flex h-4 min-w-4 items-center justify-center rounded-full bg-rose-600 px-1 text-[10px] font-bold text-white">
                    {unreadCount}
                  </span>
                )}
              </button>

              {notifOpen && (
                <div className="absolute right-0 mt-2 w-80 rounded-xl border border-slate-200 bg-white shadow-xl">
                  <div className="flex items-center justify-between border-b border-slate-100 px-4 py-3">
                    <span className="text-xs font-semibold text-slate-800">
                      Notifications ({unreadCount} unread)
                    </span>
                    <div className="flex items-center gap-3">
                      {unreadCount > 0 && (
                        <button
                          type="button"
                          onClick={() => void handleMarkAllRead()}
                          className="text-xs font-medium text-blue-600 hover:text-blue-800"
                        >
                          Mark all read
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => setNotifOpen(false)}
                        className="text-xs text-slate-400 hover:text-slate-700"
                      >
                        Close
                      </button>
                    </div>
                  </div>
                  <div className="max-h-80 divide-y divide-slate-100 overflow-y-auto">
                    {notifications.length === 0 ? (
                      <div className="p-4 text-center text-xs text-slate-500">
                        No notifications yet.
                      </div>
                    ) : (
                      notifications.map((n) => (
                        <div
                          key={n.id}
                          className={`p-3 text-xs ${n.is_read ? 'bg-white' : 'bg-blue-50/40'}`}
                        >
                          <div className="flex items-start justify-between gap-2">
                            <span className="font-semibold text-slate-800">{n.title}</span>
                            {!n.is_read && (
                              <button
                                type="button"
                                onClick={() => void handleMarkRead(n.id)}
                                title="Mark as read"
                                className="text-blue-600 hover:text-blue-800"
                              >
                                <CheckCheck className="h-3.5 w-3.5" />
                              </button>
                            )}
                          </div>
                          <p className="mt-1 text-slate-600">{n.message}</p>
                          <div className="mt-1.5 flex items-center justify-between">
                            <span className="text-[10px] text-slate-400">
                              {formatDateTime(n.created_at)}
                            </span>
                            {n.invoice_id && (
                              <button
                                type="button"
                                onClick={() => {
                                  if (!n.is_read) void handleMarkRead(n.id);
                                  setNotifOpen(false);
                                  navigate(`/invoices/${n.invoice_id}`);
                                }}
                                className="text-[11px] font-semibold text-blue-600 hover:underline"
                              >
                                Open Invoice #{n.invoice_id}
                              </button>
                            )}
                          </div>
                        </div>
                      ))
                    )}
                  </div>
                </div>
              )}
            </div>
          </div>
        </header>

        <main className="mx-auto w-full max-w-7xl flex-1 p-4 sm:p-6">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
