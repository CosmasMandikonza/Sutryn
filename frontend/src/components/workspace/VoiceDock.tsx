import { useCallback, useEffect, useRef, useState } from "react";
import { ChevronDown, ChevronUp, Command, Loader2, Mic, MicOff, MousePointerClick } from "lucide-react";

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
  /** Where the client action came from — voice ACKs via the originating
   * WebSocket session, typed via the HTTP ack endpoint. */
  origin?: "typed" | "voice";
  expiresAt?: number;
  expired?: boolean;
  applied?: boolean;
  appliedDetail?: string;
}

/** Pending consequential actions expire: the adapter's ACK wait is bounded,
 * so a late human decision must never produce a side effect. */
const PENDING_ACK_TTL_MS = 15000;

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
  // PR #30 review at 0f913bf: identity reads use REFS so the WS message
  // handler never freezes stale closure values.
  const assetIdRef = useRef<string | null>(assetId);
  const playheadMsRef = useRef<number>(playheadMs);
  useEffect(() => {
    assetIdRef.current = assetId;
    playheadMsRef.current = playheadMs;
  }, [assetId, playheadMs]);
  // Re-render each second so expired pending confirmations disable visually.
  const [, setTick] = useState(0);
  useEffect(() => {
    const t = window.setInterval(() => setTick((n) => n + 1), 1000);
    return () => window.clearInterval(t);
  }, []);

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
        origin: "typed",
        citations: data.client_action?.citations,
        pendingCapture: isCapture,
        frozenAssetId,
        frozenAtMs,
        expiresAt: isCapture ? Date.now() + PENDING_ACK_TTL_MS : undefined,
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
    if (!entry || !entry.pendingCapture) return;
    if (entry.applied !== undefined || entry.expired) return; // once-only, no side effect after expiry
    if (entry.expiresAt && Date.now() > entry.expiresAt) {
      updateEntry(entryId, {
        pendingCapture: false,
        expired: true,
        applied: false,
        kind: "error",
        appliedDetail: "Confirmation window expired — no capture was made.",
      });
      return;
    }
    updateEntry(entryId, { pendingCapture: false });
    // Consequential effect uses the FROZEN asset/timestamp from request time.
    const result = await onClientAction({
      action: "capture_source_frame",
      asset_id: entry.frozenAssetId ?? undefined,
      at_ms: entry.frozenAtMs,
    });
    // ACK routes by ORIGIN: voice → the originating WebSocket session;
    // typed → the HTTP ack endpoint. Never both for the same request.
    if (entry.origin === "voice") {
      if (wsRef.current?.readyState === WebSocket.OPEN && entry.requestId) {
        wsRef.current.send(
          JSON.stringify({
            type: "ack",
            request_id: entry.requestId,
            outcome: result.ok ? "applied" : "failed",
            actual: result.actual ?? {},
            error_message: result.error ?? null,
          }),
        );
      } else {
        updateEntry(entryId, { applied: false, kind: "error", appliedDetail: "Voice session closed — the model was already told the action failed." });
        return;
      }
    } else if (entry.requestId) {
      await ackOutcome(entry.requestId, result);
    }
    if (result.ok) {
      updateEntry(entryId, { applied: true, kind: "verified", appliedDetail: summarizeActual(result.actual) });
    } else {
      updateEntry(entryId, { applied: false, kind: "error", appliedDetail: result.error });
    }
  }

  async function cancelCapture(entryId: string) {
    const entry = log.find((en) => en.id === entryId);
    if (!entry || !entry.pendingCapture || entry.applied !== undefined || entry.expired) return;
    updateEntry(entryId, { pendingCapture: false, applied: false, kind: "error", appliedDetail: "Cancelled by reviewer — no capture was made." });
    const fail = { ok: false as const, error: "Cancelled by reviewer" };
    if (entry.origin === "voice") {
      if (wsRef.current?.readyState === WebSocket.OPEN && entry.requestId) {
        wsRef.current.send(
          JSON.stringify({
            type: "ack",
            request_id: entry.requestId,
            outcome: "failed",
            actual: {},
            error_message: "Cancelled by reviewer",
          }),
        );
      }
    } else if (entry.requestId) {
      await ackOutcome(entry.requestId, fail);
    }
  }

  // ---------------------------------------------------------------------------
  // Server-side Gemini Live voice path (Issue #8 contract §5). Push-to-talk
  // only — no background capture. When the server reports the adapter is
  // unconfigured, the dock states voice is OFFLINE and the typed path above
  // remains the tool surface. No fake voice animation, ever.
  // ---------------------------------------------------------------------------
  type VoiceStatus = "idle" | "connecting" | "connected" | "offline_unconfigured" | "mic_denied" | "error";
  const [voiceStatus, setVoiceStatus] = useState<VoiceStatus>("idle");
  const [talking, setTalking] = useState(false);
  const wsRef = useRef<WebSocket | null>(null);
  const audioCtxRef = useRef<AudioContext | null>(null);
  const micStreamRef = useRef<MediaStream | null>(null);
  const processorRef = useRef<AudioWorkletNode | ScriptProcessorNode | null>(null);
  const playingCtxRef = useRef<AudioContext | null>(null);

  const closeVoice = useCallback(() => {
    wsRef.current?.close();
    wsRef.current = null;
    if (processorRef.current) {
      try {
        processorRef.current.disconnect();
      } catch {
        /* already disconnected */
      }
      processorRef.current = null;
    }
    micStreamRef.current?.getTracks().forEach((t) => t.stop());
    micStreamRef.current = null;
    setTalking(false);
  }, []);

  useEffect(() => closeVoice, [closeVoice]);

  function int16ToBase64(int16: Int16Array): string {
    const bytes = new Uint8Array(int16.buffer);
    let binary = "";
    for (let i = 0; i < bytes.length; i += 1) binary += String.fromCharCode(bytes[i]);
    return btoa(binary);
  }

  function base64ToInt16(b64: string): Int16Array {
    const binary = atob(b64);
    const bytes = new Uint8Array(binary.length);
    for (let i = 0; i < binary.length; i += 1) bytes[i] = binary.charCodeAt(i);
    return new Int16Array(bytes.buffer);
  }

  function playPcmChunk(b64: string) {
    if (!playingCtxRef.current) {
      playingCtxRef.current = new AudioContext({ sampleRate: 24000 });
    }
    const ctx = playingCtxRef.current;
    const pcm = base64ToInt16(b64);
    const buffer = ctx.createBuffer(1, pcm.length, ctx.sampleRate);
    const channel = buffer.getChannelData(0);
    for (let i = 0; i < pcm.length; i += 1) channel[i] = pcm[i] / 32768;
    const source = ctx.createBufferSource();
    source.buffer = buffer;
    source.connect(ctx.destination);
    source.start();
  }

  const connectVoice = useCallback(async () => {
    if (voiceStatus === "connecting" || voiceStatus === "connected") return;
    setVoiceStatus("connecting");
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    const ws = new WebSocket(`${proto}//${window.location.host}/ws/cases/${caseId}/voice`);
    wsRef.current = ws;
    ws.onmessage = (event) => {
      const msg = JSON.parse(event.data as string) as { type: string } & Record<string, unknown>;
      if (msg.type === "status") {
        const s = msg.adapter_status as string;
        if (s === "connected") setVoiceStatus("connected");
        else if (s === "offline_unconfigured") {
          setVoiceStatus("offline_unconfigured");
          pushEntry({
            command: "",
            tool: null,
            status: null,
            message: String(msg.message),
            kind: "info",
          });
          closeVoice();
        } else if (s === "unavailable" || s === "closed") {
          setVoiceStatus("idle");
        }
      } else if (msg.type === "audio") {
        playPcmChunk(String(msg.data_b64));
      } else if (msg.type === "transcript") {
        pushEntry({ command: "", tool: null, status: null, message: String(msg.text), kind: "info" });
      } else if (msg.type === "tool_ack_required") {
        // The model called a tool with a client effect.
        const requestId = String(msg.request_id);
        const action = (msg.client_action ?? {}) as { action: string } & Record<string, unknown>;
        if (action.action === "capture_source_frame") {
          // Consequential: identical to the typed flow — freeze the CURRENT
          // source identity at request receipt (from refs, not stale
          // closures) and require an explicit human confirmation. Nothing
          // persists, and no ACK is sent, until the user decides.
          // Model-supplied asset/time hints are ignored.
          pushEntry({
            command: "",
            tool: "capture_source_frame",
            status: "ok",
            message: "Voice requested a capture — awaiting explicit confirmation.",
            kind: "dispatch",
            requestId,
            origin: "voice",
            frozenAssetId: assetIdRef.current,
            frozenAtMs: Math.round(playheadMsRef.current),
            pendingCapture: true,
            expiresAt: Date.now() + PENDING_ACK_TTL_MS,
          });
          return;
        }
        // Non-consequential effects apply through the same verified path as
        // typed commands; the actual outcome becomes the ACK.
        void (async () => {
          const result = await onClientAction(action);
          if (wsRef.current?.readyState === WebSocket.OPEN) {
            wsRef.current.send(
              JSON.stringify({
                type: "ack",
                request_id: requestId,
                outcome: result.ok ? "applied" : "failed",
                actual: result.actual ?? {},
                error_message: result.error ?? null,
              }),
            );
          }
        })();
      } else if (msg.type === "tool_result") {
        pushEntry({
          command: "",
          tool: String(msg.tool ?? ""),
          status: msg.ok ? "ok" : "failed",
          message: msg.ok
            ? `Voice tool applied${msg.actual ? `: ${JSON.stringify(msg.actual)}` : ""}`
            : `Voice tool NOT applied: ${String(msg.error ?? msg.message ?? "unverified")}`,
          kind: msg.ok ? "verified" : "error",
        });
      } else if (msg.type === "error") {
        pushEntry({ command: "", tool: null, status: "failed", message: String(msg.message), kind: "error" });
      }
    };
    ws.onerror = () => setVoiceStatus("error");
    ws.onclose = () => {
      if (voiceStatusRef.current === "connected") setVoiceStatus("idle");
    };
    await new Promise<void>((resolve, reject) => {
      ws.onopen = () => resolve();
      ws.onerror = () => reject(new Error("Voice socket connection failed"));
    });
    ws.send(JSON.stringify({ type: "start", session_id: sessionRef.current }));
  }, [caseId, voiceStatus, closeVoice, pushEntry]);

  const voiceStatusRef = useRef<VoiceStatus>("idle");
  useEffect(() => {
    voiceStatusRef.current = voiceStatus;
  }, [voiceStatus]);

  async function startTalking() {
    if (voiceStatus !== "connected" || talking) return;
    try {
      if (!micStreamRef.current) {
        micStreamRef.current = await navigator.mediaDevices.getUserMedia({
          audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true },
        });
      }
      if (!audioCtxRef.current) {
        audioCtxRef.current = new AudioContext({ sampleRate: 16000 });
      }
      const ctx = audioCtxRef.current;
      await ctx.resume();
      const source = ctx.createMediaStreamSource(micStreamRef.current);
      const workletCode = `class PCM16Tap extends AudioWorkletProcessor {
  process(inputs) {
    const input = inputs[0][0];
    if (input) {
      const pcm = new Int16Array(input.length);
      for (let i = 0; i < input.length; i++) {
        const s = Math.max(-1, Math.min(1, input[i]));
        pcm[i] = s < 0 ? s * 0x8000 : s * 0x7fff;
      }
      this.port.postMessage(pcm);
    }
    return true;
  }
}
registerProcessor("pcm16-tap", PCM16Tap);`;
      try {
        const blobUrl = URL.createObjectURL(new Blob([workletCode], { type: "application/javascript" }));
        await ctx.audioWorklet.addModule(blobUrl);
        const node = new AudioWorkletNode(ctx, "pcm16-tap");
        node.port.onmessage = (e) => {
          if (wsRef.current?.readyState === WebSocket.OPEN) {
            wsRef.current.send(JSON.stringify({ type: "audio", data_b64: int16ToBase64(e.data as Int16Array) }));
          }
        };
        source.connect(node);
        processorRef.current = node;
      } catch {
        // AudioWorklet unsupported — ScriptProcessor fallback (same 16k mono PCM)
        const node = ctx.createScriptProcessor(4096, 1, 1);
        node.onaudioprocess = (e) => {
          const input = e.inputBuffer.getChannelData(0);
          const pcm = new Int16Array(input.length);
          for (let i = 0; i < input.length; i += 1) {
            const s = Math.max(-1, Math.min(1, input[i]));
            pcm[i] = s < 0 ? s * 0x8000 : s * 0x7fff;
          }
          if (wsRef.current?.readyState === WebSocket.OPEN) {
            wsRef.current.send(JSON.stringify({ type: "audio", data_b64: int16ToBase64(pcm) }));
          }
        };
        source.connect(node);
        node.connect(ctx.destination);
        processorRef.current = node;
      }
      setTalking(true);
    } catch (e) {
      const name = (e as DOMException).name;
      if (name === "NotAllowedError" || name === "SecurityError") {
        setVoiceStatus("mic_denied");
        pushEntry({
          command: "",
          tool: null,
          status: "failed",
          message: "Microphone access denied — voice input unavailable. Typed commands remain fully functional.",
          kind: "error",
        });
      } else {
        setVoiceStatus("error");
        pushEntry({ command: "", tool: null, status: "failed", message: `Microphone error: ${(e as Error).message}`, kind: "error" });
      }
      closeVoice();
    }
  }

  function stopTalking(cancel: boolean) {
    if (!talking) return;
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      // Documented end-of-audio signaling (VAD configuration) on release
      wsRef.current.send(JSON.stringify({ type: "audio_end" }));
      if (cancel) wsRef.current.send(JSON.stringify({ type: "cancel" }));
    }
    if (processorRef.current) {
      try {
        processorRef.current.disconnect();
      } catch {
        /* node already torn down */
      }
      processorRef.current = null;
    }
    micStreamRef.current?.getTracks().forEach((t) => t.stop());
    micStreamRef.current = null;
    setTalking(false);
  }

  const voiceLabel = () => {
    switch (voiceStatus) {
      case "connected":
        return talking ? "Listening — release to stop" : "Hold to talk";
      case "connecting":
        return "Connecting voice…";
      case "offline_unconfigured":
        return "Voice offline (no server key) — typed commands active";
      case "mic_denied":
        return "Microphone denied — typed commands active";
      case "error":
        return "Voice error — typed commands active";
      default:
        return "Enable voice (push-to-talk)";
    }
  };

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
          onPointerDown={() => void startTalking()}
          onPointerUp={() => stopTalking(false)}
          onPointerLeave={() => stopTalking(false)}
          onPointerCancel={() => stopTalking(true)}
          onClick={async () => {
            if (voiceStatus === "idle" || voiceStatus === "error") await connectVoice();
          }}
          disabled={voiceStatus === "connecting"}
          aria-pressed={talking}
          aria-label="Push to talk"
          title={voiceLabel()}
          className="inline-flex items-center gap-1 px-2 py-1 rounded-md text-[11px] font-medium cursor-pointer transition-colors hover:bg-[#152B37] disabled:opacity-40 outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1] shrink-0"
          style={{
            background: talking ? "rgba(16,185,129,0.16)" : "transparent",
            border: `1px solid ${talking ? "rgba(16,185,129,0.40)" : "var(--rad-border)"}`,
            color: voiceStatus === "offline_unconfigured" || voiceStatus === "mic_denied" ? "var(--rad-ink-muted)" : talking ? "#6EE7B7" : "var(--rad-ink-secondary)",
          }}
        >
          {voiceStatus === "offline_unconfigured" || voiceStatus === "mic_denied" ? <MicOff size={12} /> : <Mic size={12} />}
          <span className="hidden lg:inline">{voiceLabel()}</span>
        </button>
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
            <details className="text-xs" style={{ color: "var(--rad-ink-muted)" }}>
              <summary className="cursor-pointer outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1] rounded select-none">
                How tool calls work
              </summary>
              <p className="m-0 mt-1.5 leading-relaxed">
                Every executed tool call and its real server status appears here. An action is only marked
                APPLIED after the workspace verifies the actual effect (player position, playback state,
                geometry selection, persisted capture). Commands run against the same allowlisted tool
                registry the voice adapter would use — nothing is simulated client-side.
              </p>
            </details>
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
                <div className="flex items-center gap-2 flex-wrap">
                  <button
                    type="button"
                    onClick={() => confirmCapture(en.id)}
                    disabled={!!en.expiresAt && Date.now() > en.expiresAt}
                    className="text-xs px-2.5 py-0.5 rounded-md cursor-pointer transition-colors hover:bg-[#1a3a2a] disabled:opacity-40 outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
                    style={{ background: "rgba(16,185,129,0.14)", border: "1px solid rgba(16,185,129,0.30)", color: "#6EE7B7", fontWeight: 500 }}
                  >
                    Confirm capture at {(en.frozenAtMs ?? playheadMs) / 1000}s
                  </button>
                  <button
                    type="button"
                    onClick={() => cancelCapture(en.id)}
                    className="text-xs px-2.5 py-0.5 rounded-md cursor-pointer transition-colors hover:bg-[#3a1a1a] outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
                    style={{ background: "transparent", border: "1px solid var(--rad-border)", color: "var(--rad-ink-secondary)" }}
                  >
                    Cancel
                  </button>
                  <span className="text-[11px]" style={{ color: "var(--rad-ink-muted)" }}>
                    {en.origin === "voice" ? "Voice-requested — " : "Consequential action — "}nothing is captured
                    until you confirm; the requested recording and timestamp stay frozen.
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
