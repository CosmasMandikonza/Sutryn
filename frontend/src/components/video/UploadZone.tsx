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
  /**
   * "validation_failed" is distinct from "error":
   * - "error": network/HTTP error — file may not have been saved at all
   * - "validation_failed": file saved to backend but FFprobe rejected it
   *   (asset.status === "failed"). No navigation occurs.
   */
  | { phase: "validation_failed"; asset: VideoAsset; message: string }
  | { phase: "error"; filename: string; message: string; code: string };

interface UploadZoneProps {
  caseId: string;
  onSuccess?: (asset: VideoAsset, streamUrl: string) => void;
  /** Called when the server saved the file for diagnostics but FFprobe rejected it (status === "failed"). Never triggers navigation. */
  onValidationFailed?: (asset: VideoAsset) => void;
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
export function UploadZone({ caseId, onSuccess, onValidationFailed, className }: UploadZoneProps) {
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

      if (result.asset.status === "failed") {
        // Server saved the file but media validation (FFprobe) rejected it.
        // Do NOT show success, do NOT call onSuccess, do NOT navigate.
        setState({
          phase: "validation_failed",
          asset: result.asset,
          message: result.asset.error_message ?? "File saved but could not be validated as playable video.",
        });
        onValidationFailed?.(result.asset);
        return;
      }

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
  const isValidationFailed = state.phase === "validation_failed";
  const isError = state.phase === "error";

  return (
    <div className={clsx("flex flex-col gap-3", className)}>
      <div
        role="button"
        tabIndex={isUploading || isSuccess || isValidationFailed ? -1 : 0}
        aria-label="Drop video file here or click to browse"
        onDragOver={(e) => { e.preventDefault(); setState({ phase: "drag" }); }}
        onDragLeave={() => setState({ phase: "idle" })}
        onDrop={handleDrop}
        onClick={() => !isUploading && !isSuccess && !isValidationFailed && inputRef.current?.click()}
        onKeyDown={(e) => {
          if ((e.key === "Enter" || e.key === " ") && !isUploading && !isSuccess && !isValidationFailed) {
            e.preventDefault();
            inputRef.current?.click();
          }
        }}
        className={clsx(
          "relative flex flex-col items-center justify-center gap-3 rounded-xl border-2 border-dashed",
          "transition-all duration-180 select-none w-full min-w-0",
          "px-4 sm:px-8 py-8 sm:py-10 text-center min-h-[168px]",
          isDrag && "scale-[1.01]",
          isUploading || isSuccess || isValidationFailed ? "cursor-default" : "cursor-pointer hover:border-opacity-80",
        )}
        style={{
          borderColor: isDrag
            ? "var(--color-accent)"
            : (isError || isValidationFailed)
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
                or click to browse — MP4 (H.264) or WebM (VP8/VP9) recommended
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

        {/* Success — only shown when FFprobe confirmed playable */}
        {state.phase === "success" && (
          <div className="flex flex-col items-center gap-2 max-w-full min-w-0">
            <div className="text-2xl" aria-hidden="true">✓</div>
            <p className="text-sm font-medium" style={{ color: "var(--color-success)" }}>
              Media validated &amp; saved
            </p>
            <p className="text-xs truncate max-w-full" style={{ color: "var(--color-ink-muted)" }}>
              {state.asset.original_filename}
            </p>
            <p className="text-xs" style={{ color: "var(--color-ink-muted)", fontFamily: "var(--font-mono)" }}>
              AI indexing not yet started (Issues #6–#7)
            </p>
          </div>
        )}

        {/* Validation failed — file saved but FFprobe rejected it */}
        {state.phase === "validation_failed" && (
          <div className="flex flex-col items-center gap-2 text-center max-w-full min-w-0">
            <div className="text-2xl" aria-hidden="true" style={{ color: "var(--color-error)" }}>✕</div>
            <p className="text-sm font-medium" style={{ color: "var(--color-error)" }}>
              Validation failed
            </p>
            <p className="text-xs truncate max-w-full" style={{ color: "var(--color-ink-muted)" }}>
              {state.asset.original_filename}
            </p>
          </div>
        )}
      </div>

      {/* Validation failed detail + retry */}
      {isValidationFailed && (
        <div
          className="flex items-start justify-between gap-3 rounded-lg px-4 py-3 text-sm"
          style={{ background: "rgba(239,68,68,0.06)", border: "1px solid rgba(239,68,68,0.2)" }}
          role="alert"
          aria-live="assertive"
        >
          <div className="min-w-0 break-words">
            <p className="font-medium" style={{ color: "var(--color-error)" }}>
              File not playable
            </p>
            <p className="mt-0.5 text-xs break-words" style={{ color: "var(--color-ink-secondary)" }}>
              {state.message}
            </p>
            <p className="mt-1 text-xs opacity-70 break-words" style={{ color: "var(--color-ink-muted)", fontFamily: "var(--font-mono)" }}>
              Browser-verified playback: MP4 (H.264/AAC), WebM (VP8/VP9). File saved for diagnostics.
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
            Try again
          </button>
        </div>
      )}

      {/* Network/HTTP error with retry */}
      {isError && (
        <div
          className="flex items-start justify-between gap-3 rounded-lg px-4 py-3 text-sm"
          style={{ background: "rgba(239,68,68,0.06)", border: "1px solid rgba(239,68,68,0.2)" }}
          role="alert"
          aria-live="assertive"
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

      {/* Success: upload another recording */}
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
