import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { casesApi } from "../lib/api";
import type { VideoAsset } from "../lib/types";
import { UploadZone } from "../components/video/UploadZone";

type Step = "details" | "upload";
type SaveState = "idle" | "saving" | "error";

export function NewCasePage() {
  const navigate = useNavigate();

  const [step, setStep] = useState<Step>("details");
  const [title, setTitle] = useState("");
  const [procedureType, setProcedureType] = useState("");
  const [description, setDescription] = useState("");
  const [titleError, setTitleError] = useState("");
  const [saveState, setSaveState] = useState<SaveState>("idle");
  const [saveError, setSaveError] = useState("");

  // Created case ID — set after step 1 completes
  const [caseId, setCaseId] = useState<string | null>(null);

  async function handleCreateCase(e: React.FormEvent) {
    e.preventDefault();
    if (!title.trim()) {
      setTitleError("Case title is required.");
      return;
    }
    setTitleError("");
    setSaveState("saving");
    try {
      const created = await casesApi.create({
        title: title.trim(),
        procedure_type: procedureType.trim() || undefined,
        description: description.trim() || undefined,
      });
      setCaseId(created.id);
      setStep("upload");
      setSaveState("idle");
    } catch (err: unknown) {
      const e = err as { message?: string };
      setSaveError(e.message ?? "Failed to create case");
      setSaveState("error");
    }
  }

  function handleUploadSuccess(_asset: VideoAsset, _streamUrl: string) {
    // Navigate to the workspace after a brief moment
    if (caseId) {
      setTimeout(() => navigate(`/cases/${caseId}`), 800);
    }
  }

  return (
    <div className="max-w-xl mx-auto px-4 sm:px-6 py-8 sm:py-10">
      {/* Back */}
      <button
        onClick={() => navigate("/cases")}
        className="text-xs mb-6 flex items-center gap-1.5"
        style={{
          background: "none",
          border: "none",
          cursor: "pointer",
          color: "var(--color-ink-muted)",
          fontFamily: "var(--font-mono)",
        }}
      >
        ← Cases
      </button>

      <h1
        className="text-2xl font-semibold mb-1"
        style={{ color: "var(--color-ink)", fontFamily: "var(--font-display)" }}
      >
        New Case
      </h1>
      <p className="text-sm mb-8" style={{ color: "var(--color-ink-muted)" }}>
        Upload a surgical simulation recording to begin.
      </p>

      {/* Step indicators */}
      <div className="flex items-center gap-3 mb-8">
        {(["details", "upload"] as Step[]).map((s, i) => (
          <div key={s} className="flex items-center gap-2">
            <div
              className="w-5 h-5 rounded-full flex items-center justify-center text-xs font-medium"
              style={{
                background: step === s || (s === "details" && step === "upload")
                  ? "var(--color-ink)"
                  : "var(--color-divider)",
                color: step === s || (s === "details" && step === "upload")
                  ? "var(--color-canvas)"
                  : "var(--color-ink-muted)",
                fontFamily: "var(--font-mono)",
              }}
            >
              {i + 1}
            </div>
            <span
              className="text-xs"
              style={{
                color: step === s ? "var(--color-ink)" : "var(--color-ink-muted)",
                fontFamily: "var(--font-mono)",
              }}
            >
              {s === "details" ? "DETAILS" : "RECORDING"}
            </span>
            {i < 1 && (
              <div
                className="w-6 h-px mx-1"
                style={{ background: "var(--color-divider)" }}
                aria-hidden="true"
              />
            )}
          </div>
        ))}
      </div>

      {/* Step 1: Case details */}
      {step === "details" && (
        <form onSubmit={handleCreateCase} className="flex flex-col gap-5" noValidate>
          <div className="flex flex-col gap-1.5">
            <label
              htmlFor="title"
              className="text-xs font-medium"
              style={{ color: "var(--color-ink)", fontFamily: "var(--font-mono)" }}
            >
              CASE TITLE <span aria-hidden="true" style={{ color: "var(--color-error)" }}>*</span>
            </label>
            <input
              id="title"
              type="text"
              value={title}
              onChange={(e) => { setTitle(e.target.value); setTitleError(""); }}
              placeholder="e.g. Appendectomy Simulation A"
              required
              autoFocus
              className="rounded-lg px-4 py-2.5 text-sm"
              style={{
                border: `1px solid ${titleError ? "var(--color-error)" : "var(--color-divider)"}`,
                background: "var(--color-surface)",
                color: "var(--color-ink)",
                outline: "none",
                width: "100%",
              }}
              aria-describedby={titleError ? "title-error" : undefined}
              aria-invalid={!!titleError}
            />
            {titleError && (
              <p id="title-error" className="text-xs" style={{ color: "var(--color-error)" }} role="alert">
                {titleError}
              </p>
            )}
          </div>

          <div className="flex flex-col gap-1.5">
            <label
              htmlFor="procedure"
              className="text-xs font-medium"
              style={{ color: "var(--color-ink)", fontFamily: "var(--font-mono)" }}
            >
              PROCEDURE TYPE <span style={{ color: "var(--color-ink-muted)", fontWeight: "normal" }}>(optional)</span>
            </label>
            <input
              id="procedure"
              type="text"
              value={procedureType}
              onChange={(e) => setProcedureType(e.target.value)}
              placeholder="e.g. laparoscopic, thoracic"
              className="rounded-lg px-4 py-2.5 text-sm"
              style={{
                border: "1px solid var(--color-divider)",
                background: "var(--color-surface)",
                color: "var(--color-ink)",
                outline: "none",
                width: "100%",
              }}
            />
          </div>

          <div className="flex flex-col gap-1.5">
            <label
              htmlFor="description"
              className="text-xs font-medium"
              style={{ color: "var(--color-ink)", fontFamily: "var(--font-mono)" }}
            >
              NOTES <span style={{ color: "var(--color-ink-muted)", fontWeight: "normal" }}>(optional)</span>
            </label>
            <textarea
              id="description"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Any relevant context for this simulation…"
              rows={3}
              className="rounded-lg px-4 py-2.5 text-sm resize-none"
              style={{
                border: "1px solid var(--color-divider)",
                background: "var(--color-surface)",
                color: "var(--color-ink)",
                outline: "none",
                width: "100%",
              }}
            />
          </div>

          {saveState === "error" && (
            <p className="text-xs" style={{ color: "var(--color-error)" }} role="alert">
              {saveError}
            </p>
          )}

          <button
            type="submit"
            disabled={saveState === "saving"}
            className="rounded-lg py-2.5 text-sm font-medium transition-opacity disabled:opacity-50"
            style={{
              background: "var(--color-ink)",
              color: "var(--color-canvas)",
              border: "none",
              cursor: saveState === "saving" ? "not-allowed" : "pointer",
            }}
          >
            {saveState === "saving" ? "Creating…" : "Continue to Upload"}
          </button>
        </form>
      )}

      {/* Step 2: Upload */}
      {step === "upload" && caseId && (
        <div className="flex flex-col gap-4">
          <p className="text-sm" style={{ color: "var(--color-ink-secondary)" }}>
            Upload a supported surgical simulation video. No hardcoded filenames —
            for guaranteed browser playback use MP4 (H.264/AAC) or WebM (VP8/VP9).
            MOV, AVI, HEVC, and AV1 files are validated by FFprobe but depend on browser codec support.
          </p>
          <UploadZone caseId={caseId} onSuccess={handleUploadSuccess} />

          <button
            onClick={() => navigate(`/cases/${caseId}`)}
            className="text-xs mt-2 self-start"
            style={{
              background: "none",
              border: "none",
              cursor: "pointer",
              color: "var(--color-ink-muted)",
              fontFamily: "var(--font-mono)",
            }}
          >
            Skip upload for now →
          </button>
        </div>
      )}
    </div>
  );
}
