import { Link, useLocation } from "react-router-dom";
import { clsx } from "clsx";

export function AppShell({ children }: { children: React.ReactNode }) {
  return (
    <div
      className="min-h-screen flex flex-col"
      style={{ background: "var(--color-canvas)", overflowX: "hidden", maxWidth: "100vw" }}
    >
      <TopNav />
      <main className="flex-1 overflow-x-hidden">{children}</main>
    </div>
  );
}

function TopNav() {
  const location = useLocation();

  return (
    <nav
      className="flex items-center h-12 border-b"
      style={{
        borderColor: "var(--color-divider)",
        background: "var(--color-surface)",
        padding: "0 1.25rem",
        gap: "1rem",
        overflow: "hidden",
      }}
    >
      <Link
        to="/"
        className="text-sm font-semibold tracking-widest shrink-0"
        style={{ color: "var(--color-ink)", textDecoration: "none", fontFamily: "var(--font-mono)" }}
      >
        SUTRYN
      </Link>

      {/* Centre nav — grows to fill available space */}
      <div className="flex items-center gap-4 flex-1 justify-center">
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
        className="text-xs px-2 py-0.5 rounded shrink-0"
        style={{
          background: "var(--color-divider)",
          color: "var(--color-ink-secondary)",
          fontFamily: "var(--font-mono)",
        }}
      >
        SIM
      </div>
    </nav>
  );
}
