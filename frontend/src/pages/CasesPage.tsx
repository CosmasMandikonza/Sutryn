import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowRight, Film, Plus, RefreshCw, Search, X } from "lucide-react";
import type { Case } from "../lib/types";
import { casesApi } from "../lib/api";
import { HaloSegmented } from "../components/ui/halo-segmented";

type LoadState = "loading" | "error" | "ready";
type FilterTab = "all" | "processed" | "unprocessed";

function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
  });
}

function formatDuration(seconds: number | null): string {
  if (seconds === null || !isFinite(seconds)) return "—";
  const m = Math.floor(seconds / 60);
  const s = Math.floor(seconds % 60);
  return `${m}:${String(s).padStart(2, "0")}`;
}

function caseStatusSummary(c: Case): { label: string; dotColor: string; textColor: string } {
  if (c.media_status === "empty") {
    return { label: "No recording", dotColor: "#64748B", textColor: "var(--rad-ink-muted)" };
  }
  if (c.media_status === "failed") {
    return { label: "Validation failed", dotColor: "#EF4444", textColor: "#FCA5A5" };
  }
  if (c.analysis_status === "indexed") {
    return { label: "AI indexed", dotColor: "#10B981", textColor: "#6EE7B7" };
  }
  if (c.analysis_status === "processing") {
    return { label: "Processing", dotColor: "#47AFC1", textColor: "var(--rad-accent-text)" };
  }
  if (c.analysis_status === "preprocessed_no_ai") {
    return { label: "Preprocessed · AI offline", dotColor: "#47AFC1", textColor: "var(--rad-ink-secondary)" };
  }
  return { label: "Media verified", dotColor: "#47AFC1", textColor: "var(--rad-ink-secondary)" };
}

function CaseThumbnail({ posterUrl, title, className }: { posterUrl: string | null; title: string; className?: string }) {
  if (posterUrl) {
    return (
      <div
        className={`relative overflow-hidden rounded-lg shrink-0 ${className ?? ""}`}
        style={{ background: "#04080C", border: "1px solid var(--rad-border)" }}
      >
        <img
          src={posterUrl}
          alt={`Preview frame for ${title}`}
          className="w-full h-full object-cover block"
          loading="lazy"
        />
      </div>
    );
  }
  return (
    <div
      className={`relative overflow-hidden rounded-lg shrink-0 flex items-center justify-center ${className ?? ""}`}
      style={{ background: "#050B0F", border: "1px solid var(--rad-border)", color: "var(--rad-ink-muted)" }}
      aria-hidden="true"
    >
      <Film size={16} className="opacity-55" />
    </div>
  );
}

function FeaturedCaseCard({ c }: { c: Case }) {
  const status = caseStatusSummary(c);
  return (
    <Link
      to={`/cases/${c.id}`}
      className="group grid grid-cols-1 md:grid-cols-[320px_1fr] gap-5 rounded-2xl p-4 sm:p-5 no-underline transition-colors duration-150 hover:border-[#47AFC1]/60 outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
      style={{
        background: "var(--rad-inspector)",
        border: "1px solid var(--rad-border-strong)",
      }}
    >
      <CaseThumbnail posterUrl={c.poster_url} title={c.title} className="w-full aspect-video" />

      <div className="flex flex-col justify-between gap-4 min-w-0 py-0.5">
        <div className="flex flex-col gap-2 min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <span
              className="text-[11px] font-medium tracking-wider uppercase"
              style={{ color: "var(--rad-accent-text)", fontFamily: "var(--font-mono)" }}
            >
              Latest Processed Case
            </span>
            {c.procedure_type && (
              <span
                className="text-xs font-medium px-2.5 py-0.5 rounded-full"
                style={{ background: "var(--rad-accent-soft)", color: "var(--rad-accent-text)" }}
              >
                {c.procedure_type}
              </span>
            )}
          </div>

          <h2
            className="text-xl sm:text-2xl font-semibold m-0 leading-snug tracking-tight"
            style={{ color: "var(--rad-ink)" }}
          >
            {c.title}
          </h2>

          {c.description && (
            <p className="text-sm m-0 line-clamp-2 leading-relaxed" style={{ color: "var(--rad-ink-secondary)" }}>
              {c.description}
            </p>
          )}
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 pt-3 border-t" style={{ borderColor: "var(--rad-border)" }}>
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs">
            <span className="inline-flex items-center gap-1.5 font-medium" style={{ color: status.textColor }}>
              <span className="w-1.5 h-1.5 rounded-full" style={{ background: status.dotColor }} />
              {status.label}
            </span>
            <span className="tabular-nums" style={{ color: "var(--rad-ink-muted)", fontFamily: "var(--font-mono)" }}>
              {c.asset_count} {c.asset_count === 1 ? "recording" : "recordings"} · {formatDuration(c.total_duration_seconds)}
            </span>
            {c.indexed_event_count > 0 && (
              <span className="tabular-nums" style={{ color: "var(--rad-ink-muted)", fontFamily: "var(--font-mono)" }}>
                {c.indexed_event_count} indexed events
              </span>
            )}
          </div>

          <span
            className="inline-flex items-center gap-1.5 text-[13px] font-medium transition-transform duration-150 group-hover:translate-x-0.5"
            style={{ color: "var(--rad-accent-text)" }}
          >
            <span>Open workspace</span>
            <ArrowRight size={14} />
          </span>
        </div>
      </div>
    </Link>
  );
}

function CaseRow({ c }: { c: Case }) {
  const status = caseStatusSummary(c);
  return (
    <Link
      to={`/cases/${c.id}`}
      className="group flex items-center gap-3.5 sm:gap-4 px-3.5 sm:px-4 py-3 rounded-xl no-underline transition-colors duration-150 hover:bg-[#10212B] outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
      style={{
        background: "var(--rad-inspector)",
        border: "1px solid var(--rad-border)",
      }}
    >
      <CaseThumbnail
        posterUrl={c.poster_url}
        title={c.title}
        className="w-20 sm:w-28 aspect-video"
      />

      <div className="flex-1 min-w-0 flex flex-col gap-1">
        <div className="flex flex-wrap items-center gap-2 min-w-0">
          <p className="font-medium text-sm sm:text-[15px] truncate m-0" style={{ color: "var(--rad-ink)" }}>
            {c.title}
          </p>
          {c.procedure_type && (
            <span
              className="text-[11px] font-medium px-2 py-0.5 rounded-full shrink-0"
              style={{ background: "rgba(127, 161, 176, 0.14)", color: "var(--rad-ink-secondary)" }}
            >
              {c.procedure_type}
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
          <span className="inline-flex items-center gap-1.5" style={{ color: status.textColor }}>
            <span className="w-1.5 h-1.5 rounded-full shrink-0" style={{ background: status.dotColor }} />
            {status.label}
          </span>
          <span className="tabular-nums" style={{ color: "var(--rad-ink-muted)", fontFamily: "var(--font-mono)" }}>
            {c.asset_count} {c.asset_count === 1 ? "rec" : "recs"} · {formatDuration(c.total_duration_seconds)}
          </span>
          {c.indexed_event_count > 0 && (
            <span className="hidden sm:inline tabular-nums" style={{ color: "var(--rad-ink-muted)", fontFamily: "var(--font-mono)" }}>
              {c.indexed_event_count} events
            </span>
          )}
        </div>
      </div>

      <div className="hidden sm:flex flex-col items-end gap-1 shrink-0">
        <span
          className="text-xs tabular-nums"
          style={{ color: "var(--rad-ink-muted)", fontFamily: "var(--font-mono)" }}
        >
          {formatDate(c.created_at)}
        </span>
        <span
          className="text-xs opacity-60 group-hover:opacity-100 transition-opacity"
          style={{ color: "var(--rad-accent-text)" }}
        >
          Open →
        </span>
      </div>
    </Link>
  );
}

export function CasesPage() {
  const [cases, setCases] = useState<Case[]>([]);
  const [loadState, setLoadState] = useState<LoadState>("loading");
  const [errorMsg, setErrorMsg] = useState("");
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState<FilterTab>("all");

  function fetchCases() {
    setLoadState("loading");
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
  }

  useEffect(() => {
    fetchCases();
  }, []);

  const filteredCases = useMemo(() => {
    const q = search.trim().toLowerCase();
    return cases.filter((c) => {
      if (filter === "processed" && c.analysis_status !== "preprocessed_no_ai" && c.analysis_status !== "indexed") {
        return false;
      }
      if (filter === "unprocessed" && (c.analysis_status === "preprocessed_no_ai" || c.analysis_status === "indexed")) {
        return false;
      }
      if (!q) return true;
      return (
        c.title.toLowerCase().includes(q) ||
        (c.procedure_type ?? "").toLowerCase().includes(q) ||
        (c.description ?? "").toLowerCase().includes(q)
      );
    });
  }, [cases, search, filter]);

  const showFeatured = !search.trim() && filter === "all";
  const featuredCase = showFeatured ? filteredCases.find((c) => c.poster_url !== null) ?? null : null;
  const remainingCases = featuredCase
    ? filteredCases.filter((c) => c.id !== featuredCase.id)
    : filteredCases;

  return (
    <div className="max-w-5xl mx-auto px-4 sm:px-6 py-8 sm:py-10 flex flex-col gap-6">
      {/* Header */}
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="min-w-0">
          <h1
            className="m-0 leading-tight"
            style={{
              color: "var(--rad-ink)",
              fontFamily: "var(--font-display)",
              fontSize: "clamp(2rem, 4vw, 2.75rem)",
              fontWeight: 400,
              letterSpacing: "-0.015em",
            }}
          >
            Cases
          </h1>
          <p className="text-sm mt-1 m-0" style={{ color: "var(--rad-ink-secondary)" }}>
            Simulation recordings, extracted source frames, and case-isolated evidence sessions.
          </p>
        </div>

        <Link
          to="/cases/new"
          className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl text-[13px] font-medium no-underline shrink-0 transition-colors hover:bg-[#3A99AA] outline-none focus-visible:ring-2 focus-visible:ring-[#88D9E6]"
          style={{
            background: "var(--rad-accent)",
            color: "#041015",
          }}
        >
          <Plus size={15} />
          <span>New Case</span>
        </Link>
      </div>

      {/* Real Search & Filter Controls (shown only when real cases exist) */}
      {loadState === "ready" && cases.length > 0 && (
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div
            className="flex items-center gap-2 rounded-xl px-3 py-2 flex-1 max-w-md transition-colors focus-within:border-[#47AFC1]"
            style={{ background: "var(--rad-inspector)", border: "1px solid var(--rad-border)" }}
          >
            <Search size={15} style={{ color: "var(--rad-ink-muted)" }} className="shrink-0" />
            <input
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Filter by case title or procedure…"
              aria-label="Filter cases"
              className="flex-1 min-w-0 bg-transparent border-0 outline-none text-sm"
              style={{ color: "var(--rad-ink)" }}
            />
            {search && (
              <button
                type="button"
                onClick={() => setSearch("")}
                aria-label="Clear filter"
                className="p-0.5 rounded bg-transparent border-0 cursor-pointer hover:text-[#EDF5F8]"
                style={{ color: "var(--rad-ink-muted)" }}
              >
                <X size={14} />
              </button>
            )}
          </div>

          <div className="w-full sm:w-auto sm:min-w-[290px]">
            <HaloSegmented
              value={filter}
              onValueChange={(v) => setFilter(v as FilterTab)}
              ariaLabel="Filter cases by processing status"
              items={[
                { value: "all", label: `All (${cases.length})` },
                { value: "processed", label: "Processed" },
                { value: "unprocessed", label: "Unprocessed" },
              ]}
            />
          </div>
        </div>
      )}

      {/* Loading */}
      {loadState === "loading" && (
        <div
          className="flex items-center justify-center py-20"
          aria-live="polite"
          aria-busy="true"
        >
          <span className="text-sm" style={{ color: "var(--rad-ink-muted)" }}>
            Loading case library…
          </span>
        </div>
      )}

      {/* Error */}
      {loadState === "error" && (
        <div
          className="rounded-xl px-5 py-4 text-sm flex flex-wrap items-center justify-between gap-3"
          style={{
            background: "rgba(239, 68, 68, 0.10)",
            border: "1px solid rgba(239, 68, 68, 0.28)",
            color: "#FCA5A5",
          }}
          role="alert"
        >
          <div>
            <p className="font-medium m-0">Failed to load cases</p>
            <p className="mt-1 text-xs m-0" style={{ color: "var(--rad-ink-secondary)" }}>
              {errorMsg}
            </p>
          </div>
          <button
            type="button"
            onClick={fetchCases}
            className="inline-flex items-center gap-1.5 text-xs font-medium px-3 py-1.5 rounded-lg cursor-pointer"
            style={{
              background: "var(--rad-surface-elevated)",
              color: "var(--rad-ink)",
              border: "1px solid var(--rad-border)",
            }}
          >
            <RefreshCw size={12} />
            <span>Retry</span>
          </button>
        </div>
      )}

      {/* Empty */}
      {loadState === "ready" && cases.length === 0 && (
        <div
          className="rounded-2xl px-6 py-16 flex flex-col items-center text-center gap-3"
          style={{ background: "var(--rad-inspector)", border: "1px solid var(--rad-border)" }}
        >
          <div
            className="w-12 h-12 rounded-xl flex items-center justify-center"
            style={{ background: "var(--rad-surface)", border: "1px solid var(--rad-border)", color: "var(--rad-accent-text)" }}
          >
            <Film size={22} />
          </div>
          <p className="text-base font-medium m-0" style={{ color: "var(--rad-ink)" }}>
            No cases yet
          </p>
          <p className="text-sm m-0 max-w-sm leading-relaxed" style={{ color: "var(--rad-ink-secondary)" }}>
            Upload a browser-verified MP4 (H.264) or WebM (VP8/VP9) simulation recording to create your first case.
          </p>
          <Link
            to="/cases/new"
            className="mt-2 inline-flex items-center gap-1.5 px-5 py-2.5 rounded-xl text-sm font-medium no-underline"
            style={{ background: "var(--rad-accent)", color: "#041015" }}
          >
            <Plus size={15} />
            <span>Create first case</span>
          </Link>
        </div>
      )}

      {/* Populated Case Library */}
      {loadState === "ready" && cases.length > 0 && (
        filteredCases.length === 0 ? (
          <div
            className="rounded-xl px-5 py-10 text-center"
            style={{ background: "var(--rad-inspector)", border: "1px solid var(--rad-border)" }}
          >
            <p className="text-sm font-medium m-0" style={{ color: "var(--rad-ink)" }}>
              No cases match your filter
            </p>
            <button
              type="button"
              onClick={() => {
                setSearch("");
                setFilter("all");
              }}
              className="mt-2 text-xs underline bg-transparent border-0 cursor-pointer"
              style={{ color: "var(--rad-accent-text)" }}
            >
              Reset filters
            </button>
          </div>
        ) : (
          <div className="flex flex-col gap-5">
            {featuredCase && <FeaturedCaseCard c={featuredCase} />}

            {remainingCases.length > 0 && (
              <div className="flex flex-col gap-2.5">
                <div className="flex items-center justify-between px-1">
                  <span className="text-xs font-medium" style={{ color: "var(--rad-ink-muted)" }}>
                    {featuredCase ? "All other cases" : `Matching cases (${remainingCases.length})`}
                  </span>
                  <span className="text-xs" style={{ color: "var(--rad-ink-muted)" }}>
                    Simulation media only
                  </span>
                </div>
                {remainingCases.map((c) => (
                  <CaseRow key={c.id} c={c} />
                ))}
              </div>
            )}
          </div>
        )
      )}
    </div>
  );
}
