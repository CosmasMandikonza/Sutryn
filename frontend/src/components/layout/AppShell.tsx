import { Link, useLocation } from "react-router-dom";
import { clsx } from "clsx";

export function AppShell({ children }: { children: React.ReactNode }) {
  return (
    <div className="min-h-screen flex flex-col" style={{ background: "var(--color-canvas)" }}>
      <TopNav />
      <main className="flex-1">{children}</main>
    </div>
  );
}

function TopNav() {
  const location = useLocation();

  return (
    <nav
      className="flex items-center justify-between px-6 h-12 border-b"
      style={{
        borderColor: "var(--color-divider)",
        background: "var(--color-surface)",
      }}
    >
      <Link
        to="/"
        className="text-sm font-semibold tracking-widest"
        style={{ color: "var(--color-ink)", textDecoration: "none", fontFamily: "var(--font-mono)" }}
      >
        SUTRYN
      </Link>

      <div className="flex items-center gap-6">
        <Link
          to="/cases"
          className={clsx(
            "text-sm transition-colors",
            location.pathname.startsWith("/cases")
              ? "font-medium"
              : "opacity-60 hover:opacity-100",
          )}
          style={{ color: "var(--color-ink)", textDecoration: "none" }}
        >
          Cases
        </Link>
      </div>

      <div
        className="text-xs px-2 py-0.5 rounded"
        style={{
          background: "var(--color-divider)",
          color: "var(--color-ink-secondary)",
          fontFamily: "var(--font-mono)",
        }}
      >
        SIMULATION
      </div>
    </nav>
  );
}
