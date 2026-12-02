import { useRef, useState, useEffect } from "react";
import { clsx } from "clsx";

interface VideoPlayerProps {
  src: string;
  title?: string;
  className?: string;
  /** Programmatic source-timestamp seek (used by extracted frame & citation clicks). */
  seekTarget?: { timeSeconds: number; seq: number } | null;
}

export function VideoPlayer({ src, title, className, seekTarget }: VideoPlayerProps) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const pendingSeekRef = useRef<number | null>(null);
  const [playing, setPlaying] = useState(false);
  const [currentTime, setCurrentTime] = useState(0);
  const [duration, setDuration] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    // Reset state on src change
    setPlaying(false);
    setCurrentTime(0);
    setDuration(0);
    setError(null);
    setLoading(true);
  }, [src]);

  useEffect(() => {
    if (!seekTarget) return;
    const v = videoRef.current;
    if (!v || v.readyState < 1) {
      // Defer seek until metadata loads (essential when a citation switches to another recording)
      pendingSeekRef.current = Math.max(0, seekTarget.timeSeconds);
      return;
    }
    const clamped =
      isFinite(v.duration) && v.duration > 0
        ? Math.min(Math.max(0, seekTarget.timeSeconds), v.duration)
        : Math.max(0, seekTarget.timeSeconds);
    v.currentTime = clamped;
    setCurrentTime(clamped);
    pendingSeekRef.current = null;
  }, [seekTarget]);

  function formatTime(seconds: number): string {
    if (!isFinite(seconds)) return "0:00";
    const m = Math.floor(seconds / 60);
    const s = Math.floor(seconds % 60);
    return `${m}:${s.toString().padStart(2, "0")}`;
  }

  function handlePlayPause() {
    const v = videoRef.current;
    if (!v) return;
    if (playing) {
      v.pause();
    } else {
      v.play().catch((e) => setError(`Playback failed: ${e.message}`));
    }
  }

  function handleSeek(e: React.ChangeEvent<HTMLInputElement>) {
    const v = videoRef.current;
    if (!v || !duration) return;
    const t = (parseFloat(e.target.value) / 1000) * duration;
    v.currentTime = t;
    setCurrentTime(t);
  }

  const progress = duration > 0 ? (currentTime / duration) * 1000 : 0;

  return (
    <div
      className={clsx("rounded-lg overflow-hidden flex flex-col shrink-0", className)}
      style={{ background: "var(--color-stage)" }}
      role="region"
      aria-label={title ?? "Video player"}
    >
      {/* Video element */}
      <div className="relative aspect-video max-h-[58vh] w-full bg-black">
        {loading && !error && (
          <div className="absolute inset-0 flex items-center justify-center">
            <span className="text-xs" style={{ color: "var(--color-ink-muted)", fontFamily: "var(--font-mono)" }}>
              Loading…
            </span>
          </div>
        )}
        {error && (
          <div className="absolute inset-0 flex items-center justify-center p-4 text-center">
            <span className="text-sm" style={{ color: "var(--color-error)" }}>
              {error}
            </span>
          </div>
        )}
        <video
          ref={videoRef}
          src={src}
          className={clsx("w-full h-full object-contain", loading && "opacity-0")}
          preload="metadata"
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
              pendingSeekRef.current = null;
            }
            setLoading(false);
          }}
          onTimeUpdate={(e) => setCurrentTime((e.target as HTMLVideoElement).currentTime)}
          onSeeked={(e) => setCurrentTime((e.target as HTMLVideoElement).currentTime)}
          onPlay={() => setPlaying(true)}
          onPause={() => setPlaying(false)}
          onEnded={() => setPlaying(false)}
          onError={() => {
            setError("Failed to load video. The file may be unsupported or corrupt.");
            setLoading(false);
          }}
        />
      </div>

      {/* Controls */}
      {!error && (
        <div className="flex flex-col gap-2 px-4 py-3" style={{ background: "#1f1f23" }}>
          {/* Seek bar */}
          <input
            type="range"
            min={0}
            max={1000}
            value={progress}
            onChange={handleSeek}
            className="w-full h-1 cursor-pointer accent-blue-500"
            aria-label="Seek"
            style={{ accentColor: "var(--color-accent)" }}
          />

          {/* Play/pause + time */}
          <div className="flex items-center justify-between">
            <button
              onClick={handlePlayPause}
              disabled={loading}
              className="flex items-center gap-2 text-xs px-3 py-1.5 rounded transition-opacity disabled:opacity-40"
              style={{
                background: "var(--color-accent)",
                color: "#fff",
                border: "none",
                cursor: loading ? "not-allowed" : "pointer",
                fontFamily: "var(--font-mono)",
              }}
              aria-label={playing ? "Pause" : "Play"}
            >
              {playing ? "⏸ PAUSE" : "▶ PLAY"}
            </button>

            <span
              className="text-xs tabular-nums"
              style={{ color: "var(--color-ink-muted)", fontFamily: "var(--font-mono)" }}
            >
              {formatTime(currentTime)} / {formatTime(duration)}
            </span>
          </div>
        </div>
      )}
    </div>
  );
}
