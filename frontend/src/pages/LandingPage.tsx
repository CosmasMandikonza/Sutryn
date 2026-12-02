import { Link } from "react-router-dom";

export function LandingPage() {
  return (
    <div
      className="flex flex-col justify-center min-h-[calc(100vh-3rem)] text-center"
      style={{ background: "var(--color-canvas)" }}
    >
      {/* Inner container: bounded, centered, padding prevents edge-to-edge text */}
      <div className="w-full max-w-[640px] mx-auto px-5 sm:px-6 py-8">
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
            fontSize: "clamp(1.75rem, 6vw, 4.5rem)",
            color: "var(--color-ink)",
            letterSpacing: "-0.02em",
            overflowWrap: "break-word",
          }}
        >
          The operating room&apos;s<br />second sight.
        </h1>

        <p
          className="leading-relaxed mb-10"
          style={{
            color: "var(--color-ink-secondary)",
            fontSize: "clamp(0.875rem, 2.5vw, 1rem)",
          }}
        >
          An intelligence layer that understands procedural context, connects
          critical moments to their evidence, and puts relevant reference anatomy
          within reach.
        </p>

        {/* CTA */}
        <div className="flex flex-wrap gap-3 justify-center">
          <Link
            to="/cases"
            className="px-5 py-2.5 rounded-lg text-sm font-medium"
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
            className="px-5 py-2.5 rounded-lg text-sm font-medium"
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
        <div className="flex flex-wrap gap-x-6 gap-y-2 sm:gap-8 justify-center mt-14 sm:mt-16 opacity-40">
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

        {/* Simulation + security boundary notice */}
        <p
          className="mt-8 text-xs opacity-40"
          style={{ fontFamily: "var(--font-mono)", color: "var(--color-ink)" }}
        >
          SIMULATION — development prototype — not for clinical use
        </p>
        <p
          className="mt-2 text-xs opacity-30"
          style={{ fontFamily: "var(--font-mono)", color: "var(--color-ink)" }}
        >
          No authentication. Local development only. Do not upload real patient data.
        </p>
      </div>
    </div>
  );
}
