import { useEffect, useState } from "react";
import type {
  MemoryCitation,
  MemoryIndexStatus,
  MemorySearchMode,
  MemorySearchResponse,
} from "../../lib/types";
import { memoryApi } from "../../lib/api";

interface MemorySearchPanelProps {
  caseId: string;
  /** Increment whenever a processing job finishes so memory index status refreshes automatically. */
  refreshKey: number;
  /** Select the cited recording (if different from active) and seek <video> to startMs. */
  onSelectCitation: (assetId: string, startMs: number) => void;
}

function formatMs(ms: number): string {
  const totalSec = ms / 1000;
  const m = Math.floor(totalSec / 60);
  const s = (totalSec % 60).toFixed(1).padStart(4, "0");
  return `${m}:${s}`;
}

function stateBadge(state: MemoryIndexStatus["state"]): { label: string; color: string } {
  switch (state) {
    case "indexed":
      return { label: "AI INDEXED", color: "var(--color-success)" };
    case "partial":
      return { label: "FTS5 · MEDIA EVENTS ONLY", color: "var(--color-warning)" };
    case "indexing_in_progress":
      return { label: "INDEXING", color: "var(--color-accent)" };
    case "provider_unavailable":
    case "failed":
      return { label: "UNAVAILABLE", color: "var(--color-error)" };
    case "not_configured":
      return { label: "NOT CONFIGURED", color: "var(--color-ink-muted)" };
    case "not_indexed":
    default:
      return { label: "NOT INDEXED", color: "var(--color-ink-muted)" };
  }
}

export function MemorySearchPanel({ caseId, refreshKey, onSelectCitation }: MemorySearchPanelProps) {
  const [status, setStatus] = useState<MemoryIndexStatus | null>(null);
  const [query, setQuery] = useState("");
  const [mode, setMode] = useState<MemorySearchMode>("multimodal");
  const [searching, setSearching] = useState(false);
  const [result, setResult] = useState<MemorySearchResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selectedHitKey, setSelectedHitKey] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    memoryApi
      .status(caseId)
      .then((st) => {
        if (!cancelled) setStatus(st);
      })
      .catch(() => {
        /* keep previous status on transient failure */
      });
    return () => {
      cancelled = true;
    };
  }, [caseId, refreshKey]);

  async function handleSearch(e: React.FormEvent) {
    e.preventDefault();
    const trimmed = query.trim();
    if (!trimmed) return;
    setSearching(true);
    setError(null);
    setSelectedHitKey(null);
    try {
      const res = await memoryApi.search(caseId, {
        query: trimmed,
        mode,
        limit: 10,
      });
      setResult(res);
    } catch (err: unknown) {
      const ex = err as { message?: string };
      setError(ex.message ?? "Memory search request failed");
    } finally {
      setSearching(false);
    }
  }

  function handleCitationClick(hit: MemoryCitation, idx: number) {
    setSelectedHitKey(`${hit.source_asset_id}-${hit.start_ms}-${idx}`);
    onSelectCitation(hit.source_asset_id, hit.start_ms);
  }

  const badge = status ? stateBadge(status.state) : null;

  return (
    <section
      className="px-4 py-4 border-b flex flex-col gap-3 min-w-0"
      style={{ borderColor: "var(--color-divider)" }}
      aria-label="Case evidence search"
    >
      {/* Header + Honest Index Status */}
      <div className="flex items-center justify-between gap-2">
        <p
          className="text-xs font-medium"
          style={{ color: "var(--color-ink)", fontFamily: "var(--font-mono)" }}
        >
          MEMORY SEARCH
        </p>
        {badge && (
          <span
            className="text-[10px] font-medium shrink-0"
            style={{ color: badge.color, fontFamily: "var(--font-mono)" }}
          >
            {badge.label}
          </span>
        )}
      </div>

      {/* Honest index coverage line */}
      {status && (
        <p className="text-[11px] leading-snug break-words" style={{ color: "var(--color-ink-secondary)" }}>
          {status.message}
        </p>
      )}

      {/* Search Form */}
      <form onSubmit={handleSearch} className="flex flex-col gap-2">
        <div className="flex gap-1.5 min-w-0">
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search case evidence (e.g. bright, dark, audio)…"
            aria-label="Search case evidence"
            className="flex-1 min-w-0 rounded-md px-2.5 py-1.5 text-xs"
            style={{
              background: "var(--color-surface)",
              border: "1px solid var(--color-divider)",
              color: "var(--color-ink)",
              outline: "none",
            }}
          />
          <button
            type="submit"
            disabled={searching || !query.trim()}
            className="px-3 py-1.5 rounded-md text-xs font-medium shrink-0 disabled:opacity-40"
            style={{
              background: "var(--color-ink)",
              color: "var(--color-canvas)",
              border: "none",
              cursor: searching || !query.trim() ? "not-allowed" : "pointer",
              fontFamily: "var(--font-mono)",
            }}
          >
            {searching ? "…" : "FIND"}
          </button>
        </div>

        {/* Mode filter */}
        <div className="flex items-center gap-1" role="group" aria-label="Search modality">
          {(
            [
              { id: "multimodal", label: "All" },
              { id: "visual", label: "Visual" },
              { id: "spoken", label: "Audio" },
            ] as { id: MemorySearchMode; label: string }[]
          ).map((m) => (
            <button
              key={m.id}
              type="button"
              onClick={() => setMode(m.id)}
              className="text-[11px] px-2 py-0.5 rounded"
              style={{
                background: mode === m.id ? "var(--color-ink)" : "transparent",
                color: mode === m.id ? "var(--color-canvas)" : "var(--color-ink-secondary)",
                border: "1px solid var(--color-divider)",
                cursor: "pointer",
                fontFamily: "var(--font-mono)",
              }}
              aria-pressed={mode === m.id}
            >
              {m.label}
            </button>
          ))}
        </div>
      </form>

      {/* Network/HTTP error */}
      {error && (
        <div
          className="rounded px-3 py-2 text-xs"
          style={{ background: "rgba(239,68,68,0.08)", border: "1px solid rgba(239,68,68,0.25)", color: "var(--color-error)" }}
          role="alert"
        >
          {error}
        </div>
      )}

      {/* Search Results / Honest Non-Hit States */}
      {result && (
        <div className="flex flex-col gap-2" aria-live="polite">
          {result.status !== "ok" ? (
            <div
              className="rounded-md px-3 py-2.5 text-xs flex flex-col gap-1"
              style={{
                background: "var(--color-surface)",
                border: "1px solid var(--color-divider)",
              }}
              role="status"
            >
              <span
                className="text-[11px] font-medium"
                style={{
                  color:
                    result.status === "provider_unavailable"
                      ? "var(--color-error)"
                      : "var(--color-ink)",
                  fontFamily: "var(--font-mono)",
                }}
              >
                {result.status === "no_evidence_found"
                  ? "NO MATCHING EVIDENCE"
                  : result.status === "not_indexed"
                    ? "CASE NOT INDEXED"
                    : result.status === "indexing_in_progress"
                      ? "INDEXING IN PROGRESS"
                      : "SEARCH UNAVAILABLE"}
              </span>
              <span className="break-words" style={{ color: "var(--color-ink-secondary)" }}>
                {result.message}
              </span>
            </div>
          ) : (
            <>
              <div className="flex items-center justify-between gap-2">
                <span
                  className="text-[11px]"
                  style={{ color: "var(--color-ink-muted)", fontFamily: "var(--font-mono)" }}
                >
                  {result.hits.length} CITATION{result.hits.length === 1 ? "" : "S"} · CLICK TO SEEK
                </span>
                <span
                  className="text-[10px]"
                  style={{ color: "var(--color-ink-muted)", fontFamily: "var(--font-mono)" }}
                >
                  RELEVANCE ≠ TRUTH
                </span>
              </div>

              <div className="flex flex-col gap-2">
                {result.hits.map((hit, idx) => {
                  const key = `${hit.source_asset_id}-${hit.start_ms}-${idx}`;
                  const isSelected = selectedHitKey === key;
                  return (
                    <button
                      key={key}
                      type="button"
                      onClick={() => handleCitationClick(hit, idx)}
                      className="flex flex-col gap-1.5 text-left w-full min-w-0 rounded-lg p-2.5 transition-colors"
                      style={{
                        background: "var(--color-surface)",
                        border: `1px solid ${isSelected ? "var(--color-accent)" : "var(--color-divider)"}`,
                        cursor: "pointer",
                      }}
                      aria-label={`Seek citation at ${formatMs(hit.start_ms)} in ${hit.recording_filename ?? "recording"}`}
                    >
                      <div className="flex items-center justify-between gap-2 w-full">
                        <span
                          className="text-xs font-semibold tabular-nums"
                          style={{ color: "var(--color-accent)", fontFamily: "var(--font-mono)" }}
                        >
                          ▶ {formatMs(hit.start_ms)} ({hit.start_ms}ms)
                        </span>
                        <span
                          className="text-[10px] px-1.5 py-0.5 rounded shrink-0"
                          style={{
                            background: hit.model_generated
                              ? "rgba(59,130,246,0.10)"
                              : "var(--color-divider)",
                            color: hit.model_generated
                              ? "var(--color-accent)"
                              : "var(--color-ink-secondary)",
                            fontFamily: "var(--font-mono)",
                          }}
                        >
                          {hit.model_generated ? `AI · ${hit.provider.toUpperCase()}` : "PIXEL EVENT"}
                        </span>
                      </div>

                      {hit.recording_filename && (
                        <span
                          className="text-[11px] truncate block w-full"
                          style={{ color: "var(--color-ink-muted)", fontFamily: "var(--font-mono)" }}
                        >
                          {hit.recording_filename}
                        </span>
                      )}

                      {hit.artifact_url && (
                        <img
                          src={hit.artifact_url}
                          alt={`Evidence frame at ${formatMs(hit.start_ms)}`}
                          className="w-full aspect-video object-cover rounded block"
                          loading="lazy"
                        />
                      )}

                      <p className="text-xs leading-snug break-words" style={{ color: "var(--color-ink)" }}>
                        {hit.excerpt_text}
                      </p>

                      {hit.uncertainty_note && (
                        <p className="text-[11px] leading-snug break-words" style={{ color: "var(--color-ink-muted)" }}>
                          Note: {hit.uncertainty_note}
                        </p>
                      )}
                    </button>
                  );
                })}
              </div>
            </>
          )}
        </div>
      )}
    </section>
  );
}
