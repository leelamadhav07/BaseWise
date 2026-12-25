import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { connectDatabase, disconnectDatabase, getDatabaseStatus } from "../api/database";
import { fetchSchema, refreshSchema as refreshSchemaApi } from "../api/schema";
import { useAuth } from "./AuthContext";
import type { SchemaResponse } from "../types/api";

export interface ConnectionMeta {
  database: string | null;
  provider: string | null;
  mode: string | null;
  tableCount: number | null;
}

interface CachedConnectionState {
  isConnected: boolean;
  connectionMeta: ConnectionMeta | null;
}

interface DatabaseContextValue {
  isConnected: boolean;
  isChecking: boolean;
  connectionMeta: ConnectionMeta | null;
  schema: SchemaResponse | null;
  schemaLoading: boolean;
  refreshStatus: () => Promise<void>;
  refreshSchema: (force?: boolean) => Promise<void>;
  connect: (databaseUrl?: string) => Promise<void>;
  disconnect: () => Promise<void>;
}

const CACHE_PREFIX = "basewise_connection_state_";

function cacheKey(userId: number | null): string {
  return `${CACHE_PREFIX}${userId ?? "anonymous"}`;
}

function readCachedState(userId: number | null): CachedConnectionState | null {
  if (userId === null) return null;
  try {
    const raw = sessionStorage.getItem(cacheKey(userId));
    if (!raw) return null;
    const parsed = JSON.parse(raw) as CachedConnectionState;
    if (!parsed || typeof parsed.isConnected !== "boolean") return null;
    return {
      isConnected: parsed.isConnected,
      connectionMeta: parsed.connectionMeta ?? null,
    };
  } catch {
    return null;
  }
}

function writeCachedState(
  userId: number | null,
  state: CachedConnectionState,
): void {
  if (userId === null) return;
  try {
    if (!state.isConnected) {
      sessionStorage.removeItem(cacheKey(userId));
      return;
    }
    sessionStorage.setItem(cacheKey(userId), JSON.stringify(state));
  } catch {
    // sessionStorage may be unavailable (private mode); connection state still works in memory.
  }
}

function clearAllCachedStates(): void {
  try {
    const keys: string[] = [];
    for (let index = 0; index < sessionStorage.length; index += 1) {
      const key = sessionStorage.key(index);
      if (key?.startsWith(CACHE_PREFIX)) keys.push(key);
    }
    keys.forEach((key) => sessionStorage.removeItem(key));
  } catch {
    // ignore storage errors
  }
}

const DatabaseContext = createContext<DatabaseContextValue | null>(null);

export function DatabaseProvider({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  const userId = user?.id ?? null;

  const [isConnected, setIsConnected] = useState(
    () => readCachedState(userId)?.isConnected ?? false,
  );
  const [isChecking, setIsChecking] = useState(
    () => !(readCachedState(userId)?.isConnected ?? false),
  );
  const [connectionMeta, setConnectionMeta] = useState<ConnectionMeta | null>(
    () => readCachedState(userId)?.connectionMeta ?? null,
  );
  const [schema, setSchema] = useState<SchemaResponse | null>(null);
  const [schemaLoading, setSchemaLoading] = useState(false);

  const persist = useCallback(
    (connected: boolean, meta: ConnectionMeta | null) => {
      writeCachedState(userId, { isConnected: connected, connectionMeta: meta });
    },
    [userId],
  );

  const applyDisconnected = useCallback(() => {
    setIsConnected(false);
    setConnectionMeta(null);
    setSchema(null);
    persist(false, null);
  }, [persist]);

  const fetchSchemaForConnection = useCallback(async (): Promise<SchemaResponse | null> => {
    setSchemaLoading(true);
    try {
      const loaded = await fetchSchema();
      setSchema(loaded);
      return loaded;
    } catch {
      setSchema(null);
      return null;
    } finally {
      setSchemaLoading(false);
    }
  }, []);

  const refreshStatus = useCallback(async () => {
    if (userId === null) {
      setIsChecking(false);
      return;
    }
    setIsChecking(true);
    try {
      const status = await getDatabaseStatus();
      if (!status.connected) {
        applyDisconnected();
        return;
      }
      setIsConnected(true);
      const loaded = await fetchSchemaForConnection();
      const meta: ConnectionMeta = {
        database: status.database ?? null,
        provider: status.provider ?? null,
        mode: status.mode ?? null,
        tableCount: loaded ? Object.keys(loaded.tables).length : null,
      };
      setConnectionMeta(meta);
      persist(true, meta);
    } catch {
      applyDisconnected();
    } finally {
      setIsChecking(false);
    }
  }, [userId, applyDisconnected, fetchSchemaForConnection, persist]);

  const refreshSchema = useCallback(async (force: boolean = false): Promise<void> => {
    const loaded = await (force ? refreshSchemaApi() : fetchSchemaForConnection());
    if (!loaded) return;
    setSchema(loaded);
    setConnectionMeta((previous) => {
      const next: ConnectionMeta = {
        database: previous?.database ?? null,
        provider: previous?.provider ?? null,
        mode: previous?.mode ?? null,
        tableCount: Object.keys(loaded.tables).length,
      };
      persist(true, next);
      return next;
    });
  }, [fetchSchemaForConnection, persist, refreshSchemaApi]);

  const connect = useCallback(
    async (databaseUrl?: string) => {
      if (databaseUrl) {
        await connectDatabase({ database_url: databaseUrl });
      }
      await refreshStatus();
    },
    [refreshStatus],
  );

  const disconnect = useCallback(async () => {
    try {
      await disconnectDatabase();
    } finally {
      applyDisconnected();
    }
  }, [applyDisconnected]);

  useEffect(() => {
    if (userId === null) {
      clearAllCachedStates();
      setIsConnected(false);
      setConnectionMeta(null);
      setSchema(null);
      setIsChecking(false);
      return;
    }
    const cached = readCachedState(userId);
    if (cached?.isConnected) {
      setIsConnected(true);
      setConnectionMeta(cached.connectionMeta);
      setIsChecking(false);
    } else {
      setIsConnected(false);
      setConnectionMeta(null);
      setSchema(null);
      setIsChecking(true);
    }
  }, [userId]);

  useEffect(() => {
    if (userId !== null) {
      void refreshStatus();
    }
  }, [userId, refreshStatus]);

  const value = useMemo<DatabaseContextValue>(
    () => ({
      isConnected,
      isChecking,
      connectionMeta,
      schema,
      schemaLoading,
      refreshStatus,
      refreshSchema,
      connect,
      disconnect,
    }),
    [
      isConnected,
      isChecking,
      connectionMeta,
      schema,
      schemaLoading,
      refreshStatus,
      refreshSchema,
      connect,
      disconnect,
    ],
  );

  return <DatabaseContext.Provider value={value}>{children}</DatabaseContext.Provider>;
}

export function useDatabase(): DatabaseContextValue {
  const ctx = useContext(DatabaseContext);
  if (!ctx) {
    throw new Error("useDatabase must be used inside a DatabaseProvider");
  }
  return ctx;
}
