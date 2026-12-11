import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  ArrowLeft,
  Camera,
  ChevronDown,
  ChevronRight,
  ChevronUp,
  Film,
  Info,
  Layers,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
  Clock,
  CheckCircle2,
  ClipboardList,
  FileText,
  Upload,
  X,
} from "lucide-react";
import { HaloSegmented } from "../components/ui/halo-segmented";
import { AnatomyStage } from "../components/workspace/AnatomyStage";
import { BriefingDrawer } from "../components/workspace/BriefingDrawer";
import { ReportDrawer } from "../components/workspace/ReportDrawer";
import { VoiceDock } from "../components/workspace/VoiceDock";
import { ReviewCheckpoints } from "../components/workspace/ReviewCheckpoints";
import {
  PrecisionVideoStage,
  type PlaybackTelemetry,
} from "../components/workspace/PrecisionVideoStage";
import { useWorkspaceData } from "../components/workspace/useWorkspaceData";
import { UploadZone } from "../components/video/UploadZone";
import type {
  AnatomyAssetManifest,
  MediaObservation,
  MemoryCitation,
  MemorySearchMode,
} from "../lib/types";

type InspectorTab = "context" | "evidence" | "anatomy" | "review" | "frames" | "media";

interface SelectedMoment {
  key: string;
  assetId: string;
  recordingFilename: string;
  startMs: number;
  endMs: number;
  summary: string;
  modelGenerated: boolean;
  evidenceKind: string | null;
  provider: string;
  uncertaintyNote: string;
  artifactUrl: string | null;
}

function formatShortTime(ms: number): string {
  const totalSec = ms / 1000;
  const m = Math.floor(totalSec / 60);
  const s = (totalSec % 60).toFixed(1).padStart(4, "0");
  return `${m}:${s}`;
}

function formatBytes(bytes: number): string {
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function formatDur(seconds: number | null): string {
  if (seconds === null) return "—";
  const m = Math.floor(seconds / 60);
  const s = Math.floor(seconds % 60);
  return `${m}:${String(s).padStart(2, "0")}`;
}

/**
 * Primary Case Workspace (/cases/:caseId) — Surgical Radiography Direction (Issues #13 & #14).
 *
 * Preserves all Issues #4–#7 engineering functionality:
 * - Real HTML5 byte-range playback, precision source timeline, keyboard scrubbing
 * - Real FFmpeg frame extraction, audio detection, pixel scene-transition markers
 * - Real SQLite FTS5 case-scoped evidence search & cross-recording click-to-seek
 * - Real Cult UI HaloSegmented (@base-ui/react + motion, adapted to Radiography tokens)
 * - Honest AI-offline / unsupported / no-results / validation-failed states
 */
export function WorkspacePage() {
  const { caseId } = useParams<{ caseId: string }>();
  const ws = useWorkspaceData(caseId);

  const [activeTab, setActiveTab] = useState<InspectorTab>("evidence");
  const [diagnosticsOpen, setDiagnosticsOpen] = useState(false);
  const [uploadDrawerOpen, setUploadDrawerOpen] = useState(false);
  const [anatomyManifest, setAnatomyManifest] = useState<AnatomyAssetManifest | null>(null);
  const [anatomyError, setAnatomyError] = useState<string | null>(null);
  const [playheadMs, setPlayheadMs] = useState(0);
  const [contextState, setContextState] = useState<{
    activity: string;
    confidence: string;
    reason: string;
    interval_start_ms: number | null;
    interval_end_ms: number | null;
    supporting_count: number;
    evidence_kinds?: string[];
    qa_fixture_support?: boolean;
    observation?: {
      description: string;
      visibility: string;
      provider: string;
      model?: string | null;
      uncertainty_note?: string | null;
      evidence_kind?: string | null;
    } | null;
  } | null>(null);
  const [capturing, setCapturing] = useState(false);
  const [captureError, setCaptureError] = useState<string | null>(null);
  const [lastCapture, setLastCapture] = useState<{ at_ms: number; image_url: string } | null>(null);
  const [selectedMoment, setSelectedMoment] = useState<SelectedMoment | null>(null);
  const [profileId, setProfileId] = useState("generic_simulation");
  const [playback, setPlayback] = useState<PlaybackTelemetry>({ status: "loading", error: null });
  // Null = auto (expanded normally, auto-collapsed when search results are active)
  const [filmstripManualOpen, setFilmstripManualOpen] = useState<boolean | null>(null);
  const [briefingOpen, setBriefingOpen] = useState(false);
  const [reportOpen, setReportOpen] = useState(false);
  const [playbackCommand, setPlaybackCommand] = useState<{ state: "playing" | "paused"; seq: number } | null>(null);
  const [focusRequest, setFocusRequest] = useState<{ structureId: string; seq: number } | null>(null);

  const playbackStateRef = useRef<PlaybackTelemetry>({ status: "loading", error: null });
  const handlePlaybackChange = useCallback((next: PlaybackTelemetry) => {
    playbackStateRef.current = next;
    setPlayback(next);
  }, []);

  useEffect(() => {
    if (activeTab !== "anatomy" || anatomyManifest || anatomyError) return;
    let cancelled = false;
    fetch("/anatomy/manifest.json")
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
      .then((m: AnatomyAssetManifest) => {
        if (!cancelled) setAnatomyManifest(m);
      })
      .catch((err: Error) => {
        if (!cancelled) setAnatomyError(err.message || "Failed to load anatomy manifest");
      });
    return () => {
      cancelled = true;
    };
  }, [activeTab, anatomyManifest, anatomyError]);

  const mediaOk = ws.activeAsset?.media_status === "validated";
  const hasPlaybackError = playback.status === "error" && playback.error !== null;
  const aiOnline = ws.latestJob?.ai_inference_status === "completed";
  const indexedCount = ws.memoryStatus?.indexed_document_count ?? 0;
  // Contract §3 defect fix: AI citations must reflect ONLY model-generated
  // observations, never the total indexed event count (which includes
  // deterministic FFmpeg scene/audio events).

  const hasActiveSearch = ws.searchResult !== null;
  const filmstripExpanded = filmstripManualOpen !== null ? filmstripManualOpen : !hasActiveSearch;

  // Strictly distinguish server-side file validation from browser playback
  // state. Concise truthful intelligence status — media validation alone
  // never implies AI readiness; details live in the diagnostics popover.
  const jobRunning = ws.latestJob?.status === "queued" || ws.latestJob?.status === "running";
  const conciseStatus = !ws.activeAsset
    ? "No recording selected"
    : !mediaOk
      ? "Media validation failed"
      : hasPlaybackError
        ? "Playback error · Details"
        : jobRunning
          ? "Analyzing"
          : aiOnline
            ? "Ready"
            : ws.latestJob?.status === "failed"
              ? "Analysis failed"
              : ws.latestJob?.status === "partial" || ws.latestJob?.coverage_status === "partial"
                ? "Limited analysis"
                : "AI unavailable";

  // Explicit DB-persisted source provenance (never inferred from filename)
  const hasExplicitProvenance = !!(
    ws.activeAsset?.source_attribution ||
    ws.activeAsset?.source_license ||
    ws.activeAsset?.source_notes
  );

  // Resume-review persistence: remember this case as most-recent and the
  // playhead position (local browser storage only — never server data).
  const resumePlayheadRef = useRef(0);
  useEffect(() => {
    resumePlayheadRef.current = playheadMs;
  }, [playheadMs]);
  useEffect(() => {
    if (!caseId) return;
    const t = window.setInterval(() => {
      try {
        window.localStorage.setItem("sutryn.recentCaseId", caseId);
        const positions = JSON.parse(window.localStorage.getItem("sutryn.recentPositions") ?? "{}");
        positions[caseId] = Math.round(resumePlayheadRef.current / 1000);
        window.localStorage.setItem("sutryn.recentPositions", JSON.stringify(positions));
      } catch {
        /* storage unavailable — resume review simply won't persist */
      }
    }, 3000);
    return () => window.clearInterval(t);
  }, [caseId]);

  // Fetch procedural context at playhead (bounded, stale-guarded)
  useEffect(() => {
    if (!caseId || !ws.activeAsset || ws.activeAsset.status === "failed") return;
    const aid = ws.activeAsset.id;
    let cancelled = false;
    const controller = new AbortController();
    const timer = setTimeout(() => {
      fetch(`/api/cases/${caseId}/assets/${aid}/context?at_ms=${Math.round(playheadMs)}`, {
        signal: controller.signal,
      })
        .then((r) => (r.ok ? r.json() : null))
        .then((data) => { if (!cancelled && data) setContextState(data); })
        .catch(() => {});
    }, 300);
    return () => { cancelled = true; clearTimeout(timer); controller.abort(); };
  }, [caseId, ws.activeAsset?.id, playheadMs]);

  // Capture with FROZEN identity: the asset/timestamp requested by the tool
  // are the ones persisted - never the playhead at confirmation time.
  const captureAt = useCallback(
    async (assetId: string, atMs: number): Promise<{ id: string; at_ms: number; asset_id: string }> => {
      setCapturing(true);
      setCaptureError(null);
      try {
        const res = await fetch(`/api/cases/${caseId}/captures`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ asset_id: assetId, at_ms: Math.round(atMs), note: `Captured at ${formatShortTime(atMs)} during review` }),
        });
        if (!res.ok) {
          const body = await res.json().catch(() => ({}));
          throw new Error(body?.detail?.message ?? `HTTP ${res.status}`);
        }
        const data = await res.json();
        setLastCapture({ at_ms: data.at_ms, image_url: data.image_url });
        return data;
      } finally {
        setCapturing(false);
      }
    },
    [caseId],
  );

  const handleCaptureFrame = useCallback(async () => {
    const currentAsset = ws.activeAsset;
    if (!currentAsset || currentAsset.status !== "ready") return;
    try {
      await captureAt(currentAsset.id, Math.round(playheadMs));
    } catch (err: unknown) {
      setCaptureError((err as Error).message ?? "Capture failed");
    }
  }, [ws.activeAsset, playheadMs, captureAt]);

  // ---------------------------------------------------------------------------
  // Tool ACK plumbing (Issue #8 SS5 / PR #30 review): a tool action is only
  // "applied" when the ACTUAL player/anatomy state confirms the effect -
  // never because the server dispatched it.
  // ---------------------------------------------------------------------------
  const seekAckRef = useRef<((actualMs: number) => void) | null>(null);
  const anatomySelectionRef = useRef<string | null>(null);

  const handleStageSeeked = useCallback((actualMs: number) => {
    const resolve = seekAckRef.current;
    if (resolve) {
      seekAckRef.current = null;
      resolve(actualMs);
    }
  }, []);

  const handleAnatomySelection = useCallback((structureId: string | null) => {
    anatomySelectionRef.current = structureId;
  }, []);

  function withTimeout<T>(promise: Promise<T>, ms: number, message: string): Promise<T> {
    return Promise.race([
      promise,
      new Promise<T>((_, reject) => window.setTimeout(() => reject(new Error(message)), ms)),
    ]);
  }

  function waitForSeeked(): Promise<number> {
    return new Promise<number>((resolve) => {
      seekAckRef.current = resolve;
    });
  }

  function waitForPlayback(): Promise<PlaybackTelemetry> {
    return new Promise<PlaybackTelemetry>((resolve) => {
      const started = Date.now();
      const initial = playbackStateRef.current.status;
      const timer = window.setInterval(() => {
        const now = playbackStateRef.current;
        const changed = now.status !== initial || now.error !== null;
        if (changed || Date.now() - started > 4000) {
          window.clearInterval(timer);
          resolve(now);
        }
      }, 120);
    });
  }

  type ToolApplyResult = { ok: boolean; actual?: Record<string, unknown>; error?: string };

  const handleToolClientAction = useCallback(
    async (action: { action: string } & Record<string, unknown>): Promise<ToolApplyResult> => {
      switch (action.action) {
        case "set_playback": {
          const state = action.state === "playing" ? "playing" : "paused";
          setPlaybackCommand((prev) => ({ state: state as "playing" | "paused", seq: (prev?.seq ?? 0) + 1 }));
          try {
            const actual = await withTimeout(waitForPlayback(), 4500, "No playback state change observed");
            if (actual.error) {
              return { ok: false, error: `Playback rejected: ${actual.error.headline} - ${actual.error.detail}` };
            }
            return { ok: true, actual: { playback_status: actual.status } };
          } catch (e) {
            return { ok: false, error: (e as Error).message };
          }
        }
        case "seek":
        case "seek_and_select": {
          const targetAsset = typeof action.asset_id === "string" ? action.asset_id : ws.activeAsset?.id;
          const atMs = typeof action.at_ms === "number" ? action.at_ms : typeof action.start_ms === "number" ? action.start_ms : undefined;
          if (!targetAsset || atMs === undefined) {
            return { ok: false, error: "Missing target recording or timestamp" };
          }
          if (!ws.assets.some((a) => a.id === targetAsset)) {
            return { ok: false, error: "Target recording is not part of this case" };
          }
          ws.selectCitation(targetAsset, atMs);
          try {
            const actualMs = await withTimeout(waitForSeeked(), 4500, "Player did not confirm the seek");
            if (Math.abs(actualMs - atMs) > 700) {
              return { ok: false, actual: { requested_ms: atMs, actual_ms: actualMs }, error: `Player applied ${actualMs}ms instead of ${atMs}ms` };
            }
            return { ok: true, actual: { asset_id: targetAsset, requested_ms: atMs, actual_ms: actualMs } };
          } catch (e) {
            return { ok: false, error: (e as Error).message };
          }
        }
        case "open_anatomy": {
          setActiveTab("anatomy");
          return { ok: true, actual: { inspector_tab: "anatomy" } };
        }
        case "focus_structure": {
          const structureId = typeof action.structure_id === "string" ? action.structure_id : "";
          if (!structureId) return { ok: false, error: "structure_id required" };
          if (!anatomyManifest) return { ok: false, error: "Anatomy manifest not loaded" };
          setActiveTab("anatomy");
          anatomySelectionRef.current = null;
          setFocusRequest((prev) => ({ structureId, seq: (prev?.seq ?? 0) + 1 }));
          // The stage validates against actually-loaded geometry and reports
          // the real selection via handleAnatomySelection.
          await new Promise((r) => window.setTimeout(r, 400));
          if (anatomySelectionRef.current === structureId) {
            return { ok: true, actual: { focused_structure: structureId } };
          }
          return {
            ok: false,
            actual: { focused_structure: anatomySelectionRef.current },
            error: `Structure "${structureId}" is not present in the loaded anatomy geometry`,
          };
        }
        case "capture_source_frame": {
          const assetId = typeof action.asset_id === "string" ? action.asset_id : ws.activeAsset?.id;
          const atMs = typeof action.at_ms === "number" ? action.at_ms : Math.round(playheadMs);
          if (!assetId) return { ok: false, error: "No target recording selected" };
          try {
            const record = await captureAt(assetId, atMs);
            const identityHolds = record.asset_id === assetId && record.at_ms === Math.round(atMs);
            if (!identityHolds) {
              return { ok: false, actual: record, error: "Persisted capture identity does not match the request" };
            }
            return { ok: true, actual: { capture_id: record.id, asset_id: record.asset_id, at_ms: record.at_ms } };
          } catch (e) {
            return { ok: false, error: (e as Error).message };
          }
        }
        case "open_report": {
          setReportOpen(true);
          return { ok: true, actual: { report_drawer: "opened" } };
        }
        default:
          return { ok: false, error: `No verified application path for action "${action.action}"` };
      }
    },
    [ws.assets, ws.activeAsset?.id, ws.selectCitation, playheadMs, captureAt, anatomyManifest],
  );

  if (ws.loadState === "loading") {
    return (
      <div
        className="min-h-screen flex items-center justify-center"
        style={{ background: "var(--rad-canvas)", color: "var(--rad-ink-muted)" }}
        aria-live="polite"
        aria-busy="true"
      >
        <span className="text-sm">Loading surgical workspace…</span>
      </div>
    );
  }

  if (ws.loadState === "not_found") {
    return (
      <div
        className="min-h-screen flex flex-col items-center justify-center gap-3 px-6 text-center"
        style={{ background: "var(--rad-canvas)", color: "var(--rad-ink)" }}
      >
        <p className="text-base font-medium">Case not found</p>
        <p className="text-sm" style={{ color: "var(--rad-ink-secondary)" }}>
          This case ID does not exist or has been deleted.
        </p>
        <Link
          to="/cases"
          className="text-sm underline"
          style={{ color: "var(--rad-accent-text)" }}
        >
          Return to Cases
        </Link>
      </div>
    );
  }

  if (ws.loadState === "error" || !ws.caseData) {
    return (
      <div
        className="min-h-screen flex flex-col items-center justify-center gap-3 px-6 text-center"
        style={{ background: "var(--rad-canvas)", color: "var(--rad-ink)" }}
      >
        <p className="text-base font-medium" style={{ color: "#FCA5A5" }}>
          Unable to load case
        </p>
        <p className="text-sm" style={{ color: "var(--rad-ink-secondary)" }}>
          {ws.loadError}
        </p>
        <button
          type="button"
          onClick={ws.reloadCase}
          className="px-4 py-2 rounded-lg text-sm font-medium cursor-pointer"
          style={{
            background: "var(--rad-surface-elevated)",
            color: "var(--rad-ink)",
            border: "1px solid var(--rad-border-strong)",
          }}
        >
          Retry
        </button>
      </div>
    );
  }

  function handleSearchSubmit(e: React.FormEvent) {
    e.preventDefault();
    ws.runSearch();
  }

  function handleClearSearch() {
    ws.setSearchQuery("");
    ws.setSelectedCitationKey(null);
    setSelectedMoment(null);
    // Reset to browse detected moments cleanly
    setFilmstripManualOpen(null);
    ws.reloadCase();
  }

  function handleCitationSelect(hit: MemoryCitation, idx: number) {
    const key = `${hit.source_asset_id}-${hit.start_ms}-${idx}`;
    ws.setSelectedCitationKey(key);
    setSelectedMoment({
      key,
      assetId: hit.source_asset_id,
      recordingFilename: hit.recording_filename ?? ws.activeAsset?.original_filename ?? "Recording",
      startMs: hit.start_ms,
      endMs: hit.end_ms,
      summary: hit.excerpt_text,
      modelGenerated: hit.model_generated,
      evidenceKind: hit.evidence_kind ?? null,
      provider: hit.provider,
      uncertaintyNote:
        hit.uncertainty_note ??
        (hit.model_generated
          ? "Model-generated observation. Verify directly against the original video before drawing any clinical conclusion."
          : "Pixel-level visual change detected by FFmpeg — does not confirm surgical phase or clinical event."),
      artifactUrl: hit.artifact_url,
    });
    ws.selectCitation(hit.source_asset_id, hit.start_ms);
  }

  function handleSceneSelect(sc: MediaObservation) {
    const key = `scene-${sc.id}`;
    ws.setSelectedCitationKey(key);
    setSelectedMoment({
      key,
      assetId: sc.asset_id,
      recordingFilename: ws.activeAsset?.original_filename ?? "Recording",
      startMs: sc.source_media_time_ms,
      endMs: sc.end_media_time_ms,
      summary: sc.summary,
      modelGenerated: false,
      evidenceKind: sc.evidence_kind ?? "deterministic",
      provider: sc.provider,
      uncertaintyNote:
        "Deterministic FFmpeg visual shift only — does not identify anatomical structures, surgical phase, or clinical status.",
      artifactUrl: sc.artifact_url,
    });
    ws.seekToMs(sc.source_media_time_ms);
  }

  return (
    <div
      className="min-h-screen md:h-screen flex flex-col md:overflow-hidden"
      style={{ background: "var(--rad-canvas)", color: "var(--rad-ink)", fontFamily: "var(--font-ui)" }}
    >
      {/* Authored Surgical Radiography Header */}
      <header
        className="flex items-center justify-between gap-3 px-4 md:px-5 h-12 md:h-[52px] shrink-0 border-b"
        style={{ background: "var(--rad-header)", borderColor: "var(--rad-border)" }}
      >
        <div className="flex items-center gap-2.5 min-w-0">
          <Link
            to="/cases"
            aria-label="Back to Cases"
            className="inline-flex items-center gap-1.5 text-[13px] font-medium shrink-0 no-underline transition-colors hover:text-[#EDF5F8] outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1] rounded px-1 py-0.5"
            style={{ color: "var(--rad-ink-secondary)" }}
          >
            <ArrowLeft size={15} />
            <span className="hidden sm:inline">Cases</span>
          </Link>

          <span className="opacity-30 select-none" style={{ color: "var(--rad-ink-muted)" }}>/</span>

          <h1
            className="truncate m-0 leading-tight font-semibold"
            style={{
              color: "var(--rad-ink)",
              fontSize: "16px",
              letterSpacing: "-0.015em",
            }}
          >
            {ws.caseData.title}
          </h1>

          {ws.caseData.procedure_type && (
            <span
              className="hidden sm:inline-flex items-center text-xs font-medium px-2.5 py-0.5 rounded-full shrink-0"
              style={{
                background: "var(--rad-accent-soft)",
                color: "var(--rad-accent-text)",
              }}
            >
              {ws.caseData.procedure_type}
            </span>
          )}
        </div>

        {/* Concise Truthful Status + Expandable Diagnostics + Simulation Indicator */}
        <div className="flex items-center gap-2 shrink-0">
          <button
            type="button"
            onClick={() => setBriefingOpen(true)}
            aria-haspopup="dialog"
            className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium cursor-pointer transition-colors hover:bg-[#152B37] outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
            style={{ background: "var(--rad-surface)", border: "1px solid var(--rad-border)", color: "var(--rad-ink-secondary)" }}
          >
            <ClipboardList size={13} style={{ color: "var(--rad-accent-text)" }} />
            <span className="hidden sm:inline">Briefing</span>
          </button>
          <button
            type="button"
            onClick={() => setReportOpen(true)}
            aria-haspopup="dialog"
            className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium cursor-pointer transition-colors hover:bg-[#152B37] outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
            style={{ background: "var(--rad-surface)", border: "1px solid var(--rad-border)", color: "var(--rad-ink-secondary)" }}
          >
            <FileText size={13} style={{ color: "var(--rad-accent-text)" }} />
            <span className="hidden sm:inline">Report</span>
          </button>
          <button
            type="button"
            onClick={() => setDiagnosticsOpen((v) => !v)}
            aria-expanded={diagnosticsOpen}
            aria-controls="workspace-diagnostics-bar"
            className="hidden md:inline-flex items-center gap-2 px-3 py-1 rounded-full text-xs font-medium cursor-pointer transition-colors hover:bg-[#152B37] outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
            style={{
              background: hasPlaybackError ? "rgba(239, 68, 68, 0.14)" : "var(--rad-surface)",
              border: hasPlaybackError
                ? "1px solid rgba(239, 68, 68, 0.45)"
                : "1px solid var(--rad-border)",
              color: hasPlaybackError ? "#FCA5A5" : "var(--rad-ink-secondary)",
            }}
          >
            <span
              className="w-1.5 h-1.5 rounded-full shrink-0"
              style={{ background: mediaOk && !hasPlaybackError ? "var(--rad-accent)" : "#EF4444" }}
            />
            <span>{conciseStatus}</span>
            {diagnosticsOpen ? <ChevronDown size={13} /> : <ChevronRight size={13} />}
          </button>

          <span
            className="hidden md:inline text-[11px] font-medium px-2 py-0.5 rounded shrink-0"
            style={{
              background: "rgba(127, 161, 176, 0.14)",
              color: "var(--rad-ink-secondary)",
            }}
            title="For research, education and evaluation. Do not upload identifiable patient data."
          >
            Research use
          </span>
        </div>
      </header>

      {/* VoiceDock — typed tool execution against the allowlisted registry (Issue #11).
          The Gemini voice adapter is offline in this environment; typed commands hit
          the identical server tool path. */}
      <VoiceDock
        caseId={caseId ?? ""}
        assetId={ws.activeAsset?.id ?? null}
        playheadMs={playheadMs}
        onClientAction={handleToolClientAction}
        onOpenReport={() => setReportOpen(true)}
      />

      {/* Expandable Technical Diagnostics Disclosure (hidden by default — zero debug clutter) */}
      {diagnosticsOpen && (
        <div
          id="workspace-diagnostics-bar"
          className="px-4 md:px-5 py-3 border-b text-[13px] flex flex-wrap items-center justify-between gap-x-6 gap-y-2 shrink-0"
          style={{
            background: "#091319",
            borderColor: "var(--rad-border)",
            color: "var(--rad-ink-secondary)",
          }}
        >
          <div className="flex flex-wrap gap-x-6 gap-y-1.5">
            <span>
              <strong style={{ color: "var(--rad-ink)" }}>File Validation (FFprobe):</strong>{" "}
              {ws.activeAsset?.media_status ?? "none"}
              {ws.activeAsset ? (
                <span className="ml-1 tabular-nums" style={{ fontFamily: "var(--font-mono)", fontSize: "12px" }}>
                  ({formatBytes(ws.activeAsset.size_bytes)})
                </span>
              ) : null}
            </span>
            <span>
              <strong style={{ color: "var(--rad-ink)" }}>Browser Playback:</strong>{" "}
              <span style={{ color: hasPlaybackError ? "#FCA5A5" : "var(--rad-ink-secondary)" }}>
                {hasPlaybackError
                  ? `${playback.error?.headline ?? "Error"}${playback.error?.code ? ` (code ${playback.error.code})` : ""}`
                  : playback.status}
              </span>
            </span>
            <span>
              <strong style={{ color: "var(--rad-ink)" }}>Index:</strong>{" "}
              {ws.memoryStatus?.provider ?? "sqlite_fts5_local"} (
              {ws.memoryStatus?.deterministic_events_count ?? 0} visual/audio ·{" "}
              {ws.memoryStatus?.ai_observations_count ?? 0} AI)
            </span>
            <span>
              <strong style={{ color: "var(--rad-ink)" }}>AI Inference:</strong>{" "}
              {ws.latestJob?.ai_inference_status ?? "not_configured"}
              {!aiOnline ? " (GEMINI_API_KEY unset — no clinical findings generated)" : ""}
            </span>
            <span>
              <strong style={{ color: "var(--rad-ink)" }}>Audio:</strong>{" "}
              {ws.latestJob?.transcript_status === "no_audio"
                ? "No audio stream"
                : ws.latestJob?.audio_extracted
                  ? "16 kHz WAV extracted (STT offline)"
                  : "Not extracted"}
            </span>
          </div>
          <button
            type="button"
            onClick={() => setDiagnosticsOpen(false)}
            className="text-xs font-medium underline cursor-pointer bg-transparent border-0 p-0"
            style={{ color: "var(--rad-accent-text)" }}
          >
            Hide diagnostics
          </button>
        </div>
      )}

      {/* Main Two-Region Composition:
          Desktop (~65% left imaging stage + timeline, ~35% right evidence inspector)
          Mobile (full-width playable video + timeline directly above tabbed Evidence/Frames/Media) */}
      <div className="flex flex-col md:flex-row flex-1 md:overflow-hidden min-h-0">
        {/* LEFT (~65%): Dominant Video Stage + Precision Timeline + Compact Auto-Collapsing Filmstrip */}
        <section
          className="flex flex-col md:flex-[1.85] min-w-0 md:overflow-y-auto px-3.5 py-3.5 md:px-6 md:py-5 gap-3"
          style={{ background: "var(--rad-canvas)" }}
          aria-label="Primary surgical video player"
        >
          {ws.activeAsset ? (
            <>
              {ws.activeAsset.status === "failed" ? (
                <div
                  className="rounded-xl p-6 text-center flex flex-col gap-2"
                  style={{
                    background: "rgba(239, 68, 68, 0.08)",
                    border: "1px solid rgba(239, 68, 68, 0.30)",
                  }}
                  role="alert"
                >
                  <p className="text-sm font-semibold" style={{ color: "#FCA5A5" }}>
                    Recording failed media validation and cannot be played
                  </p>
                  <p className="text-sm" style={{ color: "var(--rad-ink-secondary)" }}>
                    {ws.activeAsset.error_message ?? "FFprobe rejected this file."}
                  </p>
                </div>
              ) : (
                <PrecisionVideoStage
                  src={ws.activeAsset.stream_url}
                  title={ws.activeAsset.original_filename}
                  durationHintSeconds={ws.activeAsset.duration_seconds}
                  seekTarget={ws.seekTarget}
                  playbackCommand={playbackCommand}
                  frameObservations={ws.frameObservations}
                  sceneObservations={ws.sceneObservations}
                  onSeekMs={ws.seekToMs}
                  onSelectScene={handleSceneSelect}
                  onTimeChange={setPlayheadMs}
                  onPlaybackChange={handlePlaybackChange}
                  onSeekedMs={handleStageSeeked}
                />
              )}

              {/* Compact Under-Stage Context Row */}
              <div className="flex flex-wrap items-center justify-between gap-2 px-0.5">
                <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1 min-w-0">
                  <span
                    className="text-[13px] font-medium truncate"
                    style={{ color: "var(--rad-ink)" }}
                  >
                    {ws.activeAsset.original_filename}
                  </span>
                  <span
                    className="text-xs shrink-0 tabular-nums"
                    style={{ color: "var(--rad-ink-muted)", fontFamily: "var(--font-mono)" }}
                  >
                    {formatDur(ws.activeAsset.duration_seconds)} · {formatBytes(ws.activeAsset.size_bytes)}
                  </span>
                  {hasExplicitProvenance && ws.activeAsset && (
                    <span
                      className="text-xs px-2 py-0.5 rounded-full"
                      style={{
                        background: "rgba(127, 161, 176, 0.14)",
                        color: "var(--rad-ink-secondary)",
                      }}
                    >
                      {[
                        ws.activeAsset.source_attribution,
                        ws.activeAsset.source_license,
                        ws.activeAsset.license_review_status === "pending_review"
                          ? "license review pending"
                          : null,
                      ]
                        .filter(Boolean)
                        .join(" · ")}
                    </span>
                  )}
                </div>

                <div className="flex items-center gap-2 shrink-0">
                  {/* Mobile Diagnostics Toggle */}
                  <button
                    type="button"
                    onClick={() => setDiagnosticsOpen((v) => !v)}
                    aria-expanded={diagnosticsOpen}
                    className="md:hidden inline-flex items-center gap-1.5 text-xs px-2.5 py-1 rounded-full cursor-pointer"
                    style={{
                      background: hasPlaybackError ? "rgba(239, 68, 68, 0.14)" : "var(--rad-surface)",
                      border: hasPlaybackError
                        ? "1px solid rgba(239, 68, 68, 0.45)"
                        : "1px solid var(--rad-border)",
                      color: hasPlaybackError ? "#FCA5A5" : "var(--rad-ink-secondary)",
                    }}
                  >
                    <span
                      className="w-1.5 h-1.5 rounded-full"
                      style={{ background: mediaOk && !hasPlaybackError ? "var(--rad-accent)" : "#EF4444" }}
                    />
                    <span>
                      {hasPlaybackError ? "Playback error · Details" : aiOnline ? "AI ready" : "AI offline · Details"}
                    </span>
                  </button>

                  {ws.activeAsset.status !== "failed" && (
                    <div className="flex items-center gap-2 flex-wrap">
                      {/* Source frame capture (Issue #10) */}
                      <button
                        type="button"
                        disabled={capturing}
                        onClick={handleCaptureFrame}
                        aria-label="Capture source frame at playhead"
                        className="inline-flex items-center gap-1 text-xs font-medium px-2.5 py-1 rounded-lg cursor-pointer transition-colors hover:bg-[#152B37] disabled:opacity-40 outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
                        style={{
                          background: "transparent",
                          color: "var(--rad-ink-secondary)",
                          border: "1px solid var(--rad-border)",
                        }}
                      >
                        <Camera size={12} style={{ color: "var(--rad-accent-text)" }} />
                        <span>{capturing ? "…" : "Capture"}</span>
                      </button>
                      {captureError && (
                        <span className="text-xs" style={{ color: "#FCA5A5" }}>{captureError}</span>
                      )}
                      {lastCapture && !captureError && (
                        <span className="text-xs" style={{ color: "var(--rad-accent-text)" }}>
                          ✓ {formatShortTime(lastCapture.at_ms)} saved
                        </span>
                      )}
                      {/* Explicit procedure-profile selection (contract corr. 1) */}
                      <select
                        value={profileId}
                        onChange={(e) => setProfileId(e.target.value)}
                        aria-label="Procedure profile for temporal analysis"
                        className="text-xs px-2 py-1.5 rounded-lg outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
                        style={{
                          background: "var(--rad-surface)",
                          color: "var(--rad-ink-secondary)",
                          border: "1px solid var(--rad-border)",
                        }}
                      >
                        <option value="generic_simulation">Profile: Generic</option>
                        <option value="peg_transfer">Profile: Peg transfer</option>
                        <option value="suture_and_knot">Profile: Suture &amp; knot</option>
                      </select>

                      <button
                        type="button"
                        disabled={ws.processing}
                        onClick={() => ws.triggerProcessing({ mode: "frames" })}
                        className="inline-flex items-center gap-1.5 text-xs font-medium px-3 py-1.5 rounded-lg cursor-pointer transition-colors hover:bg-[#152B37] disabled:opacity-45"
                        style={{
                          background: "var(--rad-surface-elevated)",
                          color: "var(--rad-ink)",
                          border: "1px solid var(--rad-border-strong)",
                        }}
                      >
                        <RefreshCw size={12} className={ws.processing ? "animate-spin" : ""} />
                        <span>Extract frames</span>
                      </button>

                      <button
                        type="button"
                        disabled={ws.processing}
                        onClick={() =>
                          ws.triggerProcessing({ mode: "temporal", profile_id: profileId })
                        }
                        className="inline-flex items-center gap-1.5 text-xs font-medium px-3 py-1.5 rounded-lg cursor-pointer transition-colors hover:bg-[#3A99AA] disabled:opacity-45"
                        style={{
                          background: "var(--rad-accent)",
                          color: "#041015",
                          border: "none",
                        }}
                      >
                        <Search size={12} className={ws.processing ? "animate-spin" : ""} />
                        <span>{ws.processing ? "Analyzing…" : "Analyze timeline"}</span>
                      </button>
                    </div>
                  )}
                </div>
              </div>

              {/* Refined Compact Desktop Keyframe Filmstrip (auto-collapses during search, toggleable anytime) */}
              {ws.frameObservations.length > 0 && (
                <div
                  className="hidden md:flex flex-col gap-2 rounded-xl px-3.5 py-2.5"
                  style={{
                    background: "var(--rad-inspector)",
                    border: "1px solid var(--rad-border)",
                  }}
                >
                  <div className="flex items-center justify-between gap-2">
                    <button
                      type="button"
                      onClick={() => setFilmstripManualOpen((prev) => !(prev ?? !hasActiveSearch))}
                      aria-expanded={filmstripExpanded}
                      className="inline-flex items-center gap-1.5 text-xs font-medium cursor-pointer bg-transparent border-0 p-0 hover:text-[#EDF5F8] outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1] rounded"
                      style={{ color: "var(--rad-ink-secondary)" }}
                    >
                      {filmstripExpanded ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
                      <span>Source keyframes ({ws.frameObservations.length})</span>
                      {!filmstripExpanded && hasActiveSearch && (
                        <span className="text-xs font-normal" style={{ color: "var(--rad-ink-muted)" }}>
                          — collapsed during search
                        </span>
                      )}
                    </button>

                    <span className="text-xs" style={{ color: "var(--rad-ink-muted)" }}>
                      Click any frame to seek
                    </span>
                  </div>

                  {filmstripExpanded && (
                    <div className="grid grid-cols-6 gap-2">
                      {ws.frameObservations.slice(0, 6).map((f) => {
                        const isNearPlayhead = Math.abs(playheadMs - f.source_media_time_ms) < 1200;
                        return (
                          <button
                            key={f.id}
                            type="button"
                            onClick={() => ws.seekToMs(f.source_media_time_ms)}
                            aria-label={`Seek to keyframe at ${formatShortTime(f.source_media_time_ms)}`}
                            aria-pressed={isNearPlayhead}
                            className="group relative rounded-lg overflow-hidden text-left cursor-pointer p-0 transition-all duration-150 hover:border-[#88D9E6] outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
                            style={{
                              background: "#050A0E",
                              border: isNearPlayhead
                                ? "1.5px solid var(--rad-accent-text)"
                                : "1px solid var(--rad-border)",
                            }}
                          >
                            {f.artifact_url && (
                              <img
                                src={f.artifact_url}
                                alt={`Keyframe at ${formatShortTime(f.source_media_time_ms)}`}
                                className="w-full h-14 object-cover block"
                                loading="lazy"
                              />
                            )}
                            <span
                              className="absolute bottom-1 right-1 px-1.5 py-0.5 rounded text-[10px] tabular-nums"
                              style={{
                                background: "rgba(4, 8, 12, 0.85)",
                                color: isNearPlayhead ? "var(--rad-accent-text)" : "var(--rad-ink)",
                                fontFamily: "var(--font-mono)",
                              }}
                            >
                              {formatShortTime(f.source_media_time_ms)}
                            </span>
                          </button>
                        );
                      })}
                    </div>
                  )}
                </div>
              )}
            </>
          ) : (
            <div className="flex-1 flex flex-col items-center justify-center py-16 text-center gap-2">
              <p className="text-sm font-medium" style={{ color: "var(--rad-ink)" }}>
                No recording selected
              </p>
              <p className="text-sm" style={{ color: "var(--rad-ink-muted)" }}>
                Open Media to upload or select a simulation recording.
              </p>
            </div>
          )}
        </section>

        {/* RIGHT (~35% desktop) / BELOW STAGE (mobile): Integrated Evidence & Search Inspector */}
        <aside
          className="flex flex-col md:flex-1 md:min-w-[350px] md:max-w-[470px] border-t md:border-t-0 md:border-l md:overflow-hidden min-h-0"
          style={{ background: "var(--rad-inspector)", borderColor: "var(--rad-border)" }}
          aria-label="Evidence and case inspector"
        >
          {/* Real Cult UI HaloSegmented Control */}
          <div
            className="px-4 pt-3.5 pb-3 border-b shrink-0"
            style={{ borderColor: "var(--rad-border)" }}
          >
            <HaloSegmented
              value={activeTab}
              onValueChange={(v) => setActiveTab(v as InspectorTab)}
              ariaLabel="Inspector view"
              items={[
                {
                  value: "context",
                  label: (
                    <span className="inline-flex items-center gap-1.5">
                      <Clock size={13} />
                      <span className="hidden sm:inline">Context</span>
                    </span>
                  ),
                },
                {
                  value: "evidence",
                  label: (
                    <span className="inline-flex items-center gap-1.5">
                      <Search size={13} />
                      <span className="hidden sm:inline">Evidence</span>
                    </span>
                  ),
                },
                {
                  value: "anatomy",
                  label: (
                    <span className="inline-flex items-center gap-1.5">
                      <ShieldCheck size={13} />
                      <span className="hidden xl:inline">Anatomy</span>
                    </span>
                  ),
                },
                {
                  value: "review",
                  label: (
                    <span className="inline-flex items-center gap-1.5">
                      <CheckCircle2 size={13} />
                      <span className="hidden xl:inline">Review</span>
                    </span>
                  ),
                },
                {
                  value: "frames",
                  label: (
                    <span className="inline-flex items-center gap-1.5">
                      <Layers size={13} />
                      <span className="hidden sm:inline">Frames</span>
                    </span>
                  ),
                },
                {
                  value: "media",
                  label: (
                    <span className="inline-flex items-center gap-1.5">
                      <Film size={13} />
                      <span className="hidden sm:inline">Media</span>
                    </span>
                  ),
                },
              ]}
            />
          </div>

          {/* Inspector Scroll Body */}
          <div className="flex-1 md:overflow-y-auto px-4 py-4 flex flex-col gap-4 min-h-0">
            {/* TAB 0: PROCEDURAL CONTEXT (Issue #8) */}
            {activeTab === "context" && ws.activeAsset && (
              <div className="flex flex-col gap-3">
                {contextState ? (
                  <div className="rounded-xl p-4 flex flex-col gap-3" style={{ background: "var(--rad-surface-elevated)", border: "1px solid var(--rad-border-strong)" }}>
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-sm font-semibold" style={{ color: "var(--rad-accent-text)", fontFamily: "var(--font-mono)" }}>
                        {formatShortTime(playheadMs)}
                      </span>
                      <span className="text-xs font-medium px-2.5 py-0.5 rounded-full" style={{
                        background: contextState.confidence === "derived" ? "var(--rad-accent-soft)" : "rgba(127,161,176,0.14)",
                        color: contextState.confidence === "derived" ? "var(--rad-accent-text)" : "var(--rad-ink-secondary)",
                      }}>
                        {contextState.activity}
                      </span>
                    </div>
                    <p className="text-[13px] leading-relaxed m-0" style={{ color: "var(--rad-ink-secondary)" }}>
                      {contextState.reason}
                    </p>
                    {contextState.supporting_count > 0 && (
                      <div className="flex flex-col gap-1.5">
                        <div className="text-xs" style={{ color: "var(--rad-ink-muted)" }}>
                          {contextState.supporting_count} supporting observation{contextState.supporting_count === 1 ? "" : "s"}
                        </div>
                        {contextState.evidence_kinds && contextState.evidence_kinds.length > 0 && (
                          <div className="flex flex-wrap gap-1.5">
                            {Array.from(new Set(contextState.evidence_kinds)).map((k) => (
                              <span
                                key={k}
                                className="text-[11px] font-medium px-2 py-0.5 rounded-full"
                                style={{
                                  background:
                                    k === "qa_fixture"
                                      ? "rgba(239, 169, 68, 0.16)"
                                      : k === "live_model"
                                        ? "var(--rad-accent-soft)"
                                        : "rgba(127, 161, 176, 0.16)",
                                  color:
                                    k === "qa_fixture"
                                      ? "#FBD38D"
                                      : k === "live_model"
                                        ? "var(--rad-accent-text)"
                                        : "var(--rad-ink-secondary)",
                                }}
                                title={
                                  k === "qa_fixture"
                                    ? "Local test-double output — NOT AI evidence"
                                    : k === "live_model"
                                      ? "Produced by a configured live provider call"
                                      : k === "deterministic"
                                        ? "Local FFmpeg pixel/audio analysis"
                                        : "Reviewer-entered"
                                }
                              >
                                {k === "qa_fixture"
                                  ? "QA FIXTURE — not AI evidence"
                                  : k === "live_model"
                                    ? "Live model observation"
                                    : k === "deterministic"
                                      ? "Deterministic pixel/audio event"
                                      : "Human"}
                              </span>
                            ))}
                          </div>
                        )}
                        {contextState.observation?.uncertainty_note && (
                          <div className="text-[11px] leading-relaxed" style={{ color: "var(--rad-ink-muted)" }}>
                            {contextState.observation.uncertainty_note}
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                ) : (
                  <div className="rounded-xl px-4 py-4 text-sm" style={{ background: "var(--rad-surface)", border: "1px solid var(--rad-border)", color: "var(--rad-ink-muted)" }}>
                    {ws.latestJob?.mode === "temporal"
                      ? "No validated context state at this playhead position."
                      : "Run temporal analysis to generate procedural context."}
                  </div>
                )}
                {ws.latestJob && (
                  <div className="text-xs px-1 tabular-nums" style={{ color: "var(--rad-ink-muted)", fontFamily: "var(--font-mono)" }}>
                    Coverage: {ws.latestJob.coverage_status} · {ws.latestJob.windows_completed}/{ws.latestJob.windows_total} windows
                  </div>
                )}
                {ws.latestJob?.ai_inference_status === "not_configured" && (
                  <p className="m-0 text-[13px] flex items-start gap-2" style={{ color: "var(--rad-ink-muted)" }}>
                    <Info size={13} className="shrink-0 mt-0.5" style={{ color: "var(--rad-accent)" }} />
                    AI visual inference is offline. Context shows deterministic visual shifts only.
                  </p>
                )}
              </div>
            )}
            {activeTab === "context" && !ws.activeAsset && (
              <p className="text-sm m-0" style={{ color: "var(--rad-ink-muted)" }}>
                Select a recording to view procedural context.
              </p>
            )}

            {/* TAB 1: EVIDENCE & CASE SEARCH */}
            {activeTab === "evidence" && (
              <>
                <form onSubmit={handleSearchSubmit} className="flex flex-col gap-2.5">
                  <div
                    className="flex items-center gap-2 rounded-xl px-3 py-2 transition-colors focus-within:border-[#47AFC1]"
                    style={{
                      background: "var(--rad-surface)",
                      border: "1px solid var(--rad-border)",
                    }}
                  >
                    <Search size={15} style={{ color: "var(--rad-ink-muted)" }} className="shrink-0" />
                    <input
                      type="search"
                      value={ws.searchQuery}
                      onChange={(e) => ws.setSearchQuery(e.target.value)}
                      placeholder="Search moments in this case…"
                      aria-label="Search evidence in this case"
                      className="flex-1 min-w-0 bg-transparent border-0 outline-none text-sm"
                      style={{ color: "var(--rad-ink)" }}
                    />
                    {ws.searchQuery && (
                      <button
                        type="button"
                        onClick={handleClearSearch}
                        aria-label="Clear search"
                        className="p-1 rounded cursor-pointer bg-transparent border-0 hover:text-[#EDF5F8]"
                        style={{ color: "var(--rad-ink-muted)" }}
                      >
                        <X size={14} />
                      </button>
                    )}
                    <button
                      type="submit"
                      disabled={ws.searching || !ws.searchQuery.trim()}
                      className="px-3 py-1 rounded-lg text-xs font-medium shrink-0 cursor-pointer transition-colors hover:bg-[#1C3F50] outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1] disabled:opacity-40"
                      style={{
                        background: "var(--rad-surface-elevated)",
                        color: "var(--rad-ink)",
                        border: "1px solid var(--rad-border-strong)",
                      }}
                    >
                      {ws.searching ? "Searching…" : "Search"}
                    </button>
                  </div>

                  {/* Modality Filter + Indexed Count */}
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-1" role="group" aria-label="Search modality">
                      {(
                        [
                          { id: "multimodal", label: "All" },
                          { id: "visual", label: "Visual" },
                          { id: "spoken", label: "Audio" },
                        ] as { id: MemorySearchMode; label: string }[]
                      ).map((m) => {
                        const active = ws.searchMode === m.id;
                        return (
                          <button
                            key={m.id}
                            type="button"
                            onClick={() => ws.setSearchMode(m.id)}
                            aria-pressed={active}
                            className="text-xs px-2.5 py-1 rounded-md cursor-pointer transition-colors hover:text-[#EDF5F8] outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
                            style={{
                              background: active ? "var(--rad-accent-soft)" : "transparent",
                              color: active ? "var(--rad-accent-text)" : "var(--rad-ink-muted)",
                              border: active ? "1px solid var(--rad-border-strong)" : "1px solid transparent",
                              fontWeight: active ? 500 : 400,
                            }}
                          >
                            {m.label}
                          </button>
                        );
                      })}
                    </div>

                    <span className="text-xs" style={{ color: "var(--rad-ink-muted)" }}>
                      {indexedCount} indexed event{indexedCount === 1 ? "" : "s"}
                    </span>
                  </div>
                </form>

                {/* Quiet, honest status note (no loud amber debug banner) */}
                {!aiOnline && (
                  <p
                    className="m-0 flex items-start gap-2 text-[13px] leading-snug"
                    style={{ color: "var(--rad-ink-muted)" }}
                  >
                    <Info size={14} className="shrink-0 mt-0.5" style={{ color: "var(--rad-accent)" }} />
                    <span>
                      AI visual inference is offline — searching deterministic visual shifts and audio records only.
                    </span>
                  </p>
                )}

                {ws.searchError && (
                  <div
                    className="text-sm px-3.5 py-2.5 rounded-xl"
                    style={{
                      color: "#FCA5A5",
                      background: "rgba(239, 68, 68, 0.10)",
                      border: "1px solid rgba(239, 68, 68, 0.25)",
                    }}
                    role="alert"
                  >
                    {ws.searchError}
                  </div>
                )}

                {/* STRENGTHENED EVIDENCE HIERARCHY: Selected Source Moment Detail Card */}
                {selectedMoment && (
                  <div
                    className="rounded-xl p-4 flex flex-col gap-3"
                    style={{
                      background: "var(--rad-surface-elevated)",
                      border: "1px solid var(--rad-border-strong)",
                    }}
                    aria-label="Selected source moment"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <span
                          className="text-sm font-semibold tabular-nums"
                          style={{ color: "var(--rad-accent-text)", fontFamily: "var(--font-mono)" }}
                        >
                          {formatShortTime(selectedMoment.startMs)}
                        </span>
                        <span
                          className="text-xs tabular-nums"
                          style={{ color: "var(--rad-ink-muted)", fontFamily: "var(--font-mono)" }}
                        >
                          ({selectedMoment.startMs}ms)
                        </span>
                      </div>
                      <span
                        className="text-xs font-medium px-2.5 py-0.5 rounded-full"
                        style={{
                          background:
                            selectedMoment.evidenceKind === "qa_fixture"
                              ? "rgba(239, 169, 68, 0.16)"
                              : selectedMoment.evidenceKind === "deterministic"
                                ? "rgba(127, 161, 176, 0.16)"
                                : selectedMoment.modelGenerated
                                  ? "var(--rad-accent-soft)"
                                  : "rgba(127, 161, 176, 0.16)",
                          color:
                            selectedMoment.evidenceKind === "qa_fixture"
                              ? "#FBD38D"
                              : selectedMoment.evidenceKind === "deterministic"
                                ? "var(--rad-ink-secondary)"
                                : selectedMoment.modelGenerated
                                  ? "var(--rad-accent-text)"
                                  : "var(--rad-ink-secondary)",
                        }}
                      >
                        {selectedMoment.evidenceKind === "qa_fixture"
                          ? "QA FIXTURE — not AI evidence"
                          : selectedMoment.evidenceKind === "deterministic"
                            ? "Pixel transition"
                            : selectedMoment.modelGenerated
                              ? `AI · ${selectedMoment.provider}`
                              : "Pixel transition"}
                      </span>
                    </div>

                    <p className="text-sm leading-relaxed m-0" style={{ color: "var(--rad-ink)" }}>
                      {selectedMoment.summary}
                    </p>

                    <div
                      className="pt-2.5 border-t flex flex-col gap-1.5 text-[13px]"
                      style={{ borderColor: "var(--rad-border)" }}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span style={{ color: "var(--rad-ink-muted)" }}>Source</span>
                        <span className="truncate font-medium" style={{ color: "var(--rad-ink-secondary)" }}>
                          {selectedMoment.recordingFilename}
                        </span>
                      </div>
                      <div className="flex items-start gap-2 pt-0.5" style={{ color: "var(--rad-ink-muted)" }}>
                        <ShieldAlert size={14} className="shrink-0 mt-0.5" />
                        <span className="leading-snug">{selectedMoment.uncertaintyNote}</span>
                      </div>
                    </div>
                  </div>
                )}

                {/* Search Results OR Detected Moments Feed */}
                {ws.searchResult ? (
                  ws.searchResult.status !== "ok" ? (
                    <div
                      className="rounded-xl px-4 py-5 flex flex-col gap-1.5"
                      style={{
                        background: "var(--rad-surface)",
                        border: "1px solid var(--rad-border)",
                      }}
                      role="status"
                    >
                      <p className="text-sm font-medium m-0" style={{ color: "var(--rad-ink)" }}>
                        {ws.searchResult.status === "no_evidence_found"
                          ? "No matching moments found"
                          : ws.searchResult.status === "not_indexed"
                            ? "Case not yet indexed"
                            : "Search unavailable"}
                      </p>
                      <p className="text-[13px] leading-relaxed m-0" style={{ color: "var(--rad-ink-secondary)" }}>
                        {ws.searchResult.message}
                      </p>
                    </div>
                  ) : (
                    <div className="flex flex-col gap-2.5">
                      <div className="flex items-center justify-between text-xs" style={{ color: "var(--rad-ink-muted)" }}>
                        <span>
                          {ws.searchResult.hits.length} matching citation{ws.searchResult.hits.length === 1 ? "" : "s"}
                        </span>
                        <span>Relevance ≠ clinical truth</span>
                      </div>

                      <div className="flex flex-col gap-2.5">
                        {ws.searchResult.hits.map((hit, idx) => {
                          const key = `${hit.source_asset_id}-${hit.start_ms}-${idx}`;
                          const isSelected = ws.selectedCitationKey === key;
                          return (
                            <button
                              key={key}
                              type="button"
                              onClick={() => handleCitationSelect(hit, idx)}
                              aria-label={`Jump to ${formatShortTime(hit.start_ms)} in ${hit.recording_filename ?? "recording"}`}
                              aria-pressed={isSelected}
                              className="flex flex-col gap-2 text-left w-full rounded-xl p-3.5 cursor-pointer transition-colors duration-150 hover:bg-[#152B37] outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
                              style={{
                                background: isSelected ? "var(--rad-surface-elevated)" : "var(--rad-surface)",
                                border: `1px solid ${isSelected ? "var(--rad-accent)" : "var(--rad-border)"}`,
                                borderLeft: `3px solid ${isSelected ? "var(--rad-accent-text)" : "var(--rad-accent)"}`,
                              }}
                            >
                              <div className="flex items-center justify-between gap-2 w-full">
                                <span
                                  className="text-[13px] font-semibold tabular-nums"
                                  style={{ color: "var(--rad-accent-text)", fontFamily: "var(--font-mono)" }}
                                >
                                  {formatShortTime(hit.start_ms)} →
                                </span>
                                <span
                                  className="text-xs font-medium px-2 py-0.5 rounded-full"
                                  style={{
                                    background: hit.model_generated
                                      ? "var(--rad-accent-soft)"
                                      : "rgba(127, 161, 176, 0.14)",
                                    color: hit.model_generated
                                      ? "var(--rad-accent-text)"
                                      : "var(--rad-ink-secondary)",
                                  }}
                                >
                                  {hit.model_generated ? `AI · ${hit.provider}` : "Pixel transition"}
                                </span>
                              </div>

                              <div className="flex gap-3 items-start">
                                {hit.artifact_url && (
                                  <img
                                    src={hit.artifact_url}
                                    alt={`Source frame at ${formatShortTime(hit.start_ms)}`}
                                    className="w-24 aspect-video object-cover rounded-md shrink-0 block"
                                    style={{ border: "1px solid var(--rad-border)" }}
                                  />
                                )}
                                <div className="min-w-0 flex-1 flex flex-col gap-1">
                                  <p className="text-sm leading-snug m-0" style={{ color: "var(--rad-ink)" }}>
                                    {hit.excerpt_text}
                                  </p>
                                  {hit.recording_filename && (
                                    <span
                                      className="text-xs truncate"
                                      style={{ color: "var(--rad-ink-muted)" }}
                                    >
                                      {hit.recording_filename}
                                    </span>
                                  )}
                                </div>
                              </div>
                            </button>
                          );
                        })}
                      </div>
                    </div>
                  )
                ) : (
                  <div className="flex flex-col gap-2.5">
                    <div className="flex items-center justify-between text-xs" style={{ color: "var(--rad-ink-muted)" }}>
                      <span>Detected visual shifts in this recording</span>
                      <span>Click to seek</span>
                    </div>

                    {ws.sceneObservations.length > 0 ? (
                      <div className="flex flex-col gap-2.5">
                        {ws.sceneObservations.map((sc) => {
                          const isSelected = selectedMoment?.key === `scene-${sc.id}`;
                          return (
                            <button
                              key={sc.id}
                              type="button"
                              onClick={() => handleSceneSelect(sc)}
                              aria-pressed={isSelected}
                              className="flex items-start gap-3 text-left w-full rounded-xl p-3 cursor-pointer transition-colors duration-150 hover:bg-[#152B37] outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
                              style={{
                                background: isSelected ? "var(--rad-surface-elevated)" : "var(--rad-surface)",
                                border: `1px solid ${isSelected ? "var(--rad-accent)" : "var(--rad-border)"}`,
                              }}
                            >
                              {sc.artifact_url && (
                                <img
                                  src={sc.artifact_url}
                                  alt={`Visual shift at ${formatShortTime(sc.source_media_time_ms)}`}
                                  className="w-22 aspect-video object-cover rounded-md shrink-0 block"
                                  style={{ border: "1px solid var(--rad-border)" }}
                                />
                              )}
                              <div className="min-w-0 flex-1">
                                <div className="flex items-center justify-between gap-2">
                                  <span
                                    className="text-[13px] font-semibold tabular-nums"
                                    style={{ color: "var(--rad-accent-text)", fontFamily: "var(--font-mono)" }}
                                  >
                                    {formatShortTime(sc.source_media_time_ms)}
                                  </span>
                                  <span className="text-xs" style={{ color: "var(--rad-ink-muted)" }}>
                                    Pixel shift
                                  </span>
                                </div>
                                <p className="text-[13px] leading-snug mt-1 m-0 line-clamp-2" style={{ color: "var(--rad-ink-secondary)" }}>
                                  {sc.summary}
                                </p>
                              </div>
                            </button>
                          );
                        })}
                      </div>
                    ) : (
                      <p className="text-sm leading-relaxed m-0" style={{ color: "var(--rad-ink-secondary)" }}>
                        No visual transitions detected yet in this recording. Run frame extraction in Media or search across indexed case events above.
                      </p>
                    )}
                  </div>
                )}
              </>
            )}


            {/* TAB: REVIEW (Issues #10/#12) */}
            {activeTab === "review" && (
              <div className="flex flex-col gap-3">
                <div className="flex items-center justify-between">
                  <span className="text-[13px] font-medium" style={{ color: "var(--rad-ink-secondary)" }}>
                    Educator-defined review checkpoints
                  </span>
                  <button
                    type="button"
                    onClick={() => {
                      fetch(`/api/cases/${caseId}/checkpoints/generate`, { method: "POST" })
                        .then((r) => r.json())
                        .then(() => ws.reloadCase());
                    }}
                    className="text-xs font-medium cursor-pointer bg-transparent border-0 p-0 hover:underline"
                    style={{ color: "var(--rad-accent-text)" }}
                  >
                    Generate from analysis
                  </button>
                </div>
                <ReviewCheckpoints
                  caseId={caseId!}
                  onSelectCitation={ws.selectCitation}
                  playheadMs={playheadMs}
                  activeAssetId={ws.activeAsset?.id ?? null}
                />
              </div>
            )}

            {/* TAB 2: SOURCE-TIMED FRAMES */}
            {activeTab === "frames" && (
              <div className="flex flex-col gap-3">
                <div className="flex items-center justify-between">
                  <span className="text-[13px] font-medium" style={{ color: "var(--rad-ink-secondary)" }}>
                    {ws.frameObservations.length} sampled frames (0.5 fps)
                  </span>
                  {ws.activeAsset && ws.activeAsset.status !== "failed" && (
                    <button
                      type="button"
                      disabled={ws.processing}
                      onClick={() => ws.triggerProcessing({ forceReprocess: true })}
                      className="inline-flex items-center gap-1.5 text-xs font-medium cursor-pointer bg-transparent border-0 p-0 hover:underline outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1] rounded"
                      style={{ color: "var(--rad-accent-text)" }}
                    >
                      <RefreshCw size={12} className={ws.processing ? "animate-spin" : ""} />
                      <span>{ws.processing ? "Extracting…" : "Re-extract"}</span>
                    </button>
                  )}
                </div>

                {ws.frameObservations.length === 0 ? (
                  <p className="text-sm m-0" style={{ color: "var(--rad-ink-secondary)" }}>
                    No keyframes extracted yet for this recording.
                  </p>
                ) : (
                  <div className="grid grid-cols-2 gap-2.5">
                    {ws.frameObservations.map((f) => {
                      const isNear = Math.abs(playheadMs - f.source_media_time_ms) < 1200;
                      return (
                        <button
                          key={f.id}
                          type="button"
                          onClick={() => ws.seekToMs(f.source_media_time_ms)}
                          aria-label={`Seek video to ${formatShortTime(f.source_media_time_ms)}`}
                          aria-pressed={isNear}
                          className="rounded-xl overflow-hidden text-left cursor-pointer p-0 transition-colors hover:border-[#88D9E6] outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
                          style={{
                            background: "var(--rad-surface)",
                            border: `1px solid ${isNear ? "var(--rad-accent-text)" : "var(--rad-border)"}`,
                          }}
                        >
                          {f.artifact_url && (
                            <img
                              src={f.artifact_url}
                              alt={`Frame at ${formatShortTime(f.source_media_time_ms)}`}
                              className="w-full aspect-video object-cover block"
                              loading="lazy"
                            />
                          )}
                          <div className="px-2.5 py-2 flex items-center justify-between">
                            <span
                              className="text-xs font-medium tabular-nums"
                              style={{
                                color: isNear ? "var(--rad-accent-text)" : "var(--rad-ink)",
                                fontFamily: "var(--font-mono)",
                              }}
                            >
                              {formatShortTime(f.source_media_time_ms)}
                            </span>
                            <span
                              className="text-[11px] tabular-nums"
                              style={{ color: "var(--rad-ink-muted)", fontFamily: "var(--font-mono)" }}
                            >
                              {f.source_media_time_ms}ms
                            </span>
                          </div>
                        </button>
                      );
                    })}
                  </div>
                )}
              </div>
            )}

            {/* TAB 3: RECORDINGS, SELECTED SOURCE SUMMARY & UPLOAD */}
            {activeTab === "media" && (
              <div className="flex flex-col gap-4">
                {/* Recordings List */}
                <div className="flex flex-col gap-2.5">
                  <div className="flex items-center justify-between">
                    <span className="text-[13px] font-medium" style={{ color: "var(--rad-ink-secondary)" }}>
                      Case recordings ({ws.assets.length})
                    </span>
                    <button
                      type="button"
                      onClick={() => setUploadDrawerOpen((v) => !v)}
                      aria-expanded={uploadDrawerOpen}
                      className="inline-flex items-center gap-1.5 text-xs font-medium px-3 py-1.5 rounded-lg cursor-pointer transition-colors hover:bg-[#1C3F50] outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
                      style={{
                        background: "var(--rad-accent-soft)",
                        color: "var(--rad-accent-text)",
                        border: "1px solid var(--rad-border-strong)",
                      }}
                    >
                      <Upload size={12} />
                      <span>{uploadDrawerOpen ? "Hide upload" : "Add recording"}</span>
                    </button>
                  </div>

                  <div className="flex flex-col gap-2">
                    {ws.assets.map((asset) => {
                      const isActive = ws.activeAsset?.id === asset.id;
                      return (
                        <button
                          key={asset.id}
                          type="button"
                          onClick={() => {
                            ws.setActiveAsset(asset);
                            setSelectedMoment(null);
                          }}
                          aria-pressed={isActive}
                          className="flex items-center justify-between gap-3 text-left w-full rounded-xl px-3.5 py-3 cursor-pointer transition-colors hover:bg-[#152B37] outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
                          style={{
                            background: isActive ? "var(--rad-surface-elevated)" : "var(--rad-surface)",
                            border: `1px solid ${isActive ? "var(--rad-accent)" : "var(--rad-border)"}`,
                          }}
                        >
                          <div className="min-w-0 flex-1">
                            <p className="text-sm font-medium truncate m-0" style={{ color: "var(--rad-ink)" }}>
                              {asset.original_filename}
                            </p>
                            <p className="text-xs mt-0.5 m-0" style={{ color: "var(--rad-ink-muted)" }}>
                              {asset.media_status === "validated" ? "File validated" : "Validation failed"} ·{" "}
                              {asset.analysis_status === "indexed"
                                ? "AI indexed"
                                : asset.analysis_status === "preprocessed_no_ai"
                                  ? "Preprocessed (AI offline)"
                                  : "Not processed"}
                            </p>
                          </div>
                          <span
                            className="text-xs tabular-nums shrink-0"
                            style={{ color: "var(--rad-ink-secondary)", fontFamily: "var(--font-mono)" }}
                          >
                            {formatDur(asset.duration_seconds)}
                          </span>
                        </button>
                      );
                    })}
                  </div>
                </div>

                {/* Selected Recording Real Metadata & Actions (purposeful density, zero invented stats) */}
                {ws.activeAsset && (
                  <div
                    className="rounded-xl p-3.5 flex flex-col gap-3"
                    style={{
                      background: "var(--rad-surface)",
                      border: "1px solid var(--rad-border)",
                    }}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-medium" style={{ color: "var(--rad-ink-secondary)" }}>
                        Active recording details
                      </span>
                      {ws.activeAsset.status !== "failed" && (
                        <button
                          type="button"
                          disabled={ws.processing}
                          onClick={() => ws.triggerProcessing({ forceReprocess: true })}
                          className="inline-flex items-center gap-1.5 text-xs font-medium cursor-pointer bg-transparent border-0 p-0 hover:underline disabled:opacity-45"
                          style={{ color: "var(--rad-accent-text)" }}
                        >
                          <RefreshCw size={12} className={ws.processing ? "animate-spin" : ""} />
                          <span>{ws.processing ? "Processing…" : "Re-extract frames"}</span>
                        </button>
                      )}
                    </div>

                    <dl className="grid grid-cols-2 gap-x-4 gap-y-2 m-0 text-[13px]">
                      <div>
                        <dt className="text-xs" style={{ color: "var(--rad-ink-muted)" }}>Format</dt>
                        <dd className="m-0 font-medium" style={{ color: "var(--rad-ink)" }}>
                          {ws.activeAsset.mime_type}
                        </dd>
                      </div>
                      <div>
                        <dt className="text-xs" style={{ color: "var(--rad-ink-muted)" }}>Size &amp; Duration</dt>
                        <dd className="m-0 tabular-nums" style={{ color: "var(--rad-ink)", fontFamily: "var(--font-mono)", fontSize: "12px" }}>
                          {formatBytes(ws.activeAsset.size_bytes)} · {formatDur(ws.activeAsset.duration_seconds)}
                        </dd>
                      </div>
                      <div>
                        <dt className="text-xs" style={{ color: "var(--rad-ink-muted)" }}>Extracted Data</dt>
                        <dd className="m-0" style={{ color: "var(--rad-ink-secondary)" }}>
                          {ws.frameObservations.length} frames · {ws.sceneObservations.length} visual shifts
                        </dd>
                      </div>
                      <div>
                        <dt className="text-xs" style={{ color: "var(--rad-ink-muted)" }}>Browser Playback</dt>
                        <dd className="m-0" style={{ color: hasPlaybackError ? "#FCA5A5" : "var(--rad-accent-text)" }}>
                          {hasPlaybackError ? "Error (see stage)" : playback.status === "playing" ? "Playing" : "Ready"}
                        </dd>
                      </div>
                    </dl>

                    {hasExplicitProvenance && ws.activeAsset && (
                      <div
                        className="text-xs leading-relaxed pt-2.5 border-t flex flex-col gap-1"
                        style={{ borderColor: "var(--rad-border)", color: "var(--rad-ink-muted)" }}
                      >
                        {ws.activeAsset.source_notes && (
                          <p className="m-0" style={{ color: "var(--rad-ink-secondary)" }}>
                            {ws.activeAsset.source_notes}
                          </p>
                        )}
                        <p className="m-0">
                          {[
                            ws.activeAsset.source_attribution ? `Attribution: ${ws.activeAsset.source_attribution}` : null,
                            ws.activeAsset.source_license ? `License: ${ws.activeAsset.source_license}` : null,
                            ws.activeAsset.license_review_status === "pending_review"
                              ? "License review pending"
                              : ws.activeAsset.license_review_status === "verified"
                                ? "License verified"
                                : null,
                          ]
                            .filter(Boolean)
                            .join(" · ")}
                        </p>
                        {ws.activeAsset.source_url && (
                          <a
                            href={ws.activeAsset.source_url}
                            target="_blank"
                            rel="noreferrer"
                            className="underline break-all"
                            style={{ color: "var(--rad-accent-text)" }}
                          >
                            Source record
                          </a>
                        )}
                      </div>
                    )}
                  </div>
                )}

                {/* Collapsible Upload Surface (cleanly framed, zero void) */}
                {uploadDrawerOpen ? (
                  <div
                    className="rounded-xl p-2"
                    style={{ background: "#F4F4F5", border: "1px solid var(--rad-border)" }}
                  >
                    <UploadZone
                      caseId={caseId!}
                      onSuccess={(a) => {
                        ws.onAssetUploaded(a);
                        setUploadDrawerOpen(false);
                      }}
                      onValidationFailed={ws.onAssetValidationFailed}
                    />
                  </div>
                ) : (
                  <button
                    type="button"
                    onClick={() => setUploadDrawerOpen(true)}
                    className="flex items-center justify-center gap-2 rounded-xl px-4 py-3.5 text-[13px] font-medium cursor-pointer transition-colors hover:bg-[#152B37] outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
                    style={{
                      background: "transparent",
                      color: "var(--rad-ink-secondary)",
                      border: "1px dashed var(--rad-border)",
                    }}
                  >
                    <Upload size={14} style={{ color: "var(--rad-accent-text)" }} />
                    <span>Upload another simulation recording (MP4 / WebM)</span>
                  </button>
                )}
              </div>
            )}

            {/* TAB 4: REFERENCE ANATOMY (Issue #9, Workstream B) */}
            {activeTab === "anatomy" && (
              <div className="flex flex-col gap-3 min-w-0">
                {anatomyError && (
                  <div
                    className="text-sm px-3.5 py-2.5 rounded-xl"
                    style={{
                      color: "#FCA5A5",
                      background: "rgba(239, 68, 68, 0.10)",
                      border: "1px solid rgba(239, 68, 68, 0.25)",
                    }}
                    role="alert"
                  >
                    Anatomy manifest unavailable: {anatomyError}
                  </div>
                )}
                {anatomyManifest ? (
                  <AnatomyStage
                    manifest={anatomyManifest}
                    focusRequest={focusRequest}
                    onSelectionChange={handleAnatomySelection}
                  />
                ) : (
                  !anatomyError && (
                    <p className="text-sm m-0" style={{ color: "var(--rad-ink-muted)" }}>
                      Loading anatomy manifest…
                    </p>
                  )
                )}
              </div>
            )}
          </div>
        </aside>
      </div>

      {/* Briefing + Report drawers (Issue #12) */}
      <BriefingDrawer caseId={caseId ?? ""} open={briefingOpen} onClose={() => setBriefingOpen(false)} />
      <ReportDrawer
        caseId={caseId ?? ""}
        open={reportOpen}
        onClose={() => setReportOpen(false)}
        onSelectCitation={ws.selectCitation}
      />
    </div>
  );
}
