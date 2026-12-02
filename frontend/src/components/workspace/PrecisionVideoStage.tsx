import { useEffect, useRef, useState } from "react";
import { Pause, Play, RotateCcw, SkipBack, SkipForward, Volume2, VolumeX } from "lucide-react";
import type { MediaObservation } from "../../lib/types";

interface PrecisionVideoStageProps {
  src: string;
  title: string;
  durationHintSeconds: number | null;
  seekTarget: { timeSeconds: number; seq: number } | null;
  frameObservations: MediaObservation[];
  sceneObservations: MediaObservation[];
  onSeekMs: (ms: number) => void;
  onSelectScene?: (scene: MediaObservation) => void;
  onTimeChange?: (currentTimeMs: number) => void;
}

function formatTimecode(seconds: number): string {
  if (!isFinite(seconds) || seconds < 0) return "00:00.0";
  const m = Math.floor(seconds / 60);
  const s = (seconds % 60).toFixed(1).padStart(4, "0");
  return `${String(m).padStart(2, "0")}:${s}`;
}

export function PrecisionVideoStage({
  src,
  title,
  durationHintSeconds,
  seekTarget,
  frameObservations,
  sceneObservations,
  onSeekMs,
  onSelectScene,
  onTimeChange,
}: PrecisionVideoStageProps) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const pendingSeekRef = useRef<number | null>(null);
  const trackRef = useRef<HTMLDivElement>(null);

  const [playing, setPlaying] = useState(false);
  const [muted, setMuted] = useState(false);
  const [currentTime, setCurrentTime] = useState(0);
  const [duration, setDuration] = useState(durationHintSeconds ?? 0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setPlaying(false);
    setCurrentTime(0);
    setDuration(durationHintSeconds ?? 0);
    setError(null);
    setLoading(true);
  }, [src, durationHintSeconds]);

  useEffect(() => {
    if (!seekTarget) return;
    const v = videoRef.current;
    if (!v || v.readyState < 1) {
      pendingSeekRef.current = Math.max(0, seekTarget.timeSeconds);
      return;
    }
    const clamped =
      isFinite(v.duration) && v.duration > 0
        ? Math.min(Math.max(0, seekTarget.timeSeconds), v.duration)
        : Math.max(0, seekTarget.timeSeconds);
    v.currentTime = clamped;
    setCurrentTime(clamped);
    onTimeChange?.(Math.round(clamped * 1000));
    pendingSeekRef.current = null;
  }, [seekTarget, onTimeChange]);

  function togglePlay() {
    const v = videoRef.current;
    if (!v) return;
    if (playing) {
      v.pause();
    } else {
      v.play().catch((e) => setError(`Playback failed: ${e.message}`));
    }
  }

  function stepBy(deltaSeconds: number) {
    const v = videoRef.current;
    if (!v) return;
    const dur = isFinite(v.duration) && v.duration > 0 ? v.duration : duration;
    const next = Math.min(Math.max(0, v.currentTime + deltaSeconds), dur || 0);
    v.currentTime = next;
    setCurrentTime(next);
    onTimeChange?.(Math.round(next * 1000));
  }

  function toggleMute() {
    const v = videoRef.current;
    if (!v) return;
    v.muted = !v.muted;
    setMuted(v.muted);
  }

  function handleTrackClick(e: React.MouseEvent<HTMLDivElement>) {
    const track = trackRef.current;
    const v = videoRef.current;
    const dur = duration || durationHintSeconds || 0;
    if (!track || !v || dur <= 0) return;
    const rect = track.getBoundingClientRect();
    const ratio = Math.min(1, Math.max(0, (e.clientX - rect.left) / rect.width));
    const next = ratio * dur;
    v.currentTime = next;
    setCurrentTime(next);
    onTimeChange?.(Math.round(next * 1000));
  }

  const effectiveDuration = duration > 0 ? duration : (durationHintSeconds ?? 0);
  const progressPct = effectiveDuration > 0 ? Math.min(100, (currentTime / effectiveDuration) * 100) : 0;

  const rulerTicks =
    effectiveDuration > 0
      ? [0, 0.25, 0.5, 0.75, 1].map((r) => ({
          label: formatTimecode(r * effectiveDuration).slice(0, 5),
        }))
      : [];

  return (
    <div
      className="flex flex-col w-full shrink-0"
      role="region"
      aria-label={`Surgical video stage: ${title}`}
    >
      {/* 16:9 Calibrated Radiography Video Stage */}
      <div
        className="relative w-full aspect-video max-h-[56vh] overflow-hidden rounded-[10px]"
        style={{
          background: "#04080C",
          border: "1px solid rgba(71, 175, 193, 0.24)",
          boxShadow:
            "0 18px 42px rgba(0, 0, 0, 0.55), inset 0 0 0 1px rgba(136, 217, 230, 0.06)",
        }}
      >
        {/* Subtle optical reticle corners (never obstructs footage) */}
        <div className="pointer-events-none absolute inset-2.5 z-10" aria-hidden="true">
          <span className="absolute top-0 left-0 w-3 h-3 border-t border-l" style={{ borderColor: "rgba(136, 217, 230, 0.34)" }} />
          <span className="absolute top-0 right-0 w-3 h-3 border-t border-r" style={{ borderColor: "rgba(136, 217, 230, 0.34)" }} />
          <span className="absolute bottom-0 left-0 w-3 h-3 border-b border-l" style={{ borderColor: "rgba(136, 217, 230, 0.34)" }} />
          <span className="absolute bottom-0 right-0 w-3 h-3 border-b border-r" style={{ borderColor: "rgba(136, 217, 230, 0.34)" }} />
        </div>

        {loading && !error && (
          <div className="absolute inset-0 flex items-center justify-center z-10">
            <span className="text-sm" style={{ color: "var(--rad-ink-muted)" }}>
              Loading recording…
            </span>
          </div>
        )}

        {error && (
          <div className="absolute inset-0 flex items-center justify-center p-6 text-center z-10">
            <p className="text-sm" style={{ color: "#FCA5A5" }}>
              {error}
            </p>
          </div>
        )}

        <video
          ref={videoRef}
          src={src}
          className="w-full h-full object-contain block cursor-pointer"
          style={{ opacity: loading ? 0 : 1, transition: "opacity 180ms ease" }}
          preload="metadata"
          onClick={togglePlay}
          onLoadedMetadata={(e) => {
            const v = e.target as HTMLVideoElement;
            setDuration(v.duration);
            if (pendingSeekRef.current !== null) {
              const clamped =
                isFinite(v.duration) && v.duration > 0
                  ? Math.min(Math.max(0, pendingSeekRef.current), v.duration)
                  : Math.max(0, pendingSeekRef.current);
              v.currentTime = clamped;
              setCurrentTime(clamped);
              onTimeChange?.(Math.round(clamped * 1000));
              pendingSeekRef.current = null;
            }
            setLoading(false);
          }}
          onTimeUpdate={(e) => {
            const t = (e.target as HTMLVideoElement).currentTime;
            setCurrentTime(t);
            onTimeChange?.(Math.round(t * 1000));
          }}
          onSeeked={(e) => {
            const t = (e.target as HTMLVideoElement).currentTime;
            setCurrentTime(t);
            onTimeChange?.(Math.round(t * 1000));
          }}
          onPlay={() => setPlaying(true)}
          onPause={() => setPlaying(false)}
          onEnded={() => setPlaying(false)}
          onError={() => {
            setError("Unable to decode video stream in this browser.");
            setLoading(false);
          }}
        />
      </div>

      {/* Precision Source Timeline & Transport Console */}
      {!error && (
        <div
          className="mt-3 flex flex-col gap-2.5 rounded-xl px-4 py-3"
          style={{
            background: "var(--rad-inspector)",
            border: "1px solid var(--rad-border)",
          }}
        >
          {/* Timecode + Legend */}
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-baseline gap-2 min-w-0">
              <span
                className="tabular-nums font-semibold"
                style={{
                  color: "var(--rad-ink)",
                  fontFamily: "var(--font-mono)",
                  fontSize: "14px",
                }}
              >
                {formatTimecode(currentTime)}
              </span>
              <span
                className="tabular-nums"
                style={{
                  color: "var(--rad-ink-muted)",
                  fontFamily: "var(--font-mono)",
                  fontSize: "12px",
                }}
              >
                / {formatTimecode(effectiveDuration)}
              </span>
            </div>

            <div className="flex items-center gap-3 text-xs shrink-0" style={{ color: "var(--rad-ink-secondary)" }}>
              {sceneObservations.length > 0 && (
                <span className="inline-flex items-center gap-1.5">
                  <span
                    className="inline-block w-2 h-2 rotate-45"
                    style={{ background: "var(--rad-accent-text)" }}
                    aria-hidden="true"
                  />
                  <span>
                    {sceneObservations.length} visual shift{sceneObservations.length === 1 ? "" : "s"}
                  </span>
                </span>
              )}
              {frameObservations.length > 0 && (
                <span className="hidden sm:inline" style={{ color: "var(--rad-ink-muted)" }}>
                  {frameObservations.length} keyframes
                </span>
              )}
            </div>
          </div>

          {/* Interactive Timeline Scrubber */}
          <div className="relative pt-1 pb-0.5">
            <div
              ref={trackRef}
              onClick={handleTrackClick}
              role="slider"
              tabIndex={0}
              aria-label="Source recording timeline"
              aria-valuemin={0}
              aria-valuemax={Math.round(effectiveDuration * 1000)}
              aria-valuenow={Math.round(currentTime * 1000)}
              aria-valuetext={`${formatTimecode(currentTime)} of ${formatTimecode(effectiveDuration)}`}
              onKeyDown={(e) => {
                if (e.key === "ArrowRight") {
                  e.preventDefault();
                  stepBy(1);
                } else if (e.key === "ArrowLeft") {
                  e.preventDefault();
                  stepBy(-1);
                } else if (e.key === " ") {
                  e.preventDefault();
                  togglePlay();
                }
              }}
              className="relative h-7 flex items-center cursor-pointer select-none rounded outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]/70"
            >
              <div
                className="w-full h-1.5 rounded-full relative overflow-visible"
                style={{ background: "rgba(127, 161, 176, 0.22)" }}
              >
                <div
                  className="h-full rounded-full"
                  style={{
                    width: `${progressPct}%`,
                    background: "linear-gradient(90deg, #276E7E 0%, #47AFC1 100%)",
                  }}
                />

                {/* Keyframe minor ticks */}
                {effectiveDuration > 0 &&
                  frameObservations.map((f) => {
                    const left = Math.min(100, (f.source_media_time_ms / (effectiveDuration * 1000)) * 100);
                    return (
                      <span
                        key={f.id}
                        aria-hidden="true"
                        className="absolute top-1/2 -translate-y-1/2 w-px h-2.5 pointer-events-none"
                        style={{ left: `${left}%`, background: "rgba(136, 217, 230, 0.30)" }}
                      />
                    );
                  })}

                {/* Clickable Visual Shift Diamond Markers */}
                {effectiveDuration > 0 &&
                  sceneObservations.map((sc) => {
                    const left = Math.min(100, (sc.source_media_time_ms / (effectiveDuration * 1000)) * 100);
                    const isNear = Math.abs(currentTime * 1000 - sc.source_media_time_ms) < 600;
                    return (
                      <button
                        key={sc.id}
                        type="button"
                        title={`Visual shift at ${formatTimecode(sc.source_media_time_ms / 1000)}`}
                        aria-label={`Timeline marker: visual shift at ${formatTimecode(sc.source_media_time_ms / 1000)}`}
                        onClick={(ev) => {
                          ev.stopPropagation();
                          onSeekMs(sc.source_media_time_ms);
                          onSelectScene?.(sc);
                        }}
                        className="group absolute top-1/2 -translate-x-1/2 -translate-y-1/2 z-10 p-2 cursor-pointer bg-transparent border-0 outline-none focus-visible:ring-2 focus-visible:ring-[#88D9E6] rounded"
                        style={{ left: `${left}%` }}
                      >
                        <span
                          className="block w-2.5 h-2.5 rotate-45 transition-transform duration-150 group-hover:scale-125"
                          style={{
                            background: isNear ? "#EDF5F8" : "#88D9E6",
                            border: isNear ? "1.5px solid #47AFC1" : "none",
                            boxShadow: "0 0 8px rgba(71, 175, 193, 0.65)",
                          }}
                        />
                      </button>
                    );
                  })}

                {/* Playhead handle */}
                <span
                  aria-hidden="true"
                  className="absolute top-1/2 -translate-x-1/2 -translate-y-1/2 w-3.5 h-3.5 rounded-full pointer-events-none"
                  style={{
                    left: `${progressPct}%`,
                    background: "var(--rad-ink)",
                    border: "2px solid var(--rad-accent)",
                    boxShadow: "0 1px 6px rgba(0, 0, 0, 0.65)",
                  }}
                />
              </div>
            </div>

            {rulerTicks.length > 0 && (
              <div
                className="flex justify-between text-[11px] mt-0.5 tabular-nums"
                style={{ color: "var(--rad-ink-muted)", fontFamily: "var(--font-mono)" }}
              >
                {rulerTicks.map((t, i) => (
                  <span key={i}>{t.label}</span>
                ))}
              </div>
            )}
          </div>

          {/* Transport Bar */}
          <div className="flex items-center justify-between gap-2 pt-0.5">
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                onClick={togglePlay}
                disabled={loading}
                aria-label={playing ? "Pause recording" : "Play recording"}
                className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg text-[13px] font-medium cursor-pointer transition-colors duration-150 hover:bg-[#1C3F50] outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1] disabled:opacity-40"
                style={{
                  background: "var(--rad-surface-elevated)",
                  color: "var(--rad-ink)",
                  border: "1px solid var(--rad-border-strong)",
                }}
              >
                {playing ? <Pause size={14} /> : <Play size={14} />}
                <span>{playing ? "Pause" : "Play"}</span>
              </button>

              <button
                type="button"
                onClick={() => stepBy(-2)}
                aria-label="Step back 2 seconds"
                className="p-2 rounded-lg cursor-pointer transition-colors duration-150 hover:bg-[#152B37] hover:text-[#EDF5F8] outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
                style={{
                  background: "transparent",
                  color: "var(--rad-ink-secondary)",
                  border: "1px solid var(--rad-border)",
                }}
              >
                <SkipBack size={14} />
              </button>

              <button
                type="button"
                onClick={() => stepBy(2)}
                aria-label="Step forward 2 seconds"
                className="p-2 rounded-lg cursor-pointer transition-colors duration-150 hover:bg-[#152B37] hover:text-[#EDF5F8] outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
                style={{
                  background: "transparent",
                  color: "var(--rad-ink-secondary)",
                  border: "1px solid var(--rad-border)",
                }}
              >
                <SkipForward size={14} />
              </button>

              <button
                type="button"
                onClick={() => onSeekMs(0)}
                aria-label="Reset to start"
                className="p-2 rounded-lg cursor-pointer transition-colors duration-150 hover:bg-[#152B37] hover:text-[#EDF5F8] outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
                style={{
                  background: "transparent",
                  color: "var(--rad-ink-secondary)",
                  border: "1px solid var(--rad-border)",
                }}
              >
                <RotateCcw size={13} />
              </button>
            </div>

            <button
              type="button"
              onClick={toggleMute}
              aria-label={muted ? "Unmute audio" : "Mute audio"}
              className="p-2 rounded-lg cursor-pointer transition-colors duration-150 hover:bg-[#152B37] hover:text-[#EDF5F8] outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
              style={{
                background: "transparent",
                color: "var(--rad-ink-secondary)",
                border: "1px solid var(--rad-border)",
              }}
            >
              {muted ? <VolumeX size={14} /> : <Volume2 size={14} />}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
