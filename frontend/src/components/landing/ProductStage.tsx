import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Eye, History, Loader2, Play, Search, ShieldCheck } from "lucide-react";
import { HaloSegmented } from "../ui/halo-segmented";
import { memoryApi, processingApi } from "../../lib/api";
import type { MediaObservation, MemorySearchResponse } from "../../lib/types";

const PrecisionVideoStage = lazy(() =>
  import("../workspace/PrecisionVideoStage").then((m) => ({ default: m.PrecisionVideoStage })),
);

type Chapter = "sight" | "memory" | "sentinel";

interface CheckpointRow {
  id: string;
  asset_id: string;
  status: string;
  start_ms: number;
  review_question: string;
}

function formatMs(ms: number): string {
  const totalSec = ms / 1000;
  const m = Math.floor(totalSec / 60);
  const s = (totalSec % 60).toFixed(1).padStart(4, "0");
  return `${m}:${s}`;
}

/**
 * ProductStage — the landing page's connected-intelligence experience.
 *
 * Renders REAL records from one configured example case through the same
 * components the workspace uses (precision player, observation list,
 * case-bounded retrieval, review checkpoints). Nothing is fabricated: when
 * the example case or a capability is unavailable, the section shows an
 * honest reduced state. Read-only by design — a visitor never triggers
 * processing jobs or mutations.
 */
export function ProductStage({ caseId, caseTitle }: { caseId: string; caseTitle: string }) {
  const [chapter, setChapter] = useState<Chapter>("sight");
  const [assets, setAssets] = useState<{ id: string; stream_url: string; original_filename: string; duration_seconds: number | null }[]>([]);
  const [activeAsset, setActiveAsset] = useState(0);
  const [observations, setObservations] = useState<MediaObservation[]>([]);
  const [checkpoints, setCheckpoints] = useState<CheckpointRow[]>([]);
  const [seekTarget, setSeekTarget] = useState<{ timeSeconds: number; seq: number } | null>(null);
  const [playheadMs, setPlayheadMs] = useState(0);
  const [query, setQuery] = useState("");
  const [searchResult, setSearchResult] = useState<MemorySearchResponse | null>(null);
  const [searchFailed, setSearchFailed] = useState<string | null>(null);
  const [searching, setSearching] = useState(false);
  const [selectedObs, setSelectedObs] = useState<MediaObservation | null>(null);
  const seekSeq = useRef(0);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      let rows: { id: string; stream_url: string; original_filename: string; duration_seconds: number | null }[] = [];
      try {
        const fetched = await import("../../lib/api").then((m) => m.assetsApi.list(caseId));
        if (!cancelled && fetched.length > 0) {
          rows = fetched.map((a) => ({
            id: a.id,
            stream_url: a.stream_url,
            original_filename: a.original_filename,
            duration_seconds: a.duration_seconds,
          }));
          setAssets(rows);
        }
      } catch {
        /* reduced state */
      }
      const firstAsset = rows[0]?.id;
      if (firstAsset) {
        try {
          const obs = await processingApi.listObservations(caseId, firstAsset);
          if (!cancelled && activeAsset === 0) setObservations(obs);
        } catch {
          /* reduced state */
        }
      }
      try {
        const res = await fetch(`/api/cases/${caseId}/checkpoints`);
        if (res.ok && !cancelled) setCheckpoints(await res.json());
      } catch {
        /* reduced state */
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [caseId]);

  const current = assets[activeAsset];

  // Observations follow the ACTIVE recording identity; stale responses for a
  // previous asset are ignored when the identity changes mid-flight.
  useEffect(() => {
    if (!current) return;
    let cancelled = false;
    const assetIdAtRequest = current.id;
    processingApi
      .listObservations(caseId, assetIdAtRequest)
      .then((obs) => {
        if (!cancelled && current.id === assetIdAtRequest) setObservations(obs);
      })
      .catch(() => {
        /* reduced state */
      });
    return () => {
      cancelled = true;
    };
  }, [caseId, current]);

  const seekTo = useCallback((ms: number) => {
    seekSeq.current += 1;
    setSeekTarget({ timeSeconds: ms / 1000, seq: seekSeq.current });
    setPlayheadMs(ms);
  }, []);

  const sortedObservations = useMemo(
    () => [...observations].sort((a, b) => a.source_media_time_ms - b.source_media_time_ms),
    [observations],
  );

  async function runSearch(e: React.FormEvent) {
    e.preventDefault();
    const q = query.trim();
    if (!q) return;
    setSearching(true);
    setSearchFailed(null);
    try {
      const res = await memoryApi.search(caseId, { query: q, mode: "multimodal", limit: 5 });
      setSearchResult(res);
    } catch (err) {
      // Distinguish a failed REQUEST from an honest empty result.
      setSearchFailed((err as Error).message || "Search request failed.");
      setSearchResult(null);
    } finally {
      setSearching(false);
    }
  }

  const chapters = [
    { value: "sight", label: "Sight", icon: <Eye size={13} /> },
    { value: "memory", label: "Memory", icon: <History size={13} /> },
    { value: "sentinel", label: "Sentinel", icon: <ShieldCheck size={13} /> },
  ];

  return (
    <div
      className="rounded-2xl overflow-hidden"
      style={{ background: "rgba(7, 16, 21, 0.92)", border: "1px solid var(--rad-border-strong, #2A4A58)" }}
    >
      {/* Chapter selector */}
      <div className="px-4 md:px-6 pt-4 pb-3 flex flex-wrap items-center justify-between gap-3">
        <div className="max-w-xs">
          <HaloSegmented
            ariaLabel="Intelligence chapters"
            items={chapters.map((ch) => ({ value: ch.value, label: (
              <span className="flex items-center gap-1.5">{ch.icon}{ch.label}</span>
            ) }))}
            value={chapter}
            onValueChange={(v) => setChapter(v as Chapter)}
          />
        </div>
        <span className="text-xs truncate" style={{ color: "var(--rad-ink-muted)" }}>
          Live records from an example training case — {caseTitle}
        </span>
      </div>

      <div className="grid md:grid-cols-[minmax(0,1fr)_320px] gap-4 px-4 md:px-6 pb-6">
        {/* Video stage */}
        <div className="min-w-0">
          {current ? (
            <Suspense
              fallback={
                <div className="aspect-video rounded-xl flex items-center justify-center" style={{ background: "#04080C", border: "1px solid var(--rad-border)" }}>
                  <Loader2 size={18} className="animate-spin" style={{ color: "var(--rad-accent)" }} />
                </div>
              }
            >
              <PrecisionVideoStage
                src={current.stream_url}
                title={current.original_filename}
                durationHintSeconds={current.duration_seconds}
                seekTarget={seekTarget}
                frameObservations={[]}
                sceneObservations={[]}
                onSeekMs={(ms) => seekTo(ms)}
                onTimeChange={setPlayheadMs}
              />
            </Suspense>
          ) : (
            <div className="aspect-video rounded-xl flex flex-col items-center justify-center gap-2" style={{ background: "#04080C", border: "1px solid var(--rad-border)" }}>
              <Play size={22} style={{ color: "var(--rad-ink-muted)" }} />
              <p className="m-0 text-sm" style={{ color: "var(--rad-ink-muted)" }}>
                Example recording unavailable right now.
              </p>
            </div>
          )}
          <div className="flex items-center justify-between mt-2 text-xs" style={{ color: "var(--rad-ink-muted)" }}>
            <span className="tabular-nums" style={{ fontFamily: "var(--font-mono)" }}>
              {formatMs(playheadMs)} / {current ? formatMs((current.duration_seconds ?? 0) * 1000) : "—"}
            </span>
            <span>Every panel reads the same source clock</span>
          </div>
        </div>

        {/* Chapter panel */}
        <div className="min-w-0 flex flex-col gap-2" style={{ minHeight: 220 }}>
          {chapter === "sight" && (
            <>
              <p className="m-0 text-xs" style={{ color: "var(--rad-ink-muted)" }}>
                Source-derived visual shifts and observations — select one to move the playhead.
              </p>
              <div className="flex flex-col gap-1.5 overflow-y-auto" style={{ maxHeight: 260 }}>
                {sortedObservations.length === 0 && (
                  <p className="m-0 text-[13px]" style={{ color: "var(--rad-ink-muted)" }}>
                    No stored observations for this example right now.
                  </p>
                )}
                {sortedObservations.map((o) => (
                  <button
                    key={o.id}
                    type="button"
                    onClick={() => {
                      setSelectedObs(o);
                      seekTo(o.source_media_time_ms);
                    }}
                    className="text-left rounded-lg px-3 py-2 cursor-pointer transition-colors hover:bg-[#152B37] outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
                    style={{
                      background: selectedObs?.id === o.id ? "var(--rad-surface-elevated, #122733)" : "var(--rad-surface, #0C1C26)",
                      border: `1px solid ${selectedObs?.id === o.id ? "var(--rad-accent)" : "var(--rad-border)"}`,
                    }}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs tabular-nums" style={{ color: "var(--rad-accent-text)", fontFamily: "var(--font-mono)" }}>
                        {formatMs(o.source_media_time_ms)}
                      </span>
                      <span className="text-[10px] px-1.5 py-0.5 rounded-full" style={{ background: "rgba(127,161,176,0.14)", color: "var(--rad-ink-secondary)" }}>
                        {o.modality === "scene_event" ? "visual shift" : o.modality === "ai_observation" ? "observation" : o.modality}
                      </span>
                    </div>
                    <p className="text-[13px] m-0 mt-1 leading-snug" style={{ color: "var(--rad-ink-secondary)" }}>
                      {o.summary}
                    </p>
                  </button>
                ))}
              </div>
            </>
          )}

          {chapter === "memory" && (
            <>
              <p className="m-0 text-xs" style={{ color: "var(--rad-ink-muted)" }}>
                Ask this case for a moment — results link back to the exact source time.
              </p>
              <form onSubmit={runSearch} className="flex items-center gap-1.5">
                <input
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder="e.g. bright field"
                  aria-label="Search this example case"
                  className="flex-1 min-w-0 text-[13px] px-2.5 py-1.5 rounded-lg outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
                  style={{ background: "var(--rad-surface, #0C1C26)", border: "1px solid var(--rad-border)", color: "var(--rad-ink)" }}
                />
                <button
                  type="submit"
                  disabled={searching || !query.trim()}
                  aria-label="Search"
                  className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-xs font-medium cursor-pointer transition-colors hover:bg-[#164B5A] disabled:opacity-40 outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
                  style={{ background: "var(--rad-accent, #2A7A8F)", color: "#E7F0F4" }}
                >
                  {searching ? <Loader2 size={12} className="animate-spin" /> : <Search size={12} />}
                </button>
              </form>
              <div className="flex flex-col gap-1.5 overflow-y-auto" style={{ maxHeight: 240 }}>
                {searchFailed && (
                  <p className="m-0 text-[13px]" style={{ color: "#FCA5A5" }} role="alert">
                    Search request failed: {searchFailed}
                  </p>
                )}
                {!searchFailed && !searchResult && (
                  <p className="m-0 text-[13px]" style={{ color: "var(--rad-ink-muted)" }}>
                    Retrieval runs case-bounded against stored records only.
                  </p>
                )}
                {searchResult && searchResult.status !== "ok" && (
                  <p className="m-0 text-[13px]" style={{ color: "#FBD38D" }}>
                    {searchResult.message || `Retrieval unavailable (${searchResult.status}).`}
                  </p>
                )}
                {searchResult && searchResult.status === "ok" && searchResult.hits.length === 0 && (
                  <p className="m-0 text-[13px]" style={{ color: "var(--rad-ink-muted)" }}>
                    {searchResult.message || "No matching records — an honest empty result."}
                  </p>
                )}
                {searchResult?.hits.map((h, i) => (
                  <button
                    key={i}
                    type="button"
                    onClick={() => {
                      seekTo(h.start_ms);
                      const assetIdx = assets.findIndex((a) => a.id === h.source_asset_id);
                      if (assetIdx >= 0) setActiveAsset(assetIdx);
                    }}
                    className="text-left rounded-lg px-3 py-2 cursor-pointer transition-colors hover:bg-[#152B37] outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
                    style={{ background: "var(--rad-surface, #0C1C26)", border: "1px solid var(--rad-border)" }}
                  >
                    <span className="text-xs tabular-nums" style={{ color: "var(--rad-accent-text)", fontFamily: "var(--font-mono)" }}>
                      {formatMs(h.start_ms)}
                    </span>
                    <p className="text-[13px] m-0 mt-1 leading-snug" style={{ color: "var(--rad-ink-secondary)" }}>
                      {h.excerpt_text}
                    </p>
                    <div className="flex items-center gap-1.5 mt-1 flex-wrap">
                      {h.evidence_kind && (
                        <span
                          className="text-[10px] px-1.5 py-0.5 rounded-full"
                          style={{
                            background:
                              h.evidence_kind === "qa_fixture"
                                ? "rgba(239,169,68,0.16)"
                                : h.evidence_kind === "live_model"
                                  ? "var(--rad-accent-soft)"
                                  : "rgba(127,161,176,0.14)",
                            color:
                              h.evidence_kind === "qa_fixture"
                                ? "#FBD38D"
                                : h.evidence_kind === "live_model"
                                  ? "var(--rad-accent-text)"
                                  : "var(--rad-ink-secondary)",
                          }}
                        >
                          {h.evidence_kind}
                        </span>
                      )}
                      {h.uncertainty_note && (
                        <span className="text-[10px] truncate" style={{ color: "var(--rad-ink-muted)" }}>
                          {h.uncertainty_note}
                        </span>
                      )}
                    </div>
                  </button>
                ))}
              </div>
            </>
          )}

          {chapter === "sentinel" && (
            <>
              <p className="m-0 text-xs" style={{ color: "var(--rad-ink-muted)" }}>
                Evidence-linked review checkpoints — a human confirms, dismisses or leaves each open.
              </p>
              <div className="flex flex-col gap-1.5 overflow-y-auto" style={{ maxHeight: 260 }}>
                {checkpoints.length === 0 && (
                  <p className="m-0 text-[13px]" style={{ color: "var(--rad-ink-muted)" }}>
                    No checkpoints recorded for this example yet. Review happens in the workspace.
                  </p>
                )}
                {checkpoints.map((cp) => (
                  <div
                    key={cp.id}
                    className="rounded-lg px-3 py-2"
                    style={{ background: "var(--rad-surface, #0C1C26)", border: "1px solid var(--rad-border)" }}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs tabular-nums" style={{ color: "var(--rad-accent-text)", fontFamily: "var(--font-mono)" }}>
                        {formatMs(cp.start_ms)}
                      </span>
                      <span className="text-[10px] px-1.5 py-0.5 rounded-full" style={{ background: "rgba(127,161,176,0.14)", color: "var(--rad-ink-secondary)" }}>
                        {cp.status.replace("_", " ")}
                      </span>
                    </div>
                    <p className="text-[10px] m-0" style={{ color: "var(--rad-ink-muted)", fontFamily: "var(--font-mono)" }}>
                      evidence from recording {cp.asset_id.slice(0, 8)}…
                    </p>
                    <p className="text-[13px] m-0 mt-1 leading-snug" style={{ color: "var(--rad-ink-secondary)" }}>
                      {cp.review_question}
                    </p>
                  </div>
                ))}
              </div>
              <Link
                to="/cases"
                className="text-xs no-underline"
                style={{ color: "var(--rad-accent-text)" }}
              >
                Open the workspace to review →
              </Link>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
