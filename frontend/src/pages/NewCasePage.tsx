import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { ArrowLeft } from "lucide-react";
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
    if (caseId) {
      setTimeout(() => navigate(`/cases/${caseId}`), 800);
    }
  }

  return (
    <div className="max-w-xl mx-auto px-4 sm:px-6 py-8 sm:py-10">
      <button
        type="button"
        onClick={() => navigate("/cases")}
        className="inline-flex items-center gap-1.5 text-[13px] mb-6 bg-transparent border-0 p-0 cursor-pointer transition-colors hover:text-[#EDF5F8]"
        style={{ color: "var(--rad-ink-muted)" }}
      >
        <ArrowLeft size={14} />
        <span>Back to Cases</span>
      </button>

      <h1
        className="m-0 mb-1"
        style={{
          color: "var(--rad-ink)",
          fontFamily: "var(--font-display)",
          fontSize: "2.25rem",
          fontWeight: 400,
        }}
      >
        New Case
      </h1>
      <p className="text-sm mb-7 m-0" style={{ color: "var(--rad-ink-secondary)" }}>
        Create a case and upload a permissioned simulation or educational video recording.
      </p>

      {/* Step indicators */}
      <div className="flex flex-wrap items-center gap-3 mb-7">
        {(["details", "upload"] as Step[]).map((s, i) => {
          const active = step === s || (s === "details" && step === "upload");
          return (
            <div key={s} className="flex items-center gap-2">
              <div
                className="w-6 h-6 rounded-full flex items-center justify-center text-xs font-semibold tabular-nums"
                style={{
                  background: active ? "var(--rad-accent)" : "var(--rad-surface)",
                  color: active ? "#041015" : "var(--rad-ink-muted)",
                  border: active ? "none" : "1px solid var(--rad-border)",
                  fontFamily: "var(--font-mono)",
                }}
              >
                {i + 1}
              </div>
              <span
                className="text-xs font-medium tracking-wide"
                style={{ color: step === s ? "var(--rad-ink)" : "var(--rad-ink-muted)" }}
              >
                {s === "details" ? "Case Details" : "Upload Recording"}
              </span>
              {i < 1 && (
                <div className="w-6 h-px mx-1" style={{ background: "var(--rad-border)" }} aria-hidden="true" />
              )}
            </div>
          );
        })}
      </div>

      {/* Step 1: Details */}
      {step === "details" && (
        <form
          onSubmit={handleCreateCase}
          className="flex flex-col gap-5 rounded-2xl p-5 sm:p-6"
          style={{ background: "var(--rad-inspector)", border: "1px solid var(--rad-border)" }}
          noValidate
        >
          <div className="flex flex-col gap-1.5">
            <label htmlFor="title" className="text-[13px] font-medium" style={{ color: "var(--rad-ink)" }}>
              Case title <span aria-hidden="true" style={{ color: "#FCA5A5" }}>*</span>
            </label>
            <input
              id="title"
              type="text"
              value={title}
              onChange={(e) => {
                setTitle(e.target.value);
                setTitleError("");
              }}
              placeholder="e.g. Laparoscopic Box-Trainer Session 01"
              required
              autoFocus
              className="rounded-xl px-3.5 py-2.5 text-sm outline-none transition-colors focus:border-[#47AFC1]"
              style={{
                border: `1px solid ${titleError ? "#EF4444" : "var(--rad-border)"}`,
                background: "var(--rad-surface)",
                color: "var(--rad-ink)",
                width: "100%",
              }}
              aria-describedby={titleError ? "title-error" : undefined}
              aria-invalid={!!titleError}
            />
            {titleError && (
              <p id="title-error" className="text-xs m-0" style={{ color: "#FCA5A5" }} role="alert">
                {titleError}
              </p>
            )}
          </div>

          <div className="flex flex-col gap-1.5">
            <label htmlFor="procedure" className="text-[13px] font-medium" style={{ color: "var(--rad-ink)" }}>
              Procedure profile <span className="font-normal" style={{ color: "var(--rad-ink-muted)" }}>(optional)</span>
            </label>
            <input
              id="procedure"
              type="text"
              value={procedureType}
              onChange={(e) => setProcedureType(e.target.value)}
              placeholder="e.g. laparoscopic, thoracic, ophthalmic robotics"
              className="rounded-xl px-3.5 py-2.5 text-sm outline-none transition-colors focus:border-[#47AFC1]"
              style={{
                border: "1px solid var(--rad-border)",
                background: "var(--rad-surface)",
                color: "var(--rad-ink)",
                width: "100%",
              }}
            />
          </div>

          <div className="flex flex-col gap-1.5">
            <label htmlFor="description" className="text-[13px] font-medium" style={{ color: "var(--rad-ink)" }}>
              Notes <span className="font-normal" style={{ color: "var(--rad-ink-muted)" }}>(optional)</span>
            </label>
            <textarea
              id="description"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Simulation context, media source, or objectives…"
              rows={3}
              className="rounded-xl px-3.5 py-2.5 text-sm resize-none outline-none transition-colors focus:border-[#47AFC1]"
              style={{
                border: "1px solid var(--rad-border)",
                background: "var(--rad-surface)",
                color: "var(--rad-ink)",
                width: "100%",
              }}
            />
          </div>

          {saveState === "error" && (
            <p className="text-xs m-0" style={{ color: "#FCA5A5" }} role="alert">
              {saveError}
            </p>
          )}

          <button
            type="submit"
            disabled={saveState === "saving"}
            className="rounded-xl py-2.5 text-sm font-medium cursor-pointer transition-colors hover:bg-[#3A99AA] disabled:opacity-50"
            style={{
              background: "var(--rad-accent)",
              color: "#041015",
              border: "none",
            }}
          >
            {saveState === "saving" ? "Creating case…" : "Continue to Upload"}
          </button>
        </form>
      )}

      {/* Step 2: Upload */}
      {step === "upload" && caseId && (
        <div
          className="flex flex-col gap-4 rounded-2xl p-5 sm:p-6"
          style={{ background: "var(--rad-inspector)", border: "1px solid var(--rad-border)" }}
        >
          <p className="text-sm m-0 leading-relaxed" style={{ color: "var(--rad-ink-secondary)" }}>
            Upload a supported simulation recording. For guaranteed browser playback, use MP4 (H.264 `yuv420p` / AAC) or WebM (VP8/VP9). Never upload real patient data.
          </p>
          <div className="rounded-xl p-2" style={{ background: "#F4F4F5" }}>
            <UploadZone caseId={caseId} onSuccess={handleUploadSuccess} />
          </div>

          <button
            type="button"
            onClick={() => navigate(`/cases/${caseId}`)}
            className="text-xs mt-1 self-start bg-transparent border-0 p-0 cursor-pointer hover:underline"
            style={{ color: "var(--rad-ink-muted)" }}
          >
            Skip upload for now →
          </button>
        </div>
      )}
    </div>
  );
}
