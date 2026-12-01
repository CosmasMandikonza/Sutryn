import { useEffect, useState } from "react";
import { useParams, Link } from "react-router-dom";
import type { Case, VideoAsset } from "../lib/types";
import { casesApi, assetsApi } from "../lib/api";
import { VideoPlayer } from "../components/video/VideoPlayer";
import { UploadZone } from "../components/video/UploadZone";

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

function statusBadge(status: VideoAsset["status"]): { label: string; color: string } {
  switch (status) {
    case "queued":
      return { label: "QUEUED", color: "var(--color-warning)" };
    case "processing":
      return { label: "PROCESSING", color: "var(--color-accent)" };
    case "ready":
      return { label: "READY", color: "var(--color-success)" };
    case "failed":
      return { label: "FAILED", color: "var(--color-error)" };
  }
}

export function WorkspacePage() {
  const { caseId } = useParams<{ caseId: string }>();
  const [loadState, setLoadState] = useState<LoadState>("loading");
  const [errorMsg, setErrorMsg] = useState("");
  const [caseData, setCaseData] = useState<Case | null>(null);
  const [assets, setAssets] = useState<VideoAsset[]>([]);
  const [activeAsset, setActiveAsset] = useState<VideoAsset | null>(null);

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
    <div className="flex flex-col h-[calc(100vh-3rem)] overflow-hidden">
      {/* Top strip */}
      <div
        className="flex items-center justify-between px-5 py-2.5 border-b shrink-0"
        style={{ borderColor: "var(--color-divider)", background: "var(--color-surface)" }}
      >
        <div className="flex items-center gap-3 min-w-0">
          <Link
            to="/cases"
            className="text-xs shrink-0"
            style={{ color: "var(--color-ink-muted)", textDecoration: "none", fontFamily: "var(--font-mono)" }}
          >
            ← Cases
          </Link>
          <span style={{ color: "var(--color-divider)" }} aria-hidden="true">│</span>
          <span className="text-sm font-medium truncate" style={{ color: "var(--color-ink)" }}>
            {caseData.title}
          </span>
          {caseData.procedure_type && (
            <span
              className="text-xs px-2 py-0.5 rounded shrink-0"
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
          On mobile (<640px): stacked vertically (video above, panel below)
          On desktop: side-by-side */}
      <div className="flex flex-1 overflow-hidden" style={{ flexDirection: "row" }}>
        {/* Left: video area */}
        <div
          className="flex flex-col overflow-y-auto p-4 gap-4"
          style={{ background: "var(--color-stage)", minWidth: 0, flex: "1 1 0" }}
        >
          {activeAsset ? (
            <>
              {/* Show failed state clearly instead of attempting playback */}
              {activeAsset.status === "failed" ? (
                <div
                  className="rounded-lg p-6 text-sm text-center"
                  style={{ background: "rgba(239,68,68,0.08)", border: "1px solid rgba(239,68,68,0.2)" }}
                  role="alert"
                >
                  <p className="font-medium mb-1" style={{ color: "var(--color-error)", fontFamily: "var(--font-mono)" }}>
                    VALIDATION FAILED — NOT PLAYABLE
                  </p>
                  <p className="text-xs" style={{ color: "var(--color-ink-muted)" }}>
                    {activeAsset.error_message ?? "This file could not be validated as playable video."}
                  </p>
                  <p className="text-xs mt-2 opacity-50" style={{ color: "var(--color-ink-muted)", fontFamily: "var(--font-mono)" }}>
                    File saved for diagnostics — upload a supported MP4, WebM, MOV, or AVI recording.
                  </p>
                </div>
              ) : (
                <VideoPlayer
                  src={activeAsset.stream_url}
                  title={activeAsset.original_filename}
                  className="w-full"
                />
              )}
              {/* Asset metadata bar */}
              <div
                className="flex gap-5 flex-wrap px-1"
                style={{ fontFamily: "var(--font-mono)" }}
              >
                {[
                  { label: "FILE", value: activeAsset.original_filename },
                  { label: "SIZE", value: formatBytes(activeAsset.size_bytes) },
                  { label: "DURATION", value: formatDuration(activeAsset.duration_seconds) },
                  {
                    label: "STATUS",
                    value: statusBadge(activeAsset.status).label,
                    color: statusBadge(activeAsset.status).color,
                  },
                ].map(({ label, value, color }) => (
                  <div key={label} className="flex flex-col gap-0.5">
                    <span className="text-xs" style={{ color: "var(--color-ink-muted)" }}>{label}</span>
                    <span className="text-xs" style={{ color: color ?? "var(--color-ink-muted)" }}>{value}</span>
                  </div>
                ))}
              </div>

              {/* Future panels placeholder */}
              <div
                className="mt-2 rounded-lg px-5 py-4 text-xs text-center opacity-30"
                style={{
                  border: "1px dashed var(--color-divider)",
                  color: "var(--color-ink-muted)",
                  fontFamily: "var(--font-mono)",
                }}
              >
                SIGHT · MEMORY · SENTINEL — available in Issues #6–#10
              </div>
            </>
          ) : (
            <div className="flex flex-col items-center justify-center flex-1 gap-3 py-16 text-center">
              <div className="text-4xl opacity-20" aria-hidden="true">▷</div>
              <p className="text-sm" style={{ color: "var(--color-ink-muted)" }}>
                No recording selected
              </p>
              <p className="text-xs" style={{ color: "var(--color-ink-muted)" }}>
                Upload a recording or select one from the right panel.
              </p>
            </div>
          )}
        </div>

        {/* Right: evidence/asset panel */}
        <div
          className="flex flex-col shrink-0 border-l overflow-y-auto"
          style={{
            borderColor: "var(--color-divider)",
            background: "var(--color-canvas)",
            width: "clamp(260px, 28vw, 320px)",
          }}
        >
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
                  const badge = statusBadge(asset.status);
                  const isActive = activeAsset?.id === asset.id;
                  return (
                    <button
                      key={asset.id}
                      onClick={() => setActiveAsset(asset)}
                      className="flex flex-col gap-1 text-left w-full rounded-lg px-3 py-2.5 transition-colors"
                      style={{
                        background: isActive ? "var(--color-surface)" : "transparent",
                        border: `1px solid ${isActive ? "var(--color-accent)" : "var(--color-divider)"}`,
                        cursor: "pointer",
                      }}
                      aria-pressed={isActive}
                      aria-label={`Select recording: ${asset.original_filename}`}
                    >
                      <span className="text-xs font-medium truncate block" style={{ color: "var(--color-ink)" }}>
                        {asset.original_filename}
                      </span>
                      <div className="flex items-center justify-between gap-2">
                        <span
                          className="text-xs"
                          style={{ color: badge.color, fontFamily: "var(--font-mono)" }}
                        >
                          {badge.label}
                        </span>
                        <span
                          className="text-xs tabular-nums"
                          style={{ color: "var(--color-ink-muted)", fontFamily: "var(--font-mono)" }}
                        >
                          {formatBytes(asset.size_bytes)}
                        </span>
                      </div>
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
            <UploadZone caseId={caseId!} onSuccess={handleUploadSuccess} />
          </div>
        </div>
      </div>
    </div>
  );
}
