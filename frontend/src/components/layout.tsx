import { useEffect, useState, type ReactNode } from "react";
import { AnimatePresence, motion } from "motion/react";

import { legalApi, notificationsApi } from "../lib/api";
import { useAuth } from "../lib/auth";
import { Link, useRouter } from "../lib/router";
import {
  BellIcon,
  BookmarkIcon,
  ClockIcon,
  CompassIcon,
  FileSearchIcon,
  LayoutIcon,
  LogOutIcon,
  ScaleIcon,
  SearchIcon,
  ShieldCheckIcon,
} from "./icons";
import { openCookieSettings } from "../lib/consent";
import { AnimatedNumber } from "./motion";
import { Badge, Brand, Button, LinkButton } from "./ui";

const APPLICANT_NAV = [
  { to: "/app", label: "Overview", icon: LayoutIcon },
  { to: "/schemes", label: "Discover", icon: CompassIcon },
  { to: "/saved", label: "Saved", icon: BookmarkIcon },
  { to: "/timeline", label: "Rule changes", icon: ClockIcon },
  { to: "/evidence", label: "Evidence", icon: FileSearchIcon },
  { to: "/impact", label: "Impact report", icon: ScaleIcon },
];

function NavLink({
  to,
  label,
  icon: Icon,
  active,
  badge,
}: {
  to: string;
  label: string;
  icon: typeof CompassIcon;
  active: boolean;
  badge?: number;
}) {
  return (
    <Link to={to} className={`rail-link${active ? " rail-link-active" : ""}`} aria-current={active ? "page" : undefined}>
      <Icon size={18} />
      <span>{label}</span>
      {badge ? (
        <span className="rail-count" aria-live="polite">
          <AnimatedNumber value={badge} />
        </span>
      ) : null}
    </Link>
  );
}

function isActive(pathname: string, to: string): boolean {
  if (to === "/app") return pathname === "/app";
  return pathname === to || pathname.startsWith(`${to}/`);
}

export function AppShell({ children }: { children: ReactNode }) {
  const { user, token, adminToken, logout } = useAuth();
  const { pathname, navigate } = useRouter();
  const [search, setSearch] = useState("");
  const [unread, setUnread] = useState(0);
  const [needsAcceptance, setNeedsAcceptance] = useState(false);

  useEffect(() => {
    let active = true;
    const load = () => {
      const token = window.localStorage.getItem("ruletrace.session.v1");
      if (!token) return;
      try {
        const parsed = JSON.parse(token) as { token?: string };
        if (!parsed.token) return;
        notificationsApi
          .list(parsed.token, { limit: 1, unread_only: true })
          .then((data) => {
            if (active) setUnread(data.unread_count);
          })
          .catch(() => undefined);
      } catch {
        // The shell remains usable when notification counts fail.
      }
    };
    load();
    window.addEventListener("ruletrace:notifications-changed", load);
    window.addEventListener("ruletrace:session-changed", load);
    return () => {
      active = false;
      window.removeEventListener("ruletrace:notifications-changed", load);
      window.removeEventListener("ruletrace:session-changed", load);
    };
  }, [pathname]);

  useEffect(() => {
    if (!token) return;
    let active = true;
    legalApi
      .acceptance(token)
      .then((status) => {
        if (active) setNeedsAcceptance(!status.up_to_date);
      })
      .catch(() => undefined);
    const clear = () => setNeedsAcceptance(false);
    window.addEventListener("ruletrace:legal-acceptance-changed", clear);
    return () => {
      active = false;
      window.removeEventListener("ruletrace:legal-acceptance-changed", clear);
    };
  }, [token, pathname]);

  const showAdmin = user?.role === "admin" || Boolean(adminToken);

  return (
    <div className="app-frame">
      <a href="#main" className="skip-link">
        Skip to content
      </a>
      <aside className="rail">
        <Link to="/app" className="rail-brand" aria-label="RuleTrace overview">
          <Brand compact />
        </Link>
        <nav className="rail-nav" aria-label="Applicant navigation">
          <p className="rail-label">Workspace</p>
          {APPLICANT_NAV.map((item) => (
            <NavLink
              key={item.to}
              {...item}
              active={isActive(pathname, item.to)}
              badge={item.to === "/saved" ? undefined : item.to === "/app" ? unread : undefined}
            />
          ))}
        </nav>
        {showAdmin ? (
          <nav className="rail-admin" aria-label="Administrator navigation">
            <p className="rail-label">Administration</p>
            <NavLink
              to="/admin"
              label="Review desk"
              icon={ShieldCheckIcon}
              active={pathname.startsWith("/admin")}
            />
          </nav>
        ) : null}
        <div className="rail-footer">
          <p className="rail-disclaimer">
            Informational only. RuleTrace does not decide eligibility.
          </p>
          <Link to="/privacy" className="rail-legal-link">
            Privacy and data
          </Link>
          <div className="rail-user">
            <div>
              <p className="rail-user-name">{user?.display_name || user?.email}</p>
              <p className="rail-user-role">{user?.role}</p>
            </div>
            <button type="button" className="icon-button" aria-label="Sign out" onClick={() => void logout()}>
              <LogOutIcon size={17} />
            </button>
          </div>
        </div>
      </aside>

      <div className="app-column">
        <header className="topbar">
          <div className="topbar-mobile-brand">
            <Link to="/app" aria-label="RuleTrace overview">
              <Brand compact />
            </Link>
          </div>
          <form
            className="topbar-search"
            role="search"
            onSubmit={(event) => {
              event.preventDefault();
              const query = search.trim();
              navigate(query ? `/schemes?q=${encodeURIComponent(query)}` : "/schemes");
            }}
          >
            <SearchIcon size={16} />
            <input
              type="search"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Search schemes"
              aria-label="Search schemes"
            />
            <kbd>↵</kbd>
          </form>
          <div className="topbar-actions">
            <AnimatePresence initial={false}>
              {unread > 0 ? (
                <motion.span
                  key="unread-badge"
                  initial={{ opacity: 0, y: -4 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0, y: -4 }}
                  transition={{ duration: 0.2 }}
                >
                  <Badge tone="navy">{unread} unread</Badge>
                </motion.span>
              ) : null}
            </AnimatePresence>
            <Link
              to="/notifications"
              className="icon-button topbar-bell"
              aria-label={unread > 0 ? `Notifications, ${unread} unread` : "Notifications"}
            >
              <BellIcon size={19} />
              {unread > 0 ? (
                <motion.span
                  key={`bell-${unread}`}
                  className="bell-dot"
                  aria-hidden="true"
                  initial={{ scale: 0.5, opacity: 0 }}
                  animate={{ scale: 1, opacity: 1 }}
                  transition={{ duration: 0.24, ease: "easeOut" }}
                />
              ) : null}
            </Link>
            <Link to="/impact" className="topbar-identity" aria-label="Your impact profile">
              <span className="avatar" aria-hidden="true">
                {(user?.display_name || user?.email || "R").slice(0, 1).toUpperCase()}
              </span>
              <span className="topbar-identity-text">
                <span>{user?.display_name || "Applicant"}</span>
                <small>{user?.email}</small>
              </span>
            </Link>
          </div>
        </header>
        {needsAcceptance ? (
          <div className="legal-banner" role="status">
            <p>We updated our legal documents. Review and accept the current versions to continue.</p>
            <Link to="/privacy" className="text-link">
              Review
            </Link>
          </div>
        ) : null}
        <main className="app-content" id="main">
          {children}
        </main>
        <footer className="app-footer">
          <p>
            Informational tool, not a government service. Verify every claim against the official
            source.
          </p>
          <div className="app-footer-links">
            <Link to="/privacy">Privacy and data</Link>
            <Link to="/privacy-policy">Privacy Policy</Link>
            <Link to="/terms-of-service">Terms</Link>
            <Link to="/cookie-policy">Cookies</Link>
            <button type="button" className="text-link" onClick={openCookieSettings}>
              Cookie settings
            </button>
          </div>
        </footer>
      </div>
    </div>
  );
}

export function PublicLayout({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  return (
    <div className="public-frame">
      <header className="public-header">
        <div className="public-header-inner">
          <Link to="/" aria-label="RuleTrace home">
            <Brand />
          </Link>
          <nav className="public-nav" aria-label="Primary">
            <a href="/#product">Product</a>
            <a href="/#method">Method</a>
            <a href="/#principles">Principles</a>
          </nav>
          <div className="public-actions">
            {user ? (
              <LinkButton to="/app" variant="primary" size="sm">
                Open workspace
              </LinkButton>
            ) : (
              <>
                <Link to="/login" className="text-link">
                  Sign in
                </Link>
                <LinkButton to="/register" variant="primary" size="sm">
                  Create account
                </LinkButton>
              </>
            )}
          </div>
        </div>
      </header>
      <main id="main">{children}</main>
      <footer className="public-footer">
        <div className="public-footer-inner">
          <Brand compact />
          <p>
            Informational use only. Not a government service and not an eligibility decision.
          </p>
          <div className="public-footer-links">
            <a href="/docs">API documentation</a>
            <Link to="/privacy-policy">Privacy Policy</Link>
            <Link to="/terms-of-service">Terms of Service</Link>
            <Link to="/cookie-policy">Cookie Policy</Link>
            <button type="button" className="text-link" onClick={openCookieSettings}>
              Cookie settings
            </button>
          </div>
        </div>
      </footer>
    </div>
  );
}

export function RequireAuth({ children }: { children: ReactNode }) {
  const { session } = useAuth();
  const { pathname, search, navigate } = useRouter();

  useEffect(() => {
    if (!session) {
      const next = `${pathname}${search}`;
      navigate(`/login?next=${encodeURIComponent(next)}`, { replace: true });
    }
  }, [session, pathname, search, navigate]);

  if (!session) {
    return (
      <div className="auth-redirect">
        <p>Sign in to continue.</p>
      </div>
    );
  }
  return <AppShell>{children}</AppShell>;
}

export function SignOutEverywhere() {
  const { logout } = useAuth();
  return (
    <Button variant="ghost" size="sm" onClick={() => void logout()}>
      <LogOutIcon size={15} />
      Sign out
    </Button>
  );
}
