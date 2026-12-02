import { useEffect, useState } from "react";
import type { MediaObservation, ProcessingJob, VideoAsset } from "../../lib/types";
import { processingApi } from "../../lib/api";

interface ProcessingPanelProps {
  caseId: string;
  asset: VideoAsset;
  onSeekMs: (sourceTimeMs: number) => void;
  onJobUpdated?: () => void;
}

function formatMs(ms: number): string {
  const totalSec = ms / 1000;
  const m = Math.floor(totalSec / 60);
  const s = (totalSec % 60).toFixed(1).padStart(4, "0");
  return `${m}:${s}`;
}

function audioStatusLabel(job: ProcessingJob): string {
  switch (job.transcript_status) {
    case "no_audio":
      return "No audio stream detected — transcript empty/unavailable";
    case "audio_extracted_no_stt_provider":
      return "16 kHz mono WAV extracted — STT/transcription provider not configured";
    case "transcribed":
      return "Audio transcribed";
    case "failed":
      return "Audio extraction failed";
    default:
      return "Audio not yet checked";
  }
}

export function ProcessingPanel({ caseId, asset, onSeekMs, onJobUpdated }: ProcessingPanelProps) {
  const [latestJob, setLatestJob] = useState<ProcessingJob | null>(null);
  const [observations, setObservations] = useState<MediaObservation[]>([]);
  const [selectedObsId, setSelectedObsId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Load persisted job & observations whenever active asset changes
  useEffect(() => {
    let cancelled = false;
    async function fetchInitial() {
      setLoading(true);
      setError(null);
      setSelectedObsId(null);
      try {
        const [jobs, obs] = await Promise.all([
          processingApi.listJobs(caseId, asset.id),
          processingApi.listObservations(caseId, asset.id),
        ]);
        if (cancelled) return;
        setLatestJob(jobs[0] ?? null);
        setObservations(obs);
      } catch (err: unknown) {
        if (cancelled) return;
        const e = err as { message?: string };
        setError(e.message ?? "Failed to load processing status");
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    fetchInitial();
    return () => {
      cancelled = true;
    };
  }, [caseId, asset.id]);

  // Poll active job while queued/running — strictly server-reported progress
  useEffect(() => {
    if (!latestJob || (latestJob.status !== "queued" && latestJob.status !== "running")) {
      return;
    }
    let cancelled = false;
    const jobId = latestJob.id;
    const timer = window.setInterval(async () => {
      try {
        const updated = await processingApi.getJob(caseId, jobId);
        if (cancelled) return;
        if (updated.status !== "queued" && updated.status !== "running") {
          const obs = await processingApi.listObservations(caseId, asset.id);
          if (cancelled) return;
          setObservations(obs);
          setLatestJob(updated);
          onJobUpdated?.();
        } else {
          setLatestJob(updated);
        }
      } catch {
        // Keep polling gracefully on transient hiccup
      }
    }, 500);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [caseId, asset.id, latestJob, onJobUpdated]);

  async function handleRunProcessing(forceReprocess: boolean) {
    setSubmitting(true);
    setError(null);
    try {
      const job = await processingApi.start(caseId, asset.id, {
        sampling_fps: 0.5,
        max_frames: 60,
        force_reprocess: forceReprocess,
      });
      setLatestJob(job);
      // Poll immediately once in case fast FFmpeg run already finished
      const refreshed = await processingApi.getJob(caseId, job.id);
      setLatestJob(refreshed);
      if (refreshed.status === "completed") {
        const obs = await processingApi.listObservations(caseId, asset.id);
        setObservations(obs);
        onJobUpdated?.();
      } else if (refreshed.status === "unsupported" || refreshed.status === "failed") {
        onJobUpdated?.();
      }
    } catch (err: unknown) {
      const e = err as { message?: string };
      setError(e.message ?? "Failed to start processing");
    } finally {
      setSubmitting(false);
    }
  }

  const frameObservations = observations.filter((o) => o.modality === "video_frame");
  const isRunning = latestJob?.status === "queued" || latestJob?.status === "running";
  const isAssetFailed = asset.status === "failed";

  return (
    <section
      className="rounded-lg p-4 flex flex-col gap-3 shrink-0"
      style={{
        background: "#1f1f23",
        border: "1px solid rgba(255,255,255,0.08)",
      }}
      aria-label="Multimodal media processing"
    >
      {/* Header + Action */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="min-w-0">
          <p
            className="text-xs font-medium tracking-wider"
            style={{ color: "#e4e4e7", fontFamily: "var(--font-mono)" }}
          >
            MEDIA PROCESSING · SOURCE FRAMES &amp; AUDIO
          </p>
          <p className="text-xs mt-0.5" style={{ color: "var(--color-ink-muted)" }}>
            Deterministic FFmpeg frame extraction (0.5 fps) &amp; audio check. Click any frame to seek the recording.
          </p>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          {!isAssetFailed && (
            <button
              type="button"
              disabled={submitting || isRunning || loading}
              onClick={() => handleRunProcessing(latestJob?.status === "completed")}
              className="text-xs px-3 py-1.5 rounded font-medium transition-opacity disabled:opacity-40"
              style={{
                background: "var(--color-accent)",
                color: "#fff",
                border: "none",
                cursor: submitting || isRunning ? "not-allowed" : "pointer",
                fontFamily: "var(--font-mono)",
              }}
            >
              {isRunning
                ? `PROCESSING ${latestJob?.progress_percent ?? 0}%`
                : latestJob?.status === "completed"
                  ? "RE-RUN PREPROCESSING"
                  : latestJob?.status === "failed"
                    ? "RETRY PROCESSING"
                    : "EXTRACT FRAMES & AUDIO"}
            </button>
          )}
        </div>
      </div>

      {/* Error banner */}
      {error && (
        <div
          className="rounded px-3 py-2 text-xs"
          style={{ background: "rgba(239,68,68,0.12)", color: "#fca5a5", border: "1px solid rgba(239,68,68,0.3)" }}
          role="alert"
        >
          {error}
        </div>
      )}

      {/* Unsupported or Failed Job state */}
      {(latestJob?.status === "unsupported" || latestJob?.status === "failed") && (
        <div
          className="rounded px-3 py-2.5 text-xs flex flex-col gap-1"
          style={{ background: "rgba(239,68,68,0.10)", border: "1px solid rgba(239,68,68,0.28)" }}
          role="alert"
        >
          <span className="font-medium" style={{ color: "#fca5a5", fontFamily: "var(--font-mono)" }}>
            {latestJob.status === "unsupported" ? "UNSUPPORTED RECORDING" : "PROCESSING FAILED"}
          </span>
          <span style={{ color: "#d4d4d8" }}>
            {latestJob.error_message ?? "This recording could not be processed."}
          </span>
        </div>
      )}

      {/* Live server-reported progress bar */}
      {isRunning && latestJob && (
        <div className="flex flex-col gap-1.5">
          <div className="flex justify-between text-xs" style={{ color: "var(--color-ink-muted)", fontFamily: "var(--font-mono)" }}>
            <span>STEP: {latestJob.current_step.toUpperCase()}</span>
            <span>{latestJob.progress_percent}%</span>
          </div>
          <div className="w-full h-1.5 rounded-full overflow-hidden" style={{ background: "rgba(255,255,255,0.1)" }}>
            <div
              className="h-full transition-all duration-200"
              style={{ width: `${latestJob.progress_percent}%`, background: "var(--color-accent)" }}
            />
          </div>
        </div>
      )}

      {/* Completed preprocessing summary + HONEST AI availability disclosure */}
      {latestJob?.status === "completed" && (
        <div className="flex flex-col gap-2.5">
          <div
            className="rounded px-3 py-2 text-xs flex flex-wrap gap-x-4 gap-y-1"
            style={{
              background: "rgba(255,255,255,0.04)",
              border: "1px solid rgba(255,255,255,0.08)",
              fontFamily: "var(--font-mono)",
            }}
          >
            <span style={{ color: "var(--color-success)" }}>
              PREPROCESSING: {latestJob.frames_extracted} FRAMES EXTRACTED
            </span>
            <span style={{ color: "#d4d4d8" }}>
              AUDIO: {audioStatusLabel(latestJob)}
            </span>
          </div>

          {/* Truthful AI provider state — NEVER pretend FFmpeg preprocessing is AI understanding */}
          {latestJob.ai_inference_status !== "completed" && (
            <div
              className="rounded px-3 py-2 text-xs"
              style={{
                background: "rgba(245,158,11,0.10)",
                border: "1px solid rgba(245,158,11,0.28)",
                color: "#fcd34d",
              }}
              role="status"
            >
              <span className="font-medium" style={{ fontFamily: "var(--font-mono)" }}>
                AI INFERENCE UNAVAILABLE ({latestJob.ai_inference_status.toUpperCase()}):{" "}
              </span>
              <span style={{ color: "#e4e4e7" }}>
                {latestJob.ai_inference_message ??
                  "Gemini credentials are not configured. No surgical phases or clinical findings were generated."}
              </span>
            </div>
          )}

          {/* Extracted source-timed frame strip — click any frame to seek real <video> */}
          {frameObservations.length > 0 && (
            <div className="flex flex-col gap-2">
              <p className="text-xs" style={{ color: "var(--color-ink-muted)", fontFamily: "var(--font-mono)" }}>
                SOURCE-TIMED FRAMES ({frameObservations.length}) — CLICK TO SEEK VIDEO
              </p>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                {frameObservations.map((obs) => {
                  const isSelected = selectedObsId === obs.id;
                  return (
                    <button
                      key={obs.id}
                      type="button"
                      onClick={() => {
                        setSelectedObsId(obs.id);
                        onSeekMs(obs.source_media_time_ms);
                      }}
                      className="flex flex-col rounded overflow-hidden text-left transition-colors min-w-0"
                      style={{
                        background: "#141417",
                        border: `1px solid ${isSelected ? "var(--color-accent)" : "rgba(255,255,255,0.12)"}`,
                        cursor: "pointer",
                        padding: 0,
                      }}
                      aria-label={`Seek video to ${formatMs(obs.source_media_time_ms)}`}
                      aria-pressed={isSelected}
                    >
                      {obs.artifact_url && (
                        <img
                          src={obs.artifact_url}
                          alt={`Source frame at ${formatMs(obs.source_media_time_ms)}`}
                          className="w-full aspect-video object-cover block"
                          loading="lazy"
                        />
                      )}
                      <div className="px-2 py-1.5 flex items-center justify-between gap-1">
                        <span
                          className="text-xs font-medium tabular-nums"
                          style={{ color: isSelected ? "var(--color-accent)" : "#e4e4e7", fontFamily: "var(--font-mono)" }}
                        >
                          {formatMs(obs.source_media_time_ms)}
                        </span>
                        <span
                          className="text-[10px] tabular-nums"
                          style={{ color: "var(--color-ink-muted)", fontFamily: "var(--font-mono)" }}
                        >
                          {obs.source_media_time_ms}ms
                        </span>
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>
          )}
        </div>
      )}

      {/* Honest empty state before first processing run */}
      {!loading && !latestJob && !isAssetFailed && (
        <p className="text-xs" style={{ color: "var(--color-ink-muted)", fontFamily: "var(--font-mono)" }}>
          Not yet processed. Run FFmpeg preprocessing to extract source-timed frames and check audio streams.
        </p>
      )}

      {/* Honest pointer to Issue #7 Memory search */}
      <p
        className="text-[11px] pt-2 border-t"
        style={{
          borderColor: "rgba(255,255,255,0.06)",
          color: "var(--color-ink-muted)",
          fontFamily: "var(--font-mono)",
        }}
      >
        MEMORY SEARCH (Issue #7): NOT CONFIGURED — case-scoped VideoDB / observation search contract defined; no search hits fabricated.
      </p>
    </section>
  );
}
