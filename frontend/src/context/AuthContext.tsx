import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react';
import {
  apiRequest,
  getStoredTokens,
  registerSessionExpiredHandler,
  saveStoredTokens,
} from '../api/client';
import type {
  AuthResponse,
  OrganizationResponse,
  Paginated,
  UserResponse,
} from '../types/api';

interface RegisterPayload {
  email: string;
  full_name: string;
  password: string;
  organization_name: string;
  organization_slug?: string;
  organization_gstin?: string;
}

interface AuthContextValue {
  user: UserResponse | null;
  isLoading: boolean;
  isAuthenticated: boolean;
  activeOrganizationId: number | null;
  availableOrganizations: OrganizationResponse[];
  setActiveOrganizationId: (orgId: number | null) => void;
  hasPermission: (permission: string) => boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (payload: RegisterPayload) => Promise<void>;
  logout: () => Promise<void>;
  refreshProfile: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<UserResponse | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [availableOrganizations, setAvailableOrganizations] = useState<OrganizationResponse[]>([]);
  const [selectedSuperAdminOrgId, setSelectedSuperAdminOrgId] = useState<number | null>(null);

  const loadOrganizationsIfSuperAdmin = useCallback(async (loadedUser: UserResponse) => {
    if (loadedUser.role_name === 'super_admin' && loadedUser.organization_id === null) {
      try {
        const res = await apiRequest<Paginated<OrganizationResponse>>('/api/v1/organizations', {
          params: { page: 1, page_size: 100 },
        });
        setAvailableOrganizations(res.items);
        setSelectedSuperAdminOrgId((prev) => prev ?? res.items[0]?.id ?? null);
      } catch {
        setAvailableOrganizations([]);
      }
    } else {
      setAvailableOrganizations([]);
      setSelectedSuperAdminOrgId(null);
    }
  }, []);

  const refreshProfile = useCallback(async () => {
    const tokens = getStoredTokens();
    if (!tokens) {
      setUser(null);
      setIsLoading(false);
      return;
    }
    try {
      const me = await apiRequest<UserResponse>('/api/v1/users/me');
      setUser(me);
      await loadOrganizationsIfSuperAdmin(me);
    } catch {
      saveStoredTokens(null);
      setUser(null);
    } finally {
      setIsLoading(false);
    }
  }, [loadOrganizationsIfSuperAdmin]);

  useEffect(() => {
    registerSessionExpiredHandler(() => {
      saveStoredTokens(null);
      setUser(null);
    });
    void refreshProfile();
  }, [refreshProfile]);

  const login = useCallback(
    async (email: string, password: string) => {
      const res = await apiRequest<AuthResponse>('/api/v1/auth/login', {
        method: 'POST',
        auth: false,
        body: { email, password },
      });
      saveStoredTokens(res.tokens);
      setUser(res.user);
      await loadOrganizationsIfSuperAdmin(res.user);
    },
    [loadOrganizationsIfSuperAdmin]
  );

  const register = useCallback(
    async (payload: RegisterPayload) => {
      const res = await apiRequest<AuthResponse>('/api/v1/auth/register', {
        method: 'POST',
        auth: false,
        body: payload,
      });
      saveStoredTokens(res.tokens);
      setUser(res.user);
      await loadOrganizationsIfSuperAdmin(res.user);
    },
    [loadOrganizationsIfSuperAdmin]
  );

  const logout = useCallback(async () => {
    try {
      if (getStoredTokens()) {
        await apiRequest('/api/v1/auth/logout', { method: 'POST' });
      }
    } catch {
      // Clear local session regardless of network outcome
    } finally {
      saveStoredTokens(null);
      setUser(null);
      setAvailableOrganizations([]);
      setSelectedSuperAdminOrgId(null);
    }
  }, []);

  const hasPermission = useCallback(
    (permission: string) => {
      if (!user) return false;
      return user.permissions.includes(permission);
    },
    [user]
  );

  const activeOrganizationId = user?.organization_id ?? selectedSuperAdminOrgId;

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      isLoading,
      isAuthenticated: Boolean(user),
      activeOrganizationId,
      availableOrganizations,
      setActiveOrganizationId: setSelectedSuperAdminOrgId,
      hasPermission,
      login,
      register,
      logout,
      refreshProfile,
    }),
    [
      user,
      isLoading,
      activeOrganizationId,
      availableOrganizations,
      hasPermission,
      login,
      register,
      logout,
      refreshProfile,
    ]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used within AuthProvider');
  return ctx;
}
