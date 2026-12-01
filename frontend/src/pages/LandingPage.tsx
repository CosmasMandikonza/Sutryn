import { Link } from "react-router-dom";

export function LandingPage() {
  return (
    <div
      className="flex flex-col justify-center min-h-[calc(100vh-3rem)] text-center"
      style={{ background: "var(--color-canvas)", overflowX: "hidden" }}
    >
      {/* Inner container: bounded, centered, padding prevents edge-to-edge text */}
      <div
        style={{
          width: "100%",
          maxWidth: "640px",
          margin: "0 auto",
          padding: "2rem 1.5rem",
          boxSizing: "border-box",
          overflow: "hidden",
        }}
      >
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
            fontSize: "clamp(1.5rem, 5vw, 4.5rem)",
            color: "var(--color-ink)",
            letterSpacing: "-0.02em",
            overflowWrap: "break-word",
            wordBreak: "break-word",
          }}
        >
          The operating room's<br />second sight.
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
        <div
          className="flex gap-3 justify-center"
          style={{ flexWrap: "wrap" }}
        >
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

        {/* Simulation + security boundary notice */}
        <p
          className="mt-8 text-xs opacity-30"
          style={{ fontFamily: "var(--font-mono)", color: "var(--color-ink)" }}
        >
          SIMULATION — development prototype — not for clinical use
        </p>
        <p
          className="mt-2 text-xs opacity-20"
          style={{ fontFamily: "var(--font-mono)", color: "var(--color-ink)" }}
        >
          No authentication. Local development only. Do not upload real patient data.
        </p>
      </div>
    </div>
  );
}
