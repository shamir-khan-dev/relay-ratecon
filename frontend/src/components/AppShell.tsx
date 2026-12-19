"use client";

import {
  createContext,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Activity, FlaskConical, Inbox, LogOut } from "lucide-react";
import {
  ApiError,
  getHealth,
  getMe,
  logout,
  type Health,
  type Session,
} from "@/lib/api";
import { BrandCore } from "./Brand";

type ActiveNav = "inbox" | "evals" | "operations";

interface AppContextValue {
  session: Session;
  health: Health | null;
}

const AppContext = createContext<AppContextValue | null>(null);

export function useApp(): AppContextValue {
  const value = useContext(AppContext);
  if (!value) throw new Error("useApp must be used inside AppShell");
  return value;
}

const NAV_ITEMS: {
  key: ActiveNav;
  href: string;
  label: string;
  icon: typeof Inbox;
}[] = [
  { key: "inbox", href: "/", label: "Intake desk", icon: Inbox },
  { key: "evals", href: "/evals", label: "Eval lab", icon: FlaskConical },
  { key: "operations", href: "/operations", label: "Operations", icon: Activity },
];

export function AppShell({
  active,
  children,
}: {
  active: ActiveNav;
  children: ReactNode;
}) {
  const router = useRouter();
  const [session, setSession] = useState<Session | null>(null);
  const [health, setHealth] = useState<Health | null>(null);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [loggingOut, setLoggingOut] = useState(false);

  useEffect(() => {
    let alive = true;
    setFailed(false);
    (async () => {
      try {
        const [me, h] = await Promise.all([
          getMe(),
          getHealth().catch(() => null),
        ]);
        if (!alive) return;
        setSession(me);
        setHealth(h);
      } catch (error) {
        if (!alive) return;
        if (error instanceof ApiError && error.status === 401) {
          router.replace("/login");
          return;
        }
        setFailed(true);
      }
    })();
    return () => {
      alive = false;
    };
  }, [router, attempt]);

  const handleLogout = async () => {
    if (loggingOut) return;
    setLoggingOut(true);
    try {
      await logout();
    } catch {
      // The local session is still cleared by navigating back to sign-in.
    }
    router.replace("/login");
  };

  const contextValue = useMemo<AppContextValue | null>(
    () => (session ? { session, health } : null),
    [session, health],
  );

  if (failed) {
    return (
      <div className="shell-loader">
        <div className="shell-loader-inner">
          <BrandCore />
          <p className="shell-loader-title">The desk could not open.</p>
          <p className="shell-loader-copy">
            The Relay API did not answer. Check that the backend is running on port
            8000, then try again.
          </p>
          <button className="btn btn-secondary" onClick={() => setAttempt((n) => n + 1)}>
            Try again
          </button>
        </div>
      </div>
    );
  }

  if (!contextValue) {
    return (
      <div className="shell-loader" role="status" aria-live="polite">
        <div className="shell-loader-inner">
          <BrandCore />
          <div className="loader-track" aria-hidden="true">
            <span />
          </div>
          <p className="shell-loader-copy">Opening the intake desk…</p>
        </div>
      </div>
    );
  }

  const { user, workspace } = contextValue.session;
  const isOffline = health?.extractor === "offline-parser" || health?.extractor === "heuristic";
  const engineLabel =
    health?.extractor === "anthropic"
      ? "Claude Messages API"
      : health?.extractor === "freellmapi"
        ? "Free model pool"
        : isOffline
          ? "Offline parser"
          : "Extraction engine";
  const engineNote = isOffline
    ? "Offline parser · human approval gate"
    : health?.extractor === "anthropic"
      ? "Claude API · human approval gate"
      : "Free pool · human approval gate";
  const engineModel = health?.model ?? "connecting…";

  return (
    <AppContext.Provider value={contextValue}>
      <div className="app-shell">
        <aside className="sidebar">
          <Link href="/" className="brand brand-side" aria-label="Relay — intake desk">
            <BrandCore />
          </Link>

          <div className="side-workspace">
            <span className="side-workspace-mark" aria-hidden="true">
              {workspace.name
                .split(/\s+/)
                .slice(0, 2)
                .map((word) => word[0])
                .join("")}
            </span>
            <span className="side-workspace-copy">
              <span className="side-label">Workspace</span>
              <span className="side-workspace-name">{workspace.name}</span>
              <span className="side-workspace-tag">Demo desk · sandbox data</span>
            </span>
          </div>

          <nav className="side-nav" aria-label="Workspace">
            <span className="side-label side-nav-label">Desk</span>
            {NAV_ITEMS.map((item) => {
              const Icon = item.icon;
              const isActive = item.key === active;
              return (
                <Link
                  key={item.key}
                  href={item.href}
                  className={`nav-link${isActive ? " is-active" : ""}`}
                  aria-current={isActive ? "page" : undefined}
                  aria-label={item.label}
                  title={item.label}
                >
                  <Icon size={17} strokeWidth={1.8} aria-hidden="true" />
                  <span className="nav-label">{item.label}</span>
                </Link>
              );
            })}
          </nav>

          <div className="side-spacer" />

          <div className="side-engine">
            <span className="side-label">Extraction engine</span>
            <div className="engine-row">
              <span className="pulse-dot" aria-hidden="true" />
              <span className="engine-name">{engineLabel}</span>
            </div>
            <span className="engine-model" title={engineModel}>
              {engineModel}
            </span>
            <span className="engine-note">{engineNote}</span>
          </div>

          <div className="side-user">
            <span className="avatar" aria-hidden="true">
              {user.initials}
            </span>
            <span className="side-user-copy">
              <strong>{user.name}</strong>
              <span>{user.role}</span>
            </span>
            <button
              type="button"
              className="side-logout"
              onClick={handleLogout}
              disabled={loggingOut}
              aria-label="Log out"
              title="Log out"
            >
              <LogOut size={16} strokeWidth={1.8} aria-hidden="true" />
            </button>
          </div>
        </aside>

        <main className="app-main">{children}</main>
      </div>
    </AppContext.Provider>
  );
}
