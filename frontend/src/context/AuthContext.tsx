import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { useNavigate } from "react-router-dom";
import {
  fetchCurrentUser,
  loginUser,
  logoutUser,
  registerUser,
} from "../api/auth";
import {
  clearAuthSession,
  getStoredAccessToken,
  getStoredRefreshToken,
  getStoredUser,
  saveAuthSession,
  saveAuthTokens,
  saveStoredUser,
  setSessionExpiredHandler,
} from "../api/client";
import type {
  LoginRequest,
  RegisterRequest,
  UserResponse,
} from "../types/api";

interface AuthContextValue {
  user: UserResponse | null;
  isAuthenticated: boolean;
  isLoading: boolean;
  login: (payload: LoginRequest) => Promise<void>;
  register: (payload: RegisterRequest) => Promise<UserResponse>;
  hydrateSessionFromTokens: (accessToken: string, refreshToken: string) => Promise<void>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const navigate = useNavigate();
  const [user, setUser] = useState<UserResponse | null>(() => getStoredUser());
  const [isLoading, setIsLoading] = useState<boolean>(() => Boolean(getStoredAccessToken()));

  useEffect(() => {
    setSessionExpiredHandler(() => {
      setUser(null);
      navigate("/login", { replace: true });
    });
    return () => setSessionExpiredHandler(null);
  }, [navigate]);

  useEffect(() => {
    const token = getStoredAccessToken();
    if (!token) {
      return;
    }

    let cancelled = false;
    fetchCurrentUser()
      .then((currentUser) => {
        if (!cancelled) {
          saveStoredUser(currentUser);
          setUser(currentUser);
        }
      })
      .catch(() => {
        if (!cancelled) {
          clearAuthSession();
          setUser(null);
        }
      })
      .finally(() => {
        if (!cancelled) {
          setIsLoading(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, []);

  const login = useCallback(async (payload: LoginRequest) => {
    const tokens = await loginUser(payload);
    saveAuthSession(tokens);
    setUser(tokens.user);
  }, []);

  const register = useCallback(async (payload: RegisterRequest) => {
    return registerUser(payload);
  }, []);

  const hydrateSessionFromTokens = useCallback(
    async (accessToken: string, refreshToken: string) => {
      saveAuthTokens(accessToken, refreshToken);
      try {
        const currentUser = await fetchCurrentUser();
        saveStoredUser(currentUser);
        setUser(currentUser);
      } catch (err) {
        clearAuthSession();
        setUser(null);
        throw err;
      }
    },
    [],
  );

  const logout = useCallback(async () => {
    const refreshToken = getStoredRefreshToken();
    if (refreshToken) {
      try {
        await logoutUser({ refresh_token: refreshToken });
      } catch {
        // Proceed with local session teardown even if network/token already expired
      }
    }
    clearAuthSession();
    setUser(null);
    navigate("/login", { replace: true });
  }, [navigate]);

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      isAuthenticated: Boolean(user && getStoredAccessToken()),
      isLoading,
      login,
      register,
      hydrateSessionFromTokens,
      logout,
    }),
    [user, isLoading, login, register, hydrateSessionFromTokens, logout],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside an AuthProvider");
  }
  return ctx;
}
