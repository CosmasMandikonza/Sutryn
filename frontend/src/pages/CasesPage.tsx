import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import type { Case } from "../lib/types";
import { casesApi } from "../lib/api";

type LoadState = "loading" | "error" | "ready";

function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
  });
}

function CaseRow({ c }: { c: Case }) {
  return (
    <Link
      to={`/cases/${c.id}`}
      className="flex items-start justify-between gap-4 px-5 py-4 rounded-lg transition-colors hover:opacity-80"
      style={{
        background: "var(--color-surface)",
        border: "1px solid var(--color-divider)",
        textDecoration: "none",
        color: "inherit",
      }}
    >
      <div className="flex-1 min-w-0">
        <p className="font-medium text-sm truncate" style={{ color: "var(--color-ink)" }}>
          {c.title}
        </p>
        {c.procedure_type && (
          <p className="text-xs mt-0.5 truncate" style={{ color: "var(--color-ink-muted)", fontFamily: "var(--font-mono)" }}>
            {c.procedure_type.toUpperCase()}
          </p>
        )}
      </div>

      <div className="shrink-0 text-right">
        <p
          className="text-xs tabular-nums"
          style={{ color: "var(--color-ink-muted)", fontFamily: "var(--font-mono)" }}
        >
          {formatDate(c.created_at)}
        </p>
      </div>
    </Link>
  );
}

export function CasesPage() {
  const [cases, setCases] = useState<Case[]>([]);
  const [loadState, setLoadState] = useState<LoadState>("loading");
  const [errorMsg, setErrorMsg] = useState("");

  useEffect(() => {
    casesApi
      .list()
      .then((data) => {
        setCases(data);
        setLoadState("ready");
      })
      .catch((err: Error) => {
        setErrorMsg(err.message);
        setLoadState("error");
      });
  }, []);

  return (
    <div className="max-w-3xl mx-auto px-4 sm:px-6 py-8 sm:py-10">
      {/* Header */}
      <div className="flex flex-wrap items-start justify-between mb-8 gap-3">
        <div className="min-w-0">
          <h1
            className="text-2xl font-semibold leading-tight"
            style={{ color: "var(--color-ink)", fontFamily: "var(--font-display)" }}
          >
            Cases
          </h1>
          <p className="text-sm mt-1" style={{ color: "var(--color-ink-muted)" }}>
            Surgical recordings and their intelligence sessions.
          </p>
        </div>
        <Link
          to="/cases/new"
          className="shrink-0 inline-block px-4 py-2 rounded-lg text-sm font-medium"
          style={{
            background: "var(--color-ink)",
            color: "var(--color-canvas)",
            textDecoration: "none",
          }}
        >
          + New Case
        </Link>
      </div>

      {/* Loading */}
      {loadState === "loading" && (
        <div
          className="flex items-center justify-center py-16"
          aria-live="polite"
          aria-busy="true"
        >
          <span className="text-sm" style={{ color: "var(--color-ink-muted)", fontFamily: "var(--font-mono)" }}>
            Loading cases…
          </span>
        </div>
      )}

      {/* Error */}
      {loadState === "error" && (
        <div
          className="rounded-lg px-5 py-4 text-sm"
          style={{ background: "rgba(239,68,68,0.06)", border: "1px solid rgba(239,68,68,0.2)", color: "var(--color-error)" }}
          role="alert"
        >
          <p className="font-medium">Failed to load cases</p>
          <p className="mt-0.5 text-xs" style={{ color: "var(--color-ink-secondary)" }}>{errorMsg}</p>
        </div>
      )}

      {/* Empty */}
      {loadState === "ready" && cases.length === 0 && (
        <div className="flex flex-col items-center py-20 gap-4 text-center">
          <div
            className="text-5xl opacity-20"
            aria-hidden="true"
            style={{ fontFamily: "var(--font-display)", fontStyle: "italic" }}
          >
            ○
          </div>
          <p className="text-sm font-medium" style={{ color: "var(--color-ink)" }}>
            No cases yet
          </p>
          <p className="text-xs" style={{ color: "var(--color-ink-muted)", maxWidth: "280px" }}>
            Upload a surgical simulation recording to create your first case.
          </p>
          <Link
            to="/cases/new"
            className="mt-2 inline-block px-5 py-2.5 rounded-lg text-sm font-medium"
            style={{
              background: "var(--color-ink)",
              color: "var(--color-canvas)",
              textDecoration: "none",
            }}
          >
            Create first case
          </Link>
        </div>
      )}

      {/* Case list */}
      {loadState === "ready" && cases.length > 0 && (
        <div className="flex flex-col gap-2">
          {cases.map((c) => (
            <CaseRow key={c.id} c={c} />
          ))}
        </div>
      )}
    </div>
  );
}
