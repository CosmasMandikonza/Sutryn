import { useEffect, useRef, useState } from "react";
import { ChevronDown, ChevronUp, Command, Loader2, MousePointerClick } from "lucide-react";

type ToolApplyResult = { ok: boolean; actual?: Record<string, unknown>; error?: string };

interface LogEntry {
  id: string;
  at: string;
  command: string;
  tool: string | null;
  status: string | null;
  message: string;
  kind: "info" | "error" | "dispatch" | "action" | "verified";
  requestId?: string;
  frozenAssetId?: string | null;
  frozenAtMs?: number;
  citations?: { asset_id: string; start_ms: number }[];
  pendingCapture?: boolean;
  applied?: boolean;
  appliedDetail?: string;
}

interface VoiceDockProps {
  caseId: string;
  assetId: string | null;
  playheadMs: number;
  /** Applies the server-returned client action and VERIFIES the actual
   * effect (real playhead, real playback state, real geometry selection,
   * persisted capture identity). Never assumes dispatch == success. */
  onClientAction: (action: { action: string } & Record<string, unknown>) => Promise<ToolApplyResult>;
  onOpenReport: () => void;
}

/**
 * VoiceDock — typed tool execution surface (Issue #11, contract §5).
 *
 * The voice adapter requires a configured Gemini provider and is OFFLINE in
 * this environment; the dock states that honestly and provides the typed
 * fallback that hits the exact same server tool path
 * (POST /session/tools/dispatch). Commands are parsed locally by a small
 * deterministic grammar — free-form natural language is NOT understood and is
 * rejected rather than guessed. Every tool result is logged verbatim, the
 * case/asset/timestamp are frozen at request time, and an action is only
 * reported APPLIED after the workspace verifies the actual effect (and the
 * outcome is recorded server-side via /session/tools/ack).
 * Consequential actions (capture) stay unconfirmed until explicitly clicked.
 */
export function VoiceDock({ caseId, assetId, playheadMs, onClientAction, onOpenReport }: VoiceDockProps) {
  const [open, setOpen] = useState(true);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [log, setLog] = useState<LogEntry[]>([]);
  const sessionRef = useRef<string>(crypto.randomUUID());
  const logEndRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    logEndRef.current?.scrollIntoView({ block: "nearest" });
  }, [log]);

  function pushEntry(entry: Omit<LogEntry, "id" | "at">) {
    setLog((prev) => [
      ...prev,
      { ...entry, id: crypto.randomUUID(), at: new Date().toLocaleTimeString() },
    ]);
  }

  function updateEntry(entryId: string, patch: Partial<LogEntry>) {
    setLog((prev) => prev.map((en) => (en.id === entryId ? { ...en, ...patch } : en)));
  }

  /** Deterministic typed grammar → (tool, params) or a local-only reply. */
  function parseCommand(text: string): { tool: string; params: Record<string, unknown> } | { local: string } | null {
    const t = text.trim().toLowerCase();
    if (!t) return null;
    if (t === "help") {
      return { local: "Commands: play · pause · seek 12.5 · search <query> · context · capture · anatomy · focus <structure id> · report · tools" };
    }
    if (t === "play" || t === "pause") return { tool: "set_playback", params: { state: t === "play" ? "playing" : "paused" } };
    const seek = t.match(/^seek\s+(\d{1,2}:\d{1,2}(?:\.\d+)?|\d+(?:\.\d+)?)$/);
    if (seek) {
      const raw = seek[1];
      let seconds: number;
      if (raw.includes(":")) {
        const [m, s] = raw.split(":");
        seconds = parseInt(m, 10) * 60 + parseFloat(s);
      } else {
        seconds = parseFloat(raw);
      }
      return { tool: "seek_source", params: { at_ms: Math.round(seconds * 1000) } };
    }
    const search = t.match(/^search\s+(.{1,120})$/);
    if (search) return { tool: "search_evidence", params: { query: search[1] } };
    if (t === "context") return { tool: "get_context", params: {} };
    if (t === "capture") return { tool: "capture_source_frame", params: {} };
    if (t === "anatomy") return { tool: "open_reference_anatomy", params: {} };
    const focus = t.match(/^focus\s+(.{1,64})$/);
    if (focus) return { tool: "focus_structure", params: { structure_id: focus[1] } };
    if (t === "report") return { tool: "get_session_report", params: {} };
    if (t === "tools") return { local: "Allowlisted tools: search_evidence, open_citation, set_playback, seek_source, open_reference_anatomy, focus_structure, capture_source_frame, get_context, get_session_report" };
    return { local: `Not a recognized command. Typed commands use a fixed grammar — try "help". Free-form natural language requires the voice adapter, which is offline.` };
  }

  async function ackOutcome(requestId: string, result: ToolApplyResult) {
    try {
      await fetch(`/api/cases/${caseId}/session/tools/ack`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          request_id: requestId,
          outcome: result.ok ? "applied" : "failed",
          actual: result.actual ?? {},
          error_message: result.error ?? null,
        }),
      });
    } catch {
      /* ACK delivery failure is logged server-side as dispatched; the visible
         log below still records the real local outcome. */
    }
  }

  async function runDispatch(entryId: string, tool: string, params: Record<string, unknown>, frozenAssetId: string | null, frozenAtMs: number) {
    try {
      const res = await fetch(`/api/cases/${caseId}/session/tools/dispatch`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          tool_name: tool,
          session_id: sessionRef.current,
          request_id: crypto.randomUUID(),
          asset_id: frozenAssetId,
          params:
            tool === "seek_source" || tool === "get_context"
              ? { ...params, asset_id: frozenAssetId }
              : params,
        }),
      });
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        const detail = body?.detail ?? {};
        updateEntry(entryId, { status: "failed", kind: "error", message: detail.message ?? `HTTP ${res.status}` });
        return;
      }
      const data = await res.json();
      const isCapture = data.client_action?.action === "capture_source_frame";

      if (data.status !== "ok") {
        updateEntry(entryId, {
          status: data.status,
          message: data.message,
          kind: data.status === "no_evidence_found" || data.status === "unavailable" ? "dispatch" : "error",
          requestId: data.request_id,
        });
        if (data.tool_name === "get_session_report" && data.status === "unavailable") {
          const result = await onClientAction({ action: "open_report" });
          await ackOutcome(data.request_id, result);
          if (result.ok) {
            updateEntry(entryId, { applied: true, appliedDetail: "Report drawer opened", kind: "verified" });
            onOpenReport();
          }
        }
        return;
      }

      updateEntry(entryId, {
        status: data.status,
        message: data.message,
        kind: "dispatch",
        requestId: data.request_id,
        citations: data.client_action?.citations,
        pendingCapture: isCapture,
        frozenAssetId,
        frozenAtMs,
      });

      if (!isCapture && data.client_action?.action) {
        const result = await onClientAction(data.client_action);
        await ackOutcome(data.request_id ?? "", result);
        if (result.ok) {
          updateEntry(entryId, {
            applied: true,
            kind: "verified",
            appliedDetail: summarizeActual(result.actual),
          });
        } else {
          updateEntry(entryId, {
            applied: false,
            kind: "error",
            message: data.message,
            appliedDetail: result.error,
          });
        }
      }
    } catch (err: unknown) {
      updateEntry(entryId, { status: "failed", kind: "error", message: (err as Error).message ?? "Dispatch failed" });
    }
  }

  function summarizeActual(actual?: Record<string, unknown>): string {
    if (!actual) return "applied";
    if (typeof actual.actual_ms === "number" && typeof actual.requested_ms === "number") {
      return `Seeked ${actual.requested_ms}ms -> player at ${actual.actual_ms}ms`;
    }
    if (typeof actual.playback_status === "string") return `Player state: ${actual.playback_status}`;
    if (typeof actual.capture_id === "string") return `Capture ${actual.capture_id.slice(0, 8)}… persisted at ${actual.at_ms}ms`;
    if (typeof actual.focused_structure === "string") return `Structure ${actual.focused_structure} selected`;
    if (actual.inspector_tab === "anatomy") return "Anatomy viewer opened";
    return "applied";
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (busy || !caseId) return;
    const text = input;
    const parsed = parseCommand(text);
    if (!parsed) return;
    setInput("");
    // Freeze request identity NOW — the asset/timestamp at request time are
    // what any consequential effect must use.
    const frozenAssetId = assetId;
    const frozenAtMs = Math.round(playheadMs);
    if (!parsed) return;
    if ("local" in parsed) {
      pushEntry({ command: text, tool: null, status: null, message: parsed.local, kind: "info" });
      return;
    }
    if (!frozenAssetId && (parsed.tool === "seek_source" || parsed.tool === "get_context" || parsed.tool === "capture_source_frame")) {
      pushEntry({ command: text, tool: parsed.tool, status: "failed", message: "Select a recording first.", kind: "error" });
      return;
    }
    setBusy(true);
    const entryId = crypto.randomUUID();
    setLog((prev) => [
      ...prev,
      {
        id: entryId,
        at: new Date().toLocaleTimeString(),
        command: text,
        tool: parsed.tool ?? null,
        status: null,
        message: "Dispatching…",
        kind: "dispatch",
        frozenAssetId,
        frozenAtMs,
      },
    ]);
    await runDispatch(entryId, parsed.tool, parsed.params, frozenAssetId, frozenAtMs);
    setBusy(false);
  }

  async function confirmCapture(entryId: string) {
    const entry = log.find((en) => en.id === entryId);
    if (!entry) return;
    updateEntry(entryId, { pendingCapture: false });
    // Consequential effect uses the FROZEN asset/timestamp from request time.
    const result = await onClientAction({
      action: "capture_source_frame",
      asset_id: entry.frozenAssetId ?? undefined,
      at_ms: entry.frozenAtMs,
    });
    if (entry.requestId) await ackOutcome(entry.requestId, result);
    if (result.ok) {
      updateEntry(entryId, { applied: true, kind: "verified", appliedDetail: summarizeActual(result.actual) });
    } else {
      updateEntry(entryId, { applied: false, kind: "error", appliedDetail: result.error });
    }
  }

  const statusColor = (status: string | null) => {
    if (!status) return "var(--rad-ink-muted)";
    if (status === "ok") return "#6EE7B7";
    if (status === "no_evidence_found" || status === "unavailable") return "#FBD38D";
    return "#FCA5A5";
  };

  return (
    <div
      className="shrink-0 border-b"
      style={{ background: "var(--rad-header)", borderColor: "var(--rad-border)" }}
      aria-label="Session tool dock"
    >
      <div className="flex items-center gap-2 px-4 md:px-5 py-1.5">
        <span className="inline-flex items-center gap-1.5 text-[11px] font-semibold tracking-wider uppercase shrink-0" style={{ color: "var(--rad-ink-muted)" }}>
          <Command size={12} style={{ color: "var(--rad-accent-text)" }} />
          <span className="hidden sm:inline">Tool dock</span>
        </span>
        <form onSubmit={handleSubmit} className="flex-1 flex items-center gap-1.5 min-w-0">
          <input
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder='Typed tool commands — try "help" (voice adapter offline)'
            aria-label="Typed tool command"
            className="flex-1 min-w-0 text-[13px] px-2.5 py-1 rounded-lg outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
            style={{
              background: "var(--rad-surface, #0C1C26)",
              border: "1px solid var(--rad-border)",
              color: "var(--rad-ink)",
            }}
          />
          <button
            type="submit"
            disabled={busy || !input.trim()}
            aria-label="Execute tool command"
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-medium cursor-pointer transition-colors hover:bg-[#164B5A] disabled:opacity-40 outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1] shrink-0"
            style={{ background: "var(--rad-accent, #2A7A8F)", color: "#E7F0F4", border: "1px solid var(--rad-border-strong, #2A4A58)" }}
          >
            {busy ? <Loader2 size={12} className="animate-spin" /> : <MousePointerClick size={12} />}
            Run
          </button>
        </form>
        <button
          type="button"
          onClick={() => setOpen((v) => !v)}
          aria-expanded={open}
          aria-label={open ? "Collapse tool log" : "Expand tool log"}
          className="inline-flex items-center justify-center w-6 h-6 rounded-md cursor-pointer transition-colors hover:bg-[#152B37] outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1] shrink-0"
          style={{ background: "transparent", border: "1px solid var(--rad-border)", color: "var(--rad-ink-secondary)" }}
        >
          {open ? <ChevronDown size={13} /> : <ChevronUp size={13} />}
        </button>
      </div>

      {open && (
        <div
          className="max-h-44 overflow-y-auto px-4 md:px-5 pb-2 flex flex-col gap-1"
          aria-live="polite"
        >
          {log.length === 0 && (
            <p className="m-0 text-xs" style={{ color: "var(--rad-ink-muted)" }}>
              Every executed tool call and its real server status appears here. An action is only marked
              APPLIED after the workspace verifies the actual effect (player position, playback state,
              geometry selection, persisted capture). Commands run against the same allowlisted tool
              registry the voice adapter would use — nothing is simulated client-side.
            </p>
          )}
          {log.map((en) => (
            <div
              key={en.id}
              className="rounded-lg px-2.5 py-1.5 flex flex-col gap-1"
              style={{
                background: en.kind === "error" ? "rgba(239,68,68,0.08)" : "var(--rad-surface, #0C1C26)",
                border: `1px solid ${en.kind === "error" ? "rgba(239,68,68,0.25)" : "var(--rad-border)"}`,
              }}
            >
              <div className="flex items-center gap-2 text-xs min-w-0">
                <span className="tabular-nums shrink-0" style={{ color: "var(--rad-ink-muted)", fontFamily: "var(--font-mono)" }}>
                  {en.at}
                </span>
                {en.command && (
                  <span className="truncate font-medium" style={{ color: "var(--rad-ink)" }}>
                    {en.command}
                  </span>
                )}
                {en.tool && (
                  <span className="shrink-0 px-1.5 py-0.5 rounded" style={{ background: "rgba(127,161,176,0.14)", color: "var(--rad-ink-secondary)", fontFamily: "var(--font-mono)", fontSize: "10px" }}>
                    {en.tool}
                  </span>
                )}
                {en.status && (
                  <span className="shrink-0" style={{ color: statusColor(en.status), fontFamily: "var(--font-mono)", fontSize: "10px" }}>
                    {en.status}
                  </span>
                )}
                {en.applied && (
                  <span className="shrink-0 font-medium" style={{ color: "#6EE7B7", fontSize: "10px" }}>
                    APPLIED
                  </span>
                )}
                {en.applied === false && (
                  <span className="shrink-0 font-medium" style={{ color: "#FCA5A5", fontSize: "10px" }}>
                    NOT APPLIED
                  </span>
                )}
              </div>
              <p className="m-0 text-xs leading-relaxed" style={{ color: "var(--rad-ink-secondary)" }}>
                {en.message}
              </p>
              {en.appliedDetail && (
                <p className="m-0 text-[11px]" style={{ color: en.applied ? "#6EE7B7" : "#FCA5A5" }}>
                  {en.applied ? "✓ " : "✕ "}
                  {en.appliedDetail}
                </p>
              )}
              {en.citations && en.citations.length > 0 && (
                <div className="flex flex-wrap gap-1.5">
                  {en.citations.map((cite, i) => (
                    <button
                      key={i}
                      type="button"
                      onClick={() =>
                        onClientAction({ action: "seek", asset_id: cite.asset_id, at_ms: cite.start_ms }).then(() => {
                          /* citation follow-through is itself a verified seek */
                        })
                      }
                      className="text-[11px] px-2 py-0.5 rounded-md cursor-pointer transition-colors hover:bg-[#152B37] outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
                      style={{ background: "transparent", border: "1px solid var(--rad-border)", color: "var(--rad-accent-text)", fontFamily: "var(--font-mono)" }}
                    >
                      {cite.asset_id.slice(0, 6)}… @{(cite.start_ms / 1000).toFixed(1)}s
                    </button>
                  ))}
                </div>
              )}
              {en.pendingCapture && (
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => confirmCapture(en.id)}
                    className="text-xs px-2.5 py-0.5 rounded-md cursor-pointer transition-colors hover:bg-[#1a3a2a] outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
                    style={{ background: "rgba(16,185,129,0.14)", border: "1px solid rgba(16,185,129,0.30)", color: "#6EE7B7", fontWeight: 500 }}
                  >
                    Confirm capture at {(en.frozenAtMs ?? playheadMs) / 1000}s
                  </button>
                  <span className="text-[11px]" style={{ color: "var(--rad-ink-muted)" }}>
                    Consequential action — nothing is captured until you confirm; the originally requested
                    recording and timestamp are preserved.
                  </span>
                </div>
              )}
            </div>
          ))}
          <div ref={logEndRef} />
        </div>
      )}
    </div>
  );
}
