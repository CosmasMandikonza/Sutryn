import { Link, useLocation } from "react-router-dom";
import { clsx } from "clsx";

export function AppShell({ children }: { children: React.ReactNode }) {
  return (
    <div
      className="min-h-screen flex flex-col"
      style={{ background: "var(--rad-canvas)", color: "var(--rad-ink)", fontFamily: "var(--font-ui)" }}
    >
      <TopNav />
      <main className="flex-1 min-w-0">{children}</main>
    </div>
  );
}

function TopNav() {
  const location = useLocation();
  const isCases = location.pathname === "/cases";
  const isNew = location.pathname === "/cases/new";

  return (
    <nav
      className="flex items-center justify-between h-13 border-b w-full px-4 sm:px-6 gap-4 shrink-0"
      style={{
        borderColor: "var(--rad-border)",
        background: "var(--rad-header)",
      }}
      aria-label="Primary navigation"
    >
      <div className="flex items-center gap-6 min-w-0">
        <Link
          to="/"
          className="text-sm font-semibold tracking-[0.2em] shrink-0 no-underline outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1] rounded px-1 py-0.5"
          style={{ color: "var(--rad-ink)", fontFamily: "var(--font-mono)" }}
        >
          SUTRYN
        </Link>

        <div className="flex items-center gap-1 sm:gap-2">
          <Link
            to="/cases"
            className={clsx(
              "text-[13px] px-2.5 py-1 rounded-md no-underline transition-colors outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]",
              isCases ? "font-medium" : "hover:text-[#EDF5F8]",
            )}
            style={{
              color: isCases ? "var(--rad-ink)" : "var(--rad-ink-muted)",
              background: isCases ? "var(--rad-surface)" : "transparent",
            }}
          >
            Cases
          </Link>
          <Link
            to="/cases/new"
            className={clsx(
              "text-[13px] px-2.5 py-1 rounded-md no-underline transition-colors outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]",
              isNew ? "font-medium" : "hover:text-[#EDF5F8]",
            )}
            style={{
              color: isNew ? "var(--rad-ink)" : "var(--rad-ink-muted)",
              background: isNew ? "var(--rad-surface)" : "transparent",
            }}
          >
            Upload
          </Link>
        </div>
      </div>

      <span
        className="text-[11px] font-medium tracking-wider px-2 py-0.5 rounded shrink-0"
        style={{
          background: "rgba(127, 161, 176, 0.14)",
          color: "var(--rad-ink-secondary)",
          fontFamily: "var(--font-mono)",
        }}
        title="Simulation-only local workspace — never upload real patient data"
      >
        SIM
      </span>
    </nav>
  );
}
