import { Link } from "react-router-dom";

export function LandingPage() {
  return (
    <div
      className="flex flex-col items-center justify-center min-h-[calc(100vh-3rem)] px-6 text-center"
      style={{ background: "var(--color-canvas)" }}
    >
      <div className="max-w-2xl mx-auto">
        {/* Wordmark */}
        <p
          className="text-xs tracking-widest mb-8 opacity-50"
          style={{ fontFamily: "var(--font-mono)", color: "var(--color-ink)" }}
        >
          SURGICAL INTELLIGENCE
        </p>

        {/* Hero headline */}
        <h1
          className="mb-6 leading-tight"
          style={{
            fontFamily: "var(--font-display)",
            fontStyle: "italic",
            fontSize: "clamp(2.5rem, 6vw, 5rem)",
            color: "var(--color-ink)",
            letterSpacing: "-0.02em",
          }}
        >
          The operating room's second sight.
        </h1>

        <p
          className="text-base leading-relaxed mb-10 mx-auto"
          style={{ color: "var(--color-ink-secondary)", maxWidth: "520px" }}
        >
          An intelligence layer that understands procedural context, connects
          critical moments to their evidence, and puts relevant reference anatomy
          within reach.
        </p>

        {/* CTA */}
        <div className="flex gap-3 justify-center flex-wrap">
          <Link
            to="/cases"
            className="inline-block px-6 py-3 rounded-lg text-sm font-medium transition-colors"
            style={{
              background: "var(--color-ink)",
              color: "var(--color-canvas)",
              textDecoration: "none",
            }}
          >
            Open Cases
          </Link>
          <Link
            to="/cases/new"
            className="inline-block px-6 py-3 rounded-lg text-sm font-medium transition-colors"
            style={{
              background: "var(--color-surface)",
              color: "var(--color-ink)",
              textDecoration: "none",
              border: "1px solid var(--color-divider)",
            }}
          >
            Upload Recording
          </Link>
        </div>

        {/* Capability labels */}
        <div className="flex gap-8 justify-center mt-16 opacity-40">
          {["SIGHT", "MEMORY", "SENTINEL"].map((cap) => (
            <span
              key={cap}
              className="text-xs tracking-widest"
              style={{ fontFamily: "var(--font-mono)", color: "var(--color-ink)" }}
            >
              {cap}
            </span>
          ))}
        </div>

        {/* Simulation notice */}
        <p
          className="mt-8 text-xs opacity-30"
          style={{ fontFamily: "var(--font-mono)", color: "var(--color-ink)" }}
        >
          SIMULATION — development prototype — not for clinical use
        </p>
      </div>
    </div>
  );
}
