import { useEffect } from "react";
import { AnimatePresence, MotionConfig } from "motion/react";

import { CookieConsent } from "./components/CookieConsent";
import { PublicLayout, RequireAuth } from "./components/layout";
import { PageTransition } from "./components/motion";
import { LinkButton } from "./components/ui";
import { AuthProvider } from "./lib/auth";
import { RouterProvider, useRouter } from "./lib/router";
import Landing from "./pages/Landing";
import AuthPage from "./pages/Auth";
import Dashboard from "./pages/Dashboard";
import Schemes from "./pages/Schemes";
import SchemeDetail from "./pages/SchemeDetail";
import Saved from "./pages/Saved";
import Timeline from "./pages/Timeline";
import ChangeDetail from "./pages/ChangeDetail";
import EvidenceViewer from "./pages/Evidence";
import Impact from "./pages/Impact";
import Notifications from "./pages/Notifications";
import Admin from "./pages/Admin";
import CookieSettings from "./pages/CookieSettings";
import Legal from "./pages/Legal";
import Privacy from "./pages/Privacy";
import { COOKIE_POLICY, PRIVACY_POLICY, TERMS_OF_SERVICE } from "./legal/documents";

const TITLES: Record<string, string> = {
  "/": "RuleTrace — evidence-first rule intelligence",
  "/login": "Sign in — RuleTrace",
  "/register": "Create an account — RuleTrace",
  "/app": "Overview — RuleTrace",
  "/schemes": "Discover schemes — RuleTrace",
  "/saved": "Saved schemes — RuleTrace",
  "/timeline": "Rule-change timeline — RuleTrace",
  "/changes": "Change comparison — RuleTrace",
  "/evidence": "Evidence viewer — RuleTrace",
  "/impact": "Impact report — RuleTrace",
  "/notifications": "Notifications — RuleTrace",
  "/admin": "Review desk — RuleTrace",
  "/privacy-policy": "Privacy Policy — RuleTrace",
  "/terms-of-service": "Terms of Service — RuleTrace",
  "/cookie-policy": "Cookie Policy — RuleTrace",
  "/cookie-settings": "Cookie settings — RuleTrace",
  "/privacy": "Privacy and data — RuleTrace",
};

function NotFound() {
  return (
    <div className="not-found">
      <p className="eyebrow">404</p>
      <h1>That page is not in the register.</h1>
      <p>The address may have changed, or the record may no longer be available.</p>
      <div className="not-found-actions">
        <LinkButton to="/" variant="primary">
          Return home
        </LinkButton>
        <LinkButton to="/app" variant="secondary">
          Open workspace
        </LinkButton>
      </div>
    </div>
  );
}

function Routes() {
  const { pathname, search } = useRouter();
  const segments = pathname.split("/").filter(Boolean);

  useEffect(() => {
    const root = pathname.split("/").filter(Boolean)[0] ?? "";
    document.title = TITLES[`/${root}`] ?? "RuleTrace";
  }, [pathname]);

  if (pathname === "/") {
    return (
      <PublicLayout>
        <AnimatePresence mode="wait" initial={false}>
          <PageTransition key={pathname}>
            <Landing />
          </PageTransition>
        </AnimatePresence>
      </PublicLayout>
    );
  }

  const legalDocument =
    pathname === "/privacy-policy"
      ? PRIVACY_POLICY
      : pathname === "/terms-of-service"
        ? TERMS_OF_SERVICE
        : pathname === "/cookie-policy"
          ? COOKIE_POLICY
          : null;

  if (pathname === "/cookie-settings") {
    return (
      <PublicLayout>
        <CookieSettings />
      </PublicLayout>
    );
  }

  if (legalDocument) {
    return (
      <PublicLayout>
        <AnimatePresence mode="wait" initial={false}>
          <PageTransition key={pathname}>
            <Legal document={legalDocument} />
          </PageTransition>
        </AnimatePresence>
      </PublicLayout>
    );
  }

  if (pathname === "/login" || pathname === "/register") {
    return (
      <PublicLayout>
        <AnimatePresence mode="wait" initial={false}>
          <PageTransition key={pathname}>
            <AuthPage mode={pathname === "/login" ? "login" : "register"} />
          </PageTransition>
        </AnimatePresence>
      </PublicLayout>
    );
  }

  let content: React.ReactNode;
  if (segments[0] === "app" && segments.length === 1) {
    content = <Dashboard />;
  } else if (segments[0] === "schemes" && segments.length === 1) {
    const params = new URLSearchParams(search);
    content = <Schemes initialQuery={params.get("q") ?? ""} />;
  } else if (segments[0] === "schemes" && segments[1]) {
    content = <SchemeDetail schemeId={decodeURIComponent(segments[1])} />;
  } else if (segments[0] === "saved" && segments.length === 1) {
    content = <Saved />;
  } else if (segments[0] === "timeline" && segments.length === 1) {
    content = <Timeline />;
  } else if (segments[0] === "changes" && segments[1]) {
    content = <ChangeDetail changeId={decodeURIComponent(segments[1])} />;
  } else if (segments[0] === "evidence" && segments.length === 1) {
    content = <EvidenceViewer />;
  } else if (segments[0] === "impact" && segments.length === 1) {
    content = <Impact />;
  } else if (segments[0] === "notifications" && segments.length === 1) {
    content = <Notifications />;
  } else if (segments[0] === "admin" && segments.length === 1) {
    content = <Admin />;
  } else if (segments[0] === "privacy" && segments.length === 1) {
    content = <Privacy />;
  } else {
    return (
      <PublicLayout>
        <AnimatePresence mode="wait" initial={false}>
          <PageTransition key={pathname}>
            <NotFound />
          </PageTransition>
        </AnimatePresence>
      </PublicLayout>
    );
  }

  return (
    <RequireAuth>
      <AnimatePresence mode="wait" initial={false}>
        <PageTransition key={pathname}>{content}</PageTransition>
      </AnimatePresence>
    </RequireAuth>
  );
}

export default function App() {
  return (
    <MotionConfig reducedMotion="user">
      <AuthProvider>
        <RouterProvider>
          <Routes />
          <CookieConsent />
        </RouterProvider>
      </AuthProvider>
    </MotionConfig>
  );
}
