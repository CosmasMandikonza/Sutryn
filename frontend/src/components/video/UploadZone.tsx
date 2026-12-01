import { useRef, useState } from "react";
import type { DragEvent, ChangeEvent } from "react";
import { clsx } from "clsx";
import type { VideoAsset, UploadResponse } from "../../lib/types";
import { assetsApi } from "../../lib/api";

const ACCEPTED_TYPES = ["video/mp4", "video/webm", "video/quicktime", "video/x-msvideo"];
const ACCEPTED_EXTENSIONS = ".mp4,.webm,.mov,.avi";

type UploadState =
  | { phase: "idle" }
  | { phase: "drag" }
  | { phase: "validating"; filename: string }
  | { phase: "uploading"; filename: string; progress: number }
  | { phase: "success"; asset: VideoAsset; streamUrl: string }
  | { phase: "error"; filename: string; message: string; code: string };

interface UploadZoneProps {
  caseId: string;
  onSuccess?: (asset: VideoAsset, streamUrl: string) => void;
  className?: string;
}

/**
 * Upload zone — custom-built upload component.
 *
 * Design reference: docs/design/COMPONENT_SELECTION_AND_SCREEN_BLUEPRINT.md
 * The Component Blueprint identifies Cult UI Halo Dropzone as the target
 * component for the upload surface. This implementation fulfils the same
 * UX behaviour (drag-drop, type validation, real XHR progress, retry, error
 * states) as a native Vite-compatible component while the Cult UI integration
 * is evaluated under the design workstream (Issue #13).
 *
 * When the Cult UI Halo Dropzone integration is confirmed, this component
 * will be replaced or wrapped accordingly.
 */
export function UploadZone({ caseId, onSuccess, className }: UploadZoneProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [state, setState] = useState<UploadState>({ phase: "idle" });

  function validateFile(file: File): string | null {
    if (!ACCEPTED_TYPES.includes(file.type)) {
      return `File type "${file.type || "unknown"}" is not supported. Use MP4, WebM, MOV, or AVI.`;
    }
    return null;
  }

  async function processFile(file: File) {
    const validationError = validateFile(file);
    if (validationError) {
      setState({ phase: "error", filename: file.name, message: validationError, code: "UNSUPPORTED_MEDIA_TYPE" });
      return;
    }

    setState({ phase: "uploading", filename: file.name, progress: 0 });

    try {
      const result: UploadResponse = await assetsApi.upload(caseId, file, (pct) => {
        setState((s) => s.phase === "uploading" ? { ...s, progress: pct } : s);
      });
      setState({ phase: "success", asset: result.asset, streamUrl: result.stream_url });
      onSuccess?.(result.asset, result.stream_url);
    } catch (err: unknown) {
      const e = err as { message?: string; code?: string };
      setState({
        phase: "error",
        filename: file.name,
        message: e.message ?? "Upload failed",
        code: e.code ?? "UPLOAD_ERROR",
      });
    }
  }

  function handleDrop(e: DragEvent<HTMLDivElement>) {
    e.preventDefault();
    setState({ phase: "idle" });
    const file = e.dataTransfer.files[0];
    if (file) processFile(file);
  }

  function handleChange(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (file) processFile(file);
    // Reset so the same file can be re-selected after an error
    e.target.value = "";
  }

  function reset() {
    setState({ phase: "idle" });
  }

  const isDrag = state.phase === "drag";
  const isUploading = state.phase === "uploading";
  const isSuccess = state.phase === "success";
  const isError = state.phase === "error";

  return (
    <div className={clsx("flex flex-col gap-3", className)}>
      <div
        role="button"
        tabIndex={isUploading || isSuccess ? -1 : 0}
        aria-label="Drop video file here or click to browse"
        onDragOver={(e) => { e.preventDefault(); setState({ phase: "drag" }); }}
        onDragLeave={() => setState({ phase: "idle" })}
        onDrop={handleDrop}
        onClick={() => !isUploading && !isSuccess && inputRef.current?.click()}
        onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") inputRef.current?.click(); }}
        className={clsx(
          "relative flex flex-col items-center justify-center gap-3 rounded-xl border-2 border-dashed",
          "transition-all duration-180 cursor-pointer select-none",
          "px-8 py-10 text-center min-h-[180px]",
          isDrag && "scale-[1.01]",
          isUploading || isSuccess ? "cursor-default" : "hover:border-opacity-80",
        )}
        style={{
          borderColor: isDrag
            ? "var(--color-accent)"
            : isError
              ? "var(--color-error)"
              : isSuccess
                ? "var(--color-success)"
                : "var(--color-divider)",
          background: isDrag
            ? "rgba(59,130,246,0.04)"
            : "var(--color-surface)",
        }}
      >
        <input
          ref={inputRef}
          type="file"
          accept={ACCEPTED_EXTENSIONS}
          className="sr-only"
          onChange={handleChange}
          aria-hidden="true"
        />

        {/* Idle / drag state */}
        {(state.phase === "idle" || state.phase === "drag") && (
          <>
            <div
              className="text-3xl"
              aria-hidden="true"
              style={{ color: isDrag ? "var(--color-accent)" : "var(--color-ink-muted)" }}
            >
              {isDrag ? "⬇" : "↑"}
            </div>
            <div>
              <p className="text-sm font-medium" style={{ color: "var(--color-ink)" }}>
                {isDrag ? "Release to upload" : "Drop surgical recording here"}
              </p>
              <p className="text-xs mt-1" style={{ color: "var(--color-ink-muted)" }}>
                or click to browse — MP4, WebM, MOV, AVI
              </p>
            </div>
          </>
        )}

        {/* Validating */}
        {state.phase === "validating" && (
          <p className="text-sm" style={{ color: "var(--color-ink-secondary)" }}>
            Validating {state.filename}…
          </p>
        )}

        {/* Uploading */}
        {state.phase === "uploading" && (
          <div className="w-full flex flex-col items-center gap-3">
            <p className="text-sm font-medium truncate max-w-full" style={{ color: "var(--color-ink)" }}>
              {state.filename}
            </p>
            <div className="w-full h-1.5 rounded-full overflow-hidden" style={{ background: "var(--color-divider)" }}>
              <div
                className="h-full rounded-full transition-all duration-200"
                style={{
                  width: `${state.progress}%`,
                  background: "var(--color-accent)",
                }}
              />
            </div>
            <p
              className="text-xs tabular-nums"
              style={{ color: "var(--color-ink-muted)", fontFamily: "var(--font-mono)" }}
            >
              {state.progress}%
            </p>
          </div>
        )}

        {/* Success */}
        {state.phase === "success" && (
          <div className="flex flex-col items-center gap-2">
            <div className="text-2xl" aria-hidden="true">✓</div>
            <p className="text-sm font-medium" style={{ color: "var(--color-success)" }}>
              Uploaded successfully
            </p>
            <p className="text-xs truncate max-w-full" style={{ color: "var(--color-ink-muted)" }}>
              {state.asset.original_filename}
            </p>
          </div>
        )}
      </div>

      {/* Error message with retry */}
      {isError && (
        <div
          className="flex items-start justify-between gap-3 rounded-lg px-4 py-3 text-sm"
          style={{ background: "rgba(239,68,68,0.06)", border: "1px solid rgba(239,68,68,0.2)" }}
          role="alert"
        >
          <div>
            <p className="font-medium" style={{ color: "var(--color-error)" }}>
              Upload failed
            </p>
            <p className="mt-0.5 text-xs" style={{ color: "var(--color-ink-secondary)" }}>
              {state.message}
            </p>
          </div>
          <button
            onClick={reset}
            className="text-xs px-2 py-1 rounded shrink-0"
            style={{
              background: "var(--color-divider)",
              color: "var(--color-ink)",
              border: "none",
              cursor: "pointer",
            }}
          >
            Retry
          </button>
        </div>
      )}

      {/* Success: upload another */}
      {isSuccess && (
        <button
          onClick={reset}
          className="text-xs px-3 py-1.5 rounded self-start"
          style={{
            background: "var(--color-divider)",
            color: "var(--color-ink-secondary)",
            border: "none",
            cursor: "pointer",
          }}
        >
          Upload another recording
        </button>
      )}
    </div>
  );
}
