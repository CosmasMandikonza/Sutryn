import { useEffect, useState, useCallback } from "react";
import { useParams, Link } from "react-router-dom";
import type { Case, VideoAsset } from "../lib/types";
import { casesApi, assetsApi } from "../lib/api";
import { VideoPlayer } from "../components/video/VideoPlayer";
import { UploadZone } from "../components/video/UploadZone";
import { ProcessingPanel } from "../components/video/ProcessingPanel";
import { MemorySearchPanel } from "../components/video/MemorySearchPanel";

type LoadState = "loading" | "not_found" | "error" | "ready";

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function formatDuration(seconds: number | null): string {
  if (seconds === null) return "—";
  const m = Math.floor(seconds / 60);
  const s = Math.floor(seconds % 60);
  return `${m}:${s.toString().padStart(2, "0")}`;
}

function mediaStatusBadge(asset: VideoAsset): { label: string; color: string } {
  switch (asset.media_status) {
    case "queued":
      return { label: "QUEUED", color: "var(--color-warning)" };
    case "validating":
      return { label: "VALIDATING", color: "var(--color-accent)" };
    case "validated":
      return { label: "MEDIA VALIDATED", color: "var(--color-success)" };
    case "failed":
      return { label: "VALIDATION FAILED", color: "var(--color-error)" };
  }
}

function analysisStatusBadge(status: VideoAsset["analysis_status"]): { label: string; color: string } {
  switch (status) {
    case "indexed":
      return { label: "INDEXED", color: "var(--color-success)" };
    case "preprocessed_no_ai":
      return { label: "PREPROCESSED · NO AI", color: "var(--color-warning)" };
    case "processing":
      return { label: "PROCESSING", color: "var(--color-accent)" };
    case "queued":
      return { label: "INDEX QUEUED", color: "var(--color-warning)" };
    case "unsupported":
      return { label: "UNSUPPORTED", color: "var(--color-error)" };
    case "failed":
      return { label: "FAILED", color: "var(--color-error)" };
    case "not_configured":
      return { label: "NOT CONFIGURED", color: "var(--color-ink-muted)" };
    case "not_indexed":
    default:
      return { label: "NOT INDEXED", color: "var(--color-ink-muted)" };
  }
}

export function WorkspacePage() {
  const { caseId } = useParams<{ caseId: string }>();
  const [loadState, setLoadState] = useState<LoadState>("loading");
  const [errorMsg, setErrorMsg] = useState("");
  const [caseData, setCaseData] = useState<Case | null>(null);
  const [assets, setAssets] = useState<VideoAsset[]>([]);
  const [activeAsset, setActiveAsset] = useState<VideoAsset | null>(null);
  const [seekTarget, setSeekTarget] = useState<{ timeSeconds: number; seq: number } | null>(null);
  const [memoryRefreshKey, setMemoryRefreshKey] = useState(0);

  const refreshAssets = useCallback(async () => {
    if (!caseId) return;
    try {
      const updated = await assetsApi.list(caseId);
      setAssets(updated);
      setActiveAsset((prev) => (prev ? updated.find((a) => a.id === prev.id) ?? prev : updated[0] ?? null));
      setMemoryRefreshKey((k) => k + 1);
    } catch {
      /* keep current UI state on transient refresh failure */
    }
  }, [caseId]);

  function handleSeekMs(sourceTimeMs: number) {
    setSeekTarget((prev) => ({
      timeSeconds: sourceTimeMs / 1000,
      seq: (prev?.seq ?? 0) + 1,
    }));
  }

  function handleSelectCitation(sourceAssetId: string, startMs: number) {
    const targetAsset = assets.find((a) => a.id === sourceAssetId);
    if (targetAsset && targetAsset.id !== activeAsset?.id) {
      setActiveAsset(targetAsset);
    }
    handleSeekMs(startMs);
  }

  async function load() {
    if (!caseId) return;
    setLoadState("loading");
    try {
      const [c, a] = await Promise.all([
        casesApi.get(caseId),
        assetsApi.list(caseId),
      ]);
      setCaseData(c);
      setAssets(a);
      if (a.length > 0) setActiveAsset(a[0]);
      setLoadState("ready");
    } catch (err: unknown) {
      const e = err as { code?: string; message?: string };
      if (e.code === "NOT_FOUND") {
        setLoadState("not_found");
      } else {
        setErrorMsg(e.message ?? "Unknown error");
        setLoadState("error");
      }
    }
  }

  useEffect(() => { load(); }, [caseId]); // eslint-disable-line react-hooks/exhaustive-deps

  function handleUploadSuccess(asset: VideoAsset, _streamUrl: string) {
    setAssets((prev) => [asset, ...prev]);
    setActiveAsset(asset);
  }

  function handleUploadValidationFailed(asset: VideoAsset) {
    // Keep recordings list truthful with persisted backend state, without claiming playback success
    setAssets((prev) => [asset, ...prev]);
  }

  // ----------------------------------------------------------------
  // Loading / error / not_found states — before full render
  // ----------------------------------------------------------------
  if (loadState === "loading") {
    return (
      <div className="flex items-center justify-center min-h-[calc(100vh-3rem)]" aria-live="polite" aria-busy="true">
        <span className="text-sm" style={{ color: "var(--color-ink-muted)", fontFamily: "var(--font-mono)" }}>
          Loading case…
        </span>
      </div>
    );
  }

  if (loadState === "not_found") {
    return (
      <div className="flex flex-col items-center justify-center min-h-[calc(100vh-3rem)] gap-4 text-center px-6">
        <p className="text-sm font-medium" style={{ color: "var(--color-ink)" }}>Case not found</p>
        <p className="text-xs" style={{ color: "var(--color-ink-muted)" }}>
          This case ID does not exist or has been deleted.
        </p>
        <Link
          to="/cases"
          className="text-xs"
          style={{ color: "var(--color-accent)", fontFamily: "var(--font-mono)" }}
        >
          ← Back to Cases
        </Link>
      </div>
    );
  }

  if (loadState === "error") {
    return (
      <div className="flex flex-col items-center justify-center min-h-[calc(100vh-3rem)] gap-3 px-6 text-center">
        <p className="text-sm font-medium" style={{ color: "var(--color-error)" }}>Failed to load case</p>
        <p className="text-xs" style={{ color: "var(--color-ink-muted)" }}>{errorMsg}</p>
        <button
          onClick={load}
          className="text-xs px-3 py-1.5 rounded"
          style={{ background: "var(--color-divider)", border: "none", cursor: "pointer", color: "var(--color-ink)" }}
        >
          Retry
        </button>
      </div>
    );
  }

  if (!caseData) return null;

  // ----------------------------------------------------------------
  // Workspace layout
  // ----------------------------------------------------------------
  return (
    <div className="flex flex-col min-h-[calc(100vh-3rem)] md:h-[calc(100vh-3rem)] md:overflow-hidden">
      {/* Top strip */}
      <div
        className="flex flex-wrap items-center justify-between gap-2 px-4 sm:px-5 py-2.5 border-b shrink-0"
        style={{ borderColor: "var(--color-divider)", background: "var(--color-surface)" }}
      >
        <div className="flex items-center gap-2 sm:gap-3 min-w-0 flex-1">
          <Link
            to="/cases"
            className="text-xs shrink-0"
            style={{ color: "var(--color-ink-muted)", textDecoration: "none", fontFamily: "var(--font-mono)" }}
          >
            ← Cases
          </Link>
          <span style={{ color: "var(--color-divider)" }} aria-hidden="true">│</span>
          <span className="text-sm font-medium truncate min-w-0" style={{ color: "var(--color-ink)" }}>
            {caseData.title}
          </span>
          {caseData.procedure_type && (
            <span
              className="text-xs px-2 py-0.5 rounded shrink-0 max-w-[140px] truncate"
              style={{
                background: "var(--color-divider)",
                color: "var(--color-ink-secondary)",
                fontFamily: "var(--font-mono)",
              }}
            >
              {caseData.procedure_type.toUpperCase()}
            </span>
          )}
        </div>

        <span
          className="text-xs shrink-0"
          style={{ color: "var(--color-ink-muted)", fontFamily: "var(--font-mono)" }}
        >
          SIMULATION
        </span>
      </div>

      {/* Main workspace: video + right panel
          On mobile (<768px): stacked vertically (video full-width above, panel below)
          On desktop (>=768px): side-by-side */}
      <div className="flex flex-col md:flex-row flex-1 md:overflow-hidden">
        {/* Left: video area */}
        <div
          className="flex flex-col md:overflow-y-auto p-4 gap-4 min-w-0 flex-1"
          style={{ background: "var(--color-stage)" }}
        >
          {activeAsset ? (
            <>
              {/* Show failed state clearly instead of attempting playback */}
              {activeAsset.status === "failed" ? (
                <div
                  className="rounded-lg p-5 sm:p-6 text-sm text-center"
                  style={{ background: "rgba(239,68,68,0.08)", border: "1px solid rgba(239,68,68,0.2)" }}
                  role="alert"
                >
                  <p className="font-medium mb-1" style={{ color: "var(--color-error)", fontFamily: "var(--font-mono)" }}>
                    VALIDATION FAILED — NOT PLAYABLE
                  </p>
                  <p className="text-xs break-words" style={{ color: "var(--color-ink-muted)" }}>
                    {activeAsset.error_message ?? "This file could not be validated as playable video."}
                  </p>
                  <p className="text-xs mt-2 opacity-60 break-words" style={{ color: "var(--color-ink-muted)", fontFamily: "var(--font-mono)" }}>
                    File saved for diagnostics — upload an MP4 (H.264/AAC) or WebM (VP8/VP9) recording for guaranteed browser playback.
                  </p>
                </div>
              ) : (
                <VideoPlayer
                  src={activeAsset.stream_url}
                  title={activeAsset.original_filename}
                  seekTarget={seekTarget}
                  className="w-full"
                />
              )}
              {/* Asset metadata bar — explicitly separates media validation from future AI indexing */}
              <div
                className="flex gap-x-5 gap-y-3 flex-wrap px-1"
                style={{ fontFamily: "var(--font-mono)" }}
              >
                {[
                  { label: "FILE", value: activeAsset.original_filename, breakAll: true },
                  { label: "SIZE", value: formatBytes(activeAsset.size_bytes) },
                  { label: "DURATION", value: formatDuration(activeAsset.duration_seconds) },
                  {
                    label: "MEDIA",
                    value: mediaStatusBadge(activeAsset).label,
                    color: mediaStatusBadge(activeAsset).color,
                  },
                  {
                    label: "AI INDEX",
                    value: analysisStatusBadge(activeAsset.analysis_status).label,
                    color: analysisStatusBadge(activeAsset.analysis_status).color,
                  },
                ].map(({ label, value, color, breakAll }) => (
                  <div key={label} className="flex flex-col gap-0.5 min-w-0 max-w-full">
                    <span className="text-xs" style={{ color: "var(--color-ink-muted)" }}>{label}</span>
                    <span
                      className={breakAll ? "text-xs break-all" : "text-xs"}
                      style={{ color: color ?? "var(--color-ink-muted)" }}
                    >
                      {value}
                    </span>
                  </div>
                ))}
              </div>

              {/* Multimodal preprocessing & source-timed frame strip (Issue #6) */}
              <ProcessingPanel
                caseId={caseId!}
                asset={activeAsset}
                onSeekMs={handleSeekMs}
                onJobUpdated={refreshAssets}
              />
            </>
          ) : (
            <div className="flex flex-col items-center justify-center flex-1 gap-3 py-16 text-center">
              <div className="text-4xl opacity-20" aria-hidden="true">▷</div>
              <p className="text-sm" style={{ color: "var(--color-ink-muted)" }}>
                No recording selected
              </p>
              <p className="text-xs" style={{ color: "var(--color-ink-muted)" }}>
                Upload a recording or select one from the recordings panel.
              </p>
            </div>
          )}
        </div>

        {/* Right (desktop) / Bottom (mobile): case evidence search, recordings & upload panel */}
        <div
          className="flex flex-col w-full md:w-[clamp(280px,30vw,360px)] md:shrink-0 border-t md:border-t-0 md:border-l md:overflow-y-auto min-w-0"
          style={{
            borderColor: "var(--color-divider)",
            background: "var(--color-canvas)",
          }}
        >
          {/* Case-scoped evidence search (Issue #7) */}
          <MemorySearchPanel
            caseId={caseId!}
            refreshKey={memoryRefreshKey}
            onSelectCitation={handleSelectCitation}
          />

          {/* Recordings section */}
          <div className="px-4 pt-5 pb-3 border-b" style={{ borderColor: "var(--color-divider)" }}>
            <p
              className="text-xs font-medium mb-3"
              style={{ color: "var(--color-ink)", fontFamily: "var(--font-mono)" }}
            >
              RECORDINGS ({assets.length})
            </p>

            {assets.length === 0 ? (
              <p className="text-xs" style={{ color: "var(--color-ink-muted)" }}>
                No recordings yet. Upload one below.
              </p>
            ) : (
              <div className="flex flex-col gap-2">
                {assets.map((asset) => {
                  const mediaBadge = mediaStatusBadge(asset);
                  const aiBadge = analysisStatusBadge(asset.analysis_status);
                  const isActive = activeAsset?.id === asset.id;
                  return (
                    <button
                      key={asset.id}
                      onClick={() => setActiveAsset(asset)}
                      className="flex flex-col gap-1 text-left w-full min-w-0 rounded-lg px-3 py-2.5 transition-colors"
                      style={{
                        background: isActive ? "var(--color-surface)" : "transparent",
                        border: `1px solid ${isActive ? "var(--color-accent)" : "var(--color-divider)"}`,
                        cursor: "pointer",
                      }}
                      aria-pressed={isActive}
                      aria-label={`Select recording: ${asset.original_filename}`}
                    >
                      <span className="text-xs font-medium truncate block w-full" style={{ color: "var(--color-ink)" }}>
                        {asset.original_filename}
                      </span>
                      <div className="flex items-center justify-between gap-2 w-full">
                        <span
                          className="text-xs truncate"
                          style={{ color: mediaBadge.color, fontFamily: "var(--font-mono)" }}
                        >
                          {mediaBadge.label}
                        </span>
                        <span
                          className="text-xs tabular-nums shrink-0"
                          style={{ color: "var(--color-ink-muted)", fontFamily: "var(--font-mono)" }}
                        >
                          {formatBytes(asset.size_bytes)}
                        </span>
                      </div>
                      <span
                        className="text-[11px] opacity-75"
                        style={{ color: aiBadge.color, fontFamily: "var(--font-mono)" }}
                      >
                        AI: {aiBadge.label}
                      </span>
                    </button>
                  );
                })}
              </div>
            )}
          </div>

          {/* Upload additional recording */}
          <div className="px-4 py-4">
            <p
              className="text-xs font-medium mb-3"
              style={{ color: "var(--color-ink)", fontFamily: "var(--font-mono)" }}
            >
              ADD RECORDING
            </p>
            <UploadZone
              caseId={caseId!}
              onSuccess={handleUploadSuccess}
              onValidationFailed={handleUploadValidationFailed}
            />
          </div>
        </div>
      </div>
    </div>
  );
}
