import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import {
  Eye,
  Film,
  Grid3x3,
  List,
  MoreVertical,
  Pencil,
  Play,
  Plus,
  RefreshCw,
  Search,
  Trash2,
  X,
} from "lucide-react";
import { casesApi } from "../lib/api";
import type { Case } from "../lib/types";

type LoadState = "loading" | "error" | "ready";
type Classification = "standard" | "example" | "development_fixture";
type SortKey = "recent" | "newest" | "title" | "duration";
type ViewMode = "grid" | "list";

const RESUME_KEY = "sutryn.recentCaseId";
const POSITIONS_KEY = "sutryn.recentPositions";
const VIEW_KEY = "sutryn.libraryView";

const DISCLOSURE =
  "For research, education and evaluation. Not intended for clinical decision-making. Do not upload identifiable patient data.";

function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
}

function formatDuration(seconds: number | null): string {
  if (seconds === null || !isFinite(seconds)) return "—";
  const m = Math.floor(seconds / 60);
  const s = Math.floor(seconds % 60);
  return `${m}:${String(s).padStart(2, "0")}`;
}

/**
 * User-facing case status derived from REAL server state. Media validation
 * and AI analysis are deliberately separate: a validated recording is not
 * necessarily an analyzed case, and deterministic preprocessing is never
 * presented as successful AI analysis.
 */
function libraryStatus(c: Case): { label: string; fg: string; bg: string } {
  if (c.media_status === "empty") {
    return { label: "Awaiting recording", fg: "var(--rad-ink-secondary, #B9CDD6)", bg: "rgba(127,161,176,0.14)" };
  }
  if (c.media_status === "failed") {
    return { label: "Needs attention", fg: "#FCA5A5", bg: "rgba(239,68,68,0.14)" };
  }
  if (c.analysis_status === "processing") {
    return { label: "Processing", fg: "var(--rad-accent-text, #6FC3D4)", bg: "var(--rad-accent-soft, rgba(42,122,143,0.18))" };
  }
  if (c.analysis_status === "indexed") {
    return { label: "Ready for review", fg: "#6EE7B7", bg: "rgba(16,185,129,0.14)" };
  }
  if (c.analysis_status === "preprocessed_no_ai") {
    return { label: "Limited analysis", fg: "#FBD38D", bg: "rgba(239,169,68,0.14)" };
  }
  return { label: "Ready to analyze", fg: "var(--rad-ink-secondary, #B9CDD6)", bg: "rgba(127,161,176,0.14)" };
}

const STATUS_FILTERS = [
  { value: "all", label: "All statuses" },
  { value: "awaiting", label: "Awaiting recording" },
  { value: "ready", label: "Ready to analyze" },
  { value: "processing", label: "Processing" },
  { value: "review", label: "Ready for review" },
  { value: "limited", label: "Limited analysis" },
  { value: "attention", label: "Needs attention" },
] as const;

function statusFilterValue(c: Case): string {
  if (c.media_status === "empty") return "awaiting";
  if (c.media_status === "failed") return "attention";
  if (c.analysis_status === "processing") return "processing";
  if (c.analysis_status === "indexed") return "review";
  if (c.analysis_status === "preprocessed_no_ai") return "limited";
  return "ready";
}

/** 16:9 preview with graceful image-error fallback (never substitutes
 * unrelated imagery for missing footage). */
function CasePreview({ posterUrl, title }: { posterUrl: string | null; title: string }) {
  const [failed, setFailed] = useState(false);
  const showImage = posterUrl && !failed;
  return (
    <span
      className="relative block w-full overflow-hidden"
      style={{ aspectRatio: "16/9", background: "#04080C", border: "1px solid var(--rad-border, #1D3340)" }}
    >
      {showImage ? (
        <img
          src={posterUrl ?? undefined}
          alt={`Preview frame for ${title}`}
          loading="lazy"
          onError={() => setFailed(true)}
          className="w-full h-full object-cover block"
        />
      ) : (
        <span className="absolute inset-0 flex items-center justify-center">
          <Film size={18} style={{ color: "var(--rad-ink-muted, #7FA1B0)" }} aria-hidden="true" />
        </span>
      )}
    </span>
  );
}

function safeParse<T>(raw: string | null, fallback: T): T {
  try {
    return raw ? (JSON.parse(raw) as T) : fallback;
  } catch {
    return fallback;
  }
}

export function CasesPage() {
  const [state, setState] = useState<LoadState>("loading");
  const [allCases, setAllCases] = useState<Case[]>([]);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [procedureFilter, setProcedureFilter] = useState<string>("all");
  const [classification, setClassification] = useState<Classification>("standard");
  const [sort, setSort] = useState<SortKey>("recent");
  const [view, setView] = useState<ViewMode>(() => {
    const saved = window.localStorage.getItem(VIEW_KEY);
    return saved === "list" ? "list" : "grid";
  });

  const [menuFor, setMenuFor] = useState<string | null>(null);
  const [renaming, setRenaming] = useState<{ id: string; title: string } | null>(null);
  const [deleting, setDeleting] = useState<Case | null>(null);
  const [deleteBusy, setDeleteBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const menuRef = useRef<HTMLDivElement | null>(null);

  const load = useCallback(() => {
    setState("loading");
    setLoadError(null);
    casesApi
      .list(classification)
      .then((rows) => {
        setAllCases(rows);
        setState("ready");
      })
      .catch((e: Error) => {
        setLoadError(e.message || "The case service is unavailable right now.");
        setState("error");
      });
  }, [classification]);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    window.localStorage.setItem(VIEW_KEY, view);
  }, [view]);

  // Close the context menu on outside interaction
  useEffect(() => {
    if (menuFor === null) return;
    const close = (e: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) setMenuFor(null);
    };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [menuFor]);

  const procedures = useMemo(() => {
    const values = new Set<string>();
    for (const c of allCases) if (c.procedure_type) values.add(c.procedure_type);
    return ["all", ...Array.from(values).sort()];
  }, [allCases]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    let rows = allCases.filter((c) => {
      if (q) {
        const hay = `${c.title} ${c.procedure_type ?? ""} ${c.description ?? ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      if (statusFilter !== "all" && statusFilterValue(c) !== statusFilter) return false;
      if (procedureFilter !== "all" && (c.procedure_type ?? "all") !== procedureFilter) return false;
      return true;
    });
    rows = [...rows].sort((a, b) => {
      switch (sort) {
        case "newest":
          return a.created_at < b.created_at ? 1 : -1;
        case "title":
          return a.title.localeCompare(b.title);
        case "duration":
          return (b.total_duration_seconds ?? 0) - (a.total_duration_seconds ?? 0);
        default:
          return a.updated_at < b.updated_at ? 1 : -1;
      }
    });
    return rows;
  }, [allCases, search, statusFilter, procedureFilter, sort]);

  const filtersActive = search.trim() !== "" || statusFilter !== "all" || procedureFilter !== "all";

  // Resume review — local browser preference only, never described as synced
  const [resume, setResume] = useState<{ case: Case; positionSeconds: number } | null>(null);
  useEffect(() => {
    if (state !== "ready") return;
    const recentId = window.localStorage.getItem(RESUME_KEY);
    if (!recentId) {
      setResume(null);
      return;
    }
    // Prefer the record from the loaded surface; otherwise fetch by id so a
    // filtered-out recent case still resumes correctly.
    const local = allCases.find((c) => c.id === recentId);
    if (local) {
      const positions = safeParse<Record<string, number>>(window.localStorage.getItem(POSITIONS_KEY), {});
      setResume({ case: local, positionSeconds: positions[recentId] ?? 0 });
      return;
    }
    casesApi
      .get(recentId)
      .then((c) => {
        const positions = safeParse<Record<string, number>>(window.localStorage.getItem(POSITIONS_KEY), {});
        setResume({ case: c, positionSeconds: positions[recentId] ?? 0 });
      })
      .catch(() => {
        // Deleted or inaccessible — clear the stale reference without errors
        window.localStorage.removeItem(RESUME_KEY);
        setResume(null);
      });
  }, [state, allCases]);

  async function handleDelete() {
    if (!deleting || deleteBusy) return;
    setDeleteBusy(true);
    setActionError(null);
    try {
      await casesApi.delete(deleting.id);
      if (window.localStorage.getItem(RESUME_KEY) === deleting.id) {
        window.localStorage.removeItem(RESUME_KEY);
      }
      setDeleting(null);
      load();
    } catch (e) {
      setActionError((e as Error).message || "Delete failed on the server — the case was kept.");
    } finally {
      setDeleteBusy(false);
    }
  }

  async function handleRename(e: React.FormEvent) {
    if (!renaming) return;
    e.preventDefault();
    const title = renaming.title.trim();
    if (!title) return;
    try {
      await casesApi.update(renaming.id, { title });
      setRenaming(null);
      setActionError(null);
      load();
    } catch (err) {
      setActionError((err as Error).message || "Rename failed on the server.");
    }
  }

  const gridThumb = (c: Case) => <CasePreview posterUrl={c.poster_url} title={c.title} />;

  return (
    <div
      className="min-h-screen flex flex-col"
      style={{ background: "var(--rad-canvas, #04080C)", color: "var(--rad-ink, #E7F0F4)", fontFamily: "var(--font-ui)" }}
    >
      <main className="flex-1 max-w-6xl w-full mx-auto px-4 md:px-6 py-8">
        {/* Title + toolbar */}
        <div className="flex flex-wrap items-center justify-between gap-3 mb-1">
          <h1
            className="m-0"
            style={{ fontFamily: "var(--font-serif, Georgia, serif)", fontSize: "clamp(24px, 3.2vw, 32px)", fontWeight: 500 }}
          >
            Case Library
          </h1>
          <span className="text-xs tabular-nums" style={{ color: "var(--rad-ink-muted, #7FA1B0)", fontFamily: "var(--font-mono)" }}>
            {filtered.length} {filtered.length === 1 ? "case" : "cases"}
            {filtersActive ? ` of ${allCases.length}` : ""}
          </span>
        </div>
        <p className="m-0 mb-5 text-[13px]" style={{ color: "var(--rad-ink-muted, #7FA1B0)" }}>
          Recorded training sessions with source-linked evidence. {DISCLOSURE}
        </p>

        {/* Resume review */}
        {resume && (
          <Link
            to={`/cases/${resume.case.id}`}
            className="mb-5 flex items-center gap-4 p-3 rounded-xl no-underline transition-colors hover:bg-[#122733] outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
            style={{ background: "rgba(7, 16, 21, 0.92)", border: "1px solid var(--rad-border-strong, #2A4A58)" }}
          >
            <span className="shrink-0 w-24" style={{ aspectRatio: "16/9" }}>
              {resume.case.poster_url ? (
                <img
                  src={resume.case.poster_url}
                  alt=""
                  className="w-full h-full object-cover block rounded-lg"
                  style={{ border: "1px solid var(--rad-border)" }}
                />
              ) : (
                <span className="w-full h-full flex items-center justify-center rounded-lg" style={{ background: "#04080C", border: "1px solid var(--rad-border)" }}>
                  <Play size={16} style={{ color: "var(--rad-ink-muted)" }} />
                </span>
              )}
            </span>
            <span className="min-w-0 flex flex-col gap-0.5">
              <span className="text-[11px] font-semibold tracking-wider uppercase" style={{ color: "var(--rad-ink-muted, #7FA1B0)" }}>
                Continue reviewing
              </span>
              <span className="text-[14px] font-medium truncate" style={{ color: "var(--rad-ink, #E7F0F4)" }}>
                {resume.case.title}
              </span>
              <span className="text-xs" style={{ color: "var(--rad-ink-muted, #7FA1B0)" }}>
                {resume.positionSeconds > 0 ? `Paused near ${formatDuration(resume.positionSeconds)}` : "Not started"} · saved in this browser
              </span>
            </span>
            <span className="ml-auto shrink-0 inline-flex items-center gap-1 text-[13px] font-medium" style={{ color: "var(--rad-accent-text, #6FC3D4)" }}>
              <Play size={13} /> Resume
            </span>
          </Link>
        )}

        {/* Toolbar */}
        <div
          className="rounded-xl p-3 mb-5 flex flex-col gap-2.5"
          style={{ background: "rgba(7, 16, 21, 0.92)", border: "1px solid var(--rad-border, #1D3340)" }}
        >
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative flex-1 min-w-[200px]">
              <Search size={14} className="absolute left-2.5 top-1/2 -translate-y-1/2" style={{ color: "var(--rad-ink-muted, #7FA1B0)" }} />
              <input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search title, procedure or notes"
                aria-label="Search cases"
                className="w-full text-[13px] pl-8 pr-2.5 py-1.5 rounded-lg outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
                style={{ background: "var(--rad-surface, #0C1C26)", border: "1px solid var(--rad-border)", color: "var(--rad-ink)" }}
              />
            </div>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              aria-label="Filter by status"
              className="text-[13px] px-2.5 py-1.5 rounded-lg outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1] cursor-pointer"
              style={{ background: "var(--rad-surface, #0C1C26)", border: "1px solid var(--rad-border)", color: "var(--rad-ink)" }}
            >
              {STATUS_FILTERS.map((s) => (
                <option key={s.value} value={s.value}>
                  {s.label}
                </option>
              ))}
            </select>
            <select
              value={procedureFilter}
              onChange={(e) => setProcedureFilter(e.target.value)}
              aria-label="Filter by procedure"
              className="text-[13px] px-2.5 py-1.5 rounded-lg outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1] cursor-pointer max-w-[160px]"
              style={{ background: "var(--rad-surface, #0C1C26)", border: "1px solid var(--rad-border)", color: "var(--rad-ink)" }}
            >
              <option value="all">All procedures</option>
              {procedures.slice(1).map((p) => (
                <option key={p} value={p}>
                  {p}
                </option>
              ))}
            </select>
            <select
              value={sort}
              onChange={(e) => setSort(e.target.value as SortKey)}
              aria-label="Sort cases"
              className="text-[13px] px-2.5 py-1.5 rounded-lg outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1] cursor-pointer"
              style={{ background: "var(--rad-surface, #0C1C26)", border: "1px solid var(--rad-border)", color: "var(--rad-ink)" }}
            >
              <option value="recent">Recently updated</option>
              <option value="newest">Newest created</option>
              <option value="title">Title A–Z</option>
              <option value="duration">Longest duration</option>
            </select>
            <div className="flex items-center rounded-lg overflow-hidden" role="group" aria-label="View mode">
              {(["grid", "list"] as ViewMode[]).map((v) => (
                <button
                  key={v}
                  type="button"
                  onClick={() => setView(v)}
                  aria-pressed={view === v}
                  aria-label={`${v} view`}
                  className="inline-flex items-center justify-center w-8 h-8 cursor-pointer outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
                  style={{
                    background: view === v ? "var(--rad-surface-elevated, #122733)" : "var(--rad-surface, #0C1C26)",
                    color: view === v ? "var(--rad-accent-text, #6FC3D4)" : "var(--rad-ink-muted, #7FA1B0)",
                    border: "1px solid var(--rad-border)",
                  }}
                >
                  {v === "grid" ? <Grid3x3 size={14} /> : <List size={14} />}
                </button>
              ))}
            </div>
            {filtersActive && (
              <button
                type="button"
                onClick={() => {
                  setSearch("");
                  setStatusFilter("all");
                  setProcedureFilter("all");
                }}
                className="inline-flex items-center gap-1 text-xs px-2 py-1.5 rounded-lg cursor-pointer transition-colors hover:bg-[#152B37] outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
                style={{ background: "transparent", border: "none", color: "var(--rad-accent-text, #6FC3D4)" }}
              >
                <X size={12} /> Reset filters
              </button>
            )}
          </div>
          {/* Classification segmented */}
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-[11px] font-semibold tracking-wider uppercase" style={{ color: "var(--rad-ink-muted, #7FA1B0)" }}>
              Collection
            </span>
            {(
              [
                { v: "standard", label: "Standard library" },
                { v: "example", label: "Examples" },
                { v: "development_fixture", label: "Development" },
              ] as { v: Classification; label: string }[]
            ).map((opt) => (
              <button
                key={opt.v}
                type="button"
                onClick={() => setClassification(opt.v)}
                aria-pressed={classification === opt.v}
                className="text-xs px-2.5 py-0.5 rounded-full cursor-pointer transition-colors hover:bg-[#152B37] outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
                style={{
                  background: classification === opt.v ? "var(--rad-accent-soft, rgba(42,122,143,0.18))" : "transparent",
                  border: `1px solid ${classification === opt.v ? "var(--rad-accent)" : "var(--rad-border)"}`,
                  color: classification === opt.v ? "var(--rad-accent-text, #6FC3D4)" : "var(--rad-ink-secondary, #B9CDD6)",
                }}
              >
                {opt.label}
              </button>
            ))}
            <button
              type="button"
              onClick={load}
              aria-label="Refresh cases"
              className="ml-auto inline-flex items-center justify-center w-7 h-7 rounded-lg cursor-pointer transition-colors hover:bg-[#152B37] outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
              style={{ background: "transparent", border: "1px solid var(--rad-border)", color: "var(--rad-ink-secondary, #B9CDD6)" }}
            >
              <RefreshCw size={13} />
            </button>
          </div>
        </div>

        {actionError && (
          <div
            className="mb-4 text-[13px] px-3 py-2 rounded-lg"
            style={{ color: "#FCA5A5", background: "rgba(239,68,68,0.10)", border: "1px solid rgba(239,68,68,0.25)" }}
            role="alert"
          >
            {actionError}
          </div>
        )}

        {/* States */}
        {state === "loading" && (
          <div className="py-16 text-center text-sm" style={{ color: "var(--rad-ink-muted, #7FA1B0)" }}>
            Loading cases…
          </div>
        )}
        {state === "error" && (
          <div
            className="py-10 text-center rounded-xl"
            style={{ background: "rgba(239,68,68,0.08)", border: "1px solid rgba(239,68,68,0.25)" }}
            role="alert"
          >
            <p className="m-0 text-[14px]" style={{ color: "#FCA5A5" }}>
              {loadError ?? "The case service is unavailable."}
            </p>
            <button
              type="button"
              onClick={load}
              className="mt-3 inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg text-[13px] font-medium cursor-pointer transition-colors hover:bg-[#164B5A] outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
              style={{ background: "var(--rad-accent, #2A7A8F)", color: "#E7F0F4", border: "none" }}
            >
              <RefreshCw size={13} /> Try again
            </button>
          </div>
        )}
        {state === "ready" && filtered.length === 0 && (
          <div
            className="py-14 text-center rounded-xl flex flex-col items-center gap-3"
            style={{ background: "rgba(7, 16, 21, 0.92)", border: "1px solid var(--rad-border, #1D3340)" }}
          >
            {filtersActive || classification !== "standard" ? (
              <>
                <p className="m-0 text-[14px]" style={{ color: "var(--rad-ink-secondary, #B9CDD6)" }}>
                  No cases match the current filters.
                </p>
                <button
                  type="button"
                  onClick={() => {
                    setSearch("");
                    setStatusFilter("all");
                    setProcedureFilter("all");
                    setClassification("standard");
                  }}
                  className="text-[13px] px-3 py-1.5 rounded-lg cursor-pointer outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
                  style={{ background: "transparent", border: "1px solid var(--rad-border)", color: "var(--rad-accent-text, #6FC3D4)" }}
                >
                  Reset to standard library
                </button>
              </>
            ) : (
              <>
                <p className="m-0 text-[14px]" style={{ color: "var(--rad-ink-secondary, #B9CDD6)" }}>
                  No cases yet. Create one to begin.
                </p>
                <Link
                  to="/cases/new"
                  className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg text-[13px] font-medium no-underline"
                  style={{ background: "var(--rad-accent, #2A7A8F)", color: "#E7F0F4" }}
                >
                  <Plus size={14} /> New case
                </Link>
              </>
            )}
          </div>
        )}

        {/* Grid view */}
        {state === "ready" && view === "grid" && filtered.length > 0 && (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
            {filtered.map((c) => {
              const st = libraryStatus(c);
              return (
                <div
                  key={c.id}
                  className="rounded-xl overflow-hidden flex flex-col relative"
                  style={{ background: "rgba(7, 16, 21, 0.92)", border: "1px solid var(--rad-border, #1D3340)" }}
                >
                  <Link to={`/cases/${c.id}`} className="no-underline" aria-label={`Open ${c.title}`}>
                    {gridThumb(c)}
                  </Link>
                  {/* Context menu */}
                  <div className="absolute top-2 right-2" ref={menuFor === c.id ? menuRef : undefined}>
                    <button
                      type="button"
                      aria-label={`Actions for ${c.title}`}
                      aria-haspopup="menu"
                      aria-expanded={menuFor === c.id}
                      onClick={() => setMenuFor(menuFor === c.id ? null : c.id)}
                      className="inline-flex items-center justify-center w-7 h-7 rounded-lg cursor-pointer outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
                      style={{ background: "rgba(4,8,12,0.75)", border: "1px solid var(--rad-border)", color: "var(--rad-ink-secondary, #B9CDD6)" }}
                    >
                      <MoreVertical size={14} />
                    </button>
                    {menuFor === c.id && (
                      <div
                        role="menu"
                        className="absolute right-0 mt-1 w-44 rounded-lg overflow-hidden z-20"
                        style={{ background: "var(--rad-surface-elevated, #122733)", border: "1px solid var(--rad-border-strong, #2A4A58)" }}
                      >
                        <Link
                          to={`/cases/${c.id}`}
                          onClick={() => setMenuFor(null)}
                          role="menuitem"
                          className="flex items-center gap-2 px-3 py-2 text-[13px] no-underline hover:bg-[#152B37]"
                          style={{ color: "var(--rad-ink, #E7F0F4)" }}
                        >
                          <Eye size={13} /> Open case
                        </Link>
                        <button
                          role="menuitem"
                          type="button"
                          onClick={() => {
                            setRenaming({ id: c.id, title: c.title });
                            setMenuFor(null);
                          }}
                          className="w-full flex items-center gap-2 px-3 py-2 text-[13px] text-left hover:bg-[#152B37] cursor-pointer outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
                          style={{ background: "transparent", border: "none", color: "var(--rad-ink, #E7F0F4)" }}
                        >
                          <Pencil size={13} /> Rename
                        </button>
                        <button
                          role="menuitem"
                          type="button"
                          onClick={() => {
                            setDeleting(c);
                            setMenuFor(null);
                          }}
                          className="w-full flex items-center gap-2 px-3 py-2 text-[13px] text-left hover:bg-[#3a1a1a] cursor-pointer outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
                          style={{ background: "transparent", border: "none", color: "#FCA5A5" }}
                        >
                          <Trash2 size={13} /> Delete…
                        </button>
                      </div>
                    )}
                  </div>
                  <div className="p-3.5 flex flex-col gap-1.5 flex-1">
                    <Link
                      to={`/cases/${c.id}`}
                      className="text-[14px] font-semibold no-underline line-clamp-2 hover:underline outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1] rounded"
                      style={{ color: "var(--rad-ink, #E7F0F4)" }}
                    >
                      {c.title}
                    </Link>
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="text-[11px] px-2 py-0.5 rounded-full font-medium" style={{ background: st.bg, color: st.fg }}>
                        {st.label}
                      </span>
                      {c.procedure_type && (
                        <span className="text-[11px] px-2 py-0.5 rounded-full" style={{ background: "rgba(127,161,176,0.14)", color: "var(--rad-ink-secondary, #B9CDD6)" }}>
                          {c.procedure_type}
                        </span>
                      )}
                    </div>
                    <div className="flex items-center gap-3 text-xs mt-auto pt-1" style={{ color: "var(--rad-ink-muted, #7FA1B0)" }}>
                      <span className="inline-flex items-center gap-1">
                        <Film size={11} /> {c.asset_count}
                      </span>
                      <span className="tabular-nums" style={{ fontFamily: "var(--font-mono)" }}>
                        {formatDuration(c.total_duration_seconds)}
                      </span>
                      <span className="ml-auto">{formatDate(c.updated_at)}</span>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        )}

        {/* List view */}
        {state === "ready" && view === "list" && filtered.length > 0 && (
          <div className="flex flex-col gap-2">
            {filtered.map((c) => {
              const st = libraryStatus(c);
              return (
                <div
                  key={c.id}
                  className="relative rounded-xl p-3 flex items-center gap-3"
                  style={{ background: "rgba(7, 16, 21, 0.92)", border: "1px solid var(--rad-border, #1D3340)" }}
                >
                  <Link to={`/cases/${c.id}`} className="no-underline shrink-0" aria-label={`Open ${c.title}`}>
                    <span className="block w-28 overflow-hidden" style={{ aspectRatio: "16/9", background: "#04080C", border: "1px solid var(--rad-border)", borderRadius: 8 }}>
                      <CasePreview posterUrl={c.poster_url} title={c.title} />
                    </span>
                  </Link>
                  <Link to={`/cases/${c.id}`} className="min-w-0 flex-1 no-underline">
                    <span className="block text-[14px] font-semibold truncate" style={{ color: "var(--rad-ink, #E7F0F4)" }}>
                      {c.title}
                    </span>
                    <span className="flex items-center gap-2 mt-1 flex-wrap">
                      <span className="text-[11px] px-2 py-0.5 rounded-full font-medium" style={{ background: st.bg, color: st.fg }}>
                        {st.label}
                      </span>
                      {c.procedure_type && (
                        <span className="text-[11px]" style={{ color: "var(--rad-ink-muted, #7FA1B0)" }}>
                          {c.procedure_type}
                        </span>
                      )}
                      <span className="text-[11px] inline-flex items-center gap-1" style={{ color: "var(--rad-ink-muted, #7FA1B0)" }}>
                        <Film size={10} /> {c.asset_count}
                      </span>
                      <span className="text-[11px] tabular-nums" style={{ color: "var(--rad-ink-muted, #7FA1B0)", fontFamily: "var(--font-mono)" }}>
                        {formatDuration(c.total_duration_seconds)}
                      </span>
                    </span>
                  </Link>
                  <span className="hidden sm:block text-xs shrink-0" style={{ color: "var(--rad-ink-muted, #7FA1B0)" }}>
                    {formatDate(c.updated_at)}
                  </span>
                  <div className="relative shrink-0" ref={menuFor === c.id ? menuRef : undefined}>
                    <button
                      type="button"
                      aria-label={`Actions for ${c.title}`}
                      aria-expanded={menuFor === c.id}
                      onClick={() => setMenuFor(menuFor === c.id ? null : c.id)}
                      className="inline-flex items-center justify-center w-7 h-7 rounded-lg cursor-pointer outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
                      style={{ background: "transparent", border: "1px solid var(--rad-border)", color: "var(--rad-ink-secondary, #B9CDD6)" }}
                    >
                      <MoreVertical size={14} />
                    </button>
                    {menuFor === c.id && (
                      <div
                        role="menu"
                        className="absolute right-0 mt-1 w-44 rounded-lg overflow-hidden z-20"
                        style={{ background: "var(--rad-surface-elevated, #122733)", border: "1px solid var(--rad-border-strong, #2A4A58)" }}
                      >
                        <button
                          role="menuitem"
                          type="button"
                          onClick={() => {
                            setRenaming({ id: c.id, title: c.title });
                            setMenuFor(null);
                          }}
                          className="w-full flex items-center gap-2 px-3 py-2 text-[13px] text-left hover:bg-[#152B37] cursor-pointer outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
                          style={{ background: "transparent", border: "none", color: "var(--rad-ink, #E7F0F4)" }}
                        >
                          <Pencil size={13} /> Rename
                        </button>
                        <button
                          role="menuitem"
                          type="button"
                          onClick={() => {
                            setDeleting(c);
                            setMenuFor(null);
                          }}
                          className="w-full flex items-center gap-2 px-3 py-2 text-[13px] text-left hover:bg-[#3a1a1a] cursor-pointer outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
                          style={{ background: "transparent", border: "none", color: "#FCA5A5" }}
                        >
                          <Trash2 size={13} /> Delete…
                        </button>
                      </div>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </main>

      {/* Rename dialog */}
      {renaming && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4" role="dialog" aria-modal="true" aria-label="Rename case">
          <div className="absolute inset-0" style={{ background: "rgba(4,8,12,0.6)" }} onClick={() => setRenaming(null)} aria-hidden="true" />
          <form
            onSubmit={handleRename}
            className="relative rounded-xl p-5 w-full max-w-sm flex flex-col gap-3"
            style={{ background: "var(--rad-surface-elevated, #122733)", border: "1px solid var(--rad-border-strong, #2A4A58)" }}
          >
            <label className="text-[13px] font-medium" style={{ color: "var(--rad-ink, #E7F0F4)" }}>
              Case title
              <input
                autoFocus
                value={renaming.title}
                onChange={(e) => setRenaming({ ...renaming, title: e.target.value })}
                maxLength={200}
                className="mt-1.5 w-full text-[13px] px-2.5 py-1.5 rounded-lg outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
                style={{ background: "var(--rad-surface, #0C1C26)", border: "1px solid var(--rad-border)", color: "var(--rad-ink)" }}
              />
            </label>
            <div className="flex items-center justify-end gap-2">
              <button
                type="button"
                onClick={() => setRenaming(null)}
                className="px-3 py-1.5 rounded-lg text-[13px] cursor-pointer outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
                style={{ background: "transparent", border: "1px solid var(--rad-border)", color: "var(--rad-ink-secondary, #B9CDD6)" }}
              >
                Cancel
              </button>
              <button
                type="submit"
                className="px-3.5 py-1.5 rounded-lg text-[13px] font-medium cursor-pointer transition-colors hover:bg-[#164B5A] outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
                style={{ background: "var(--rad-accent, #2A7A8F)", color: "#E7F0F4", border: "none" }}
              >
                Save
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Delete confirmation */}
      {deleting && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4" role="dialog" aria-modal="true" aria-label="Confirm deletion">
          <div className="absolute inset-0" style={{ background: "rgba(4,8,12,0.6)" }} onClick={() => setDeleting(null)} aria-hidden="true" />
          <div
            className="relative rounded-xl p-5 w-full max-w-sm flex flex-col gap-3"
            style={{ background: "var(--rad-surface-elevated, #122733)", border: "1px solid rgba(239,68,68,0.4)" }}
          >
            <h2 className="m-0 text-[15px] font-semibold" style={{ color: "#FCA5A5" }}>
              Delete this case?
            </h2>
            <p className="m-0 text-[13px] leading-relaxed" style={{ color: "var(--rad-ink-secondary, #B9CDD6)" }}>
              "{deleting.title}" and its recordings, evidence and review records will be removed from the
              server. This cannot be undone.
            </p>
            <div className="flex items-center justify-end gap-2">
              <button
                type="button"
                onClick={() => setDeleting(null)}
                className="px-3 py-1.5 rounded-lg text-[13px] cursor-pointer outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
                style={{ background: "transparent", border: "1px solid var(--rad-border)", color: "var(--rad-ink-secondary, #B9CDD6)" }}
              >
                Keep case
              </button>
              <button
                type="button"
                onClick={handleDelete}
                disabled={deleteBusy}
                className="px-3.5 py-1.5 rounded-lg text-[13px] font-medium cursor-pointer transition-colors hover:bg-[#7f1d1d] disabled:opacity-50 outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
                style={{ background: "#B91C1C", color: "#FEE2E2", border: "none" }}
              >
                {deleteBusy ? "Deleting…" : "Delete permanently"}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Footer disclosure */}
      <footer className="border-t mt-auto" style={{ borderColor: "var(--rad-border, #1D3340)" }}>
        <div className="max-w-6xl mx-auto px-4 md:px-6 py-4">
          <p className="m-0 text-xs" style={{ color: "var(--rad-ink-muted, #7FA1B0)" }}>
            {DISCLOSURE}
          </p>
        </div>
      </footer>
    </div>
  );
}
