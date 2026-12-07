import { useCallback, useEffect, useState } from "react";
import { ChevronDown, ChevronUp, History, Plus, RefreshCw, ThumbsDown, ThumbsUp } from "lucide-react";

interface EvidenceRow {
  id: string;
  start_ms: number;
  end_ms: number;
  description: string;
  evidence_kind: string | null;
  provider: string;
}

interface DecisionRow {
  revision: number;
  decision: string;
  note: string | null;
  actor: string;
  created_at: string;
}

interface Checkpoint {
  id: string;
  asset_id: string;
  status: string;
  start_ms: number;
  end_ms: number;
  evidence_ids: string[];
  review_question: string;
  state_revision: number;
  evidence: EvidenceRow[];
  decisions: DecisionRow[];
}

interface ReviewCheckpointsProps {
  caseId: string;
  /** Cross-recording navigation: switches recording AND seeks (ws.selectCitation). */
  onSelectCitation: (assetId: string, startMs: number) => void;
  /** Playhead of the active recording, for manual educator checkpoints. */
  playheadMs: number;
  activeAssetId: string | null;
}

/**
 * Sentinel Review list (Issue #12, contract §6 + PR #30 review at 454b850).
 * Shows the educator review QUESTION, the ACTUAL supporting evidence with
 * provenance, the server-side revision, and the append-only decision history.
 * Navigation uses selectCitation(asset_id, start_ms) so cross-recording
 * candidates switch the recording before seeking. Educators can add a manual
 * checkpoint at the current playhead. Every decision sends the server
 * revision for optimistic concurrency; the list refreshes from the server
 * after generation and decisions.
 */
export function ReviewCheckpoints({ caseId, onSelectCitation, playheadMs, activeAssetId }: ReviewCheckpointsProps) {
  const [checkpoints, setCheckpoints] = useState<Checkpoint[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [expandedHistory, setExpandedHistory] = useState<Record<string, boolean>>({});
  const [manualQuestion, setManualQuestion] = useState("");
  const [manualBusy, setManualBusy] = useState(false);

  const load = useCallback(() => {
    return fetch(`/api/cases/${caseId}/checkpoints`)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
      .then((data) => {
        setCheckpoints(data);
        setLoading(false);
      })
      .catch(() => {
        setLoading(false);
      });
  }, [caseId]);

  useEffect(() => {
    let cancelled = false;
    load().then(() => {
      if (!cancelled) setLoading(false);
    });
    return () => {
      cancelled = true;
    };
  }, [caseId, load]);

  async function makeDecision(cpId: string, decision: string, expected: number) {
    const res = await fetch(`/api/cases/${caseId}/checkpoints/${cpId}/decisions`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        decision,
        note: `Reviewer ${decision} via workspace`,
        expected_revision: expected,
      }),
    });
    if (res.ok) {
      setError(null);
      await load();
    } else {
      const body = await res.json().catch(() => ({}));
      setError(body?.detail?.message ?? "Decision failed");
    }
  }

  async function addManualCheckpoint() {
    const q = manualQuestion.trim();
    if (!q || !activeAssetId || manualBusy) return;
    setManualBusy(true);
    setError(null);
    try {
      const res = await fetch(`/api/cases/${caseId}/checkpoints/manual`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          asset_id: activeAssetId,
          start_ms: Math.round(playheadMs),
          review_question: q,
        }),
      });
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        throw new Error(body?.detail?.message ?? "Failed to create checkpoint");
      }
      setManualQuestion("");
      await load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setManualBusy(false);
    }
  }

  const statusStyle = (status: string) => {
    if (status === "confirmed") return { bg: "rgba(16,185,129,0.14)", fg: "#6EE7B7" };
    if (status === "dismissed") return { bg: "rgba(239,68,68,0.14)", fg: "#FCA5A5" };
    if (status === "quarantined_qa") return { bg: "rgba(239,169,68,0.16)", fg: "#FBD38D" };
    return { bg: "var(--rad-accent-soft)", fg: "var(--rad-accent-text)" };
  };

  const statusLabel = (status: string) =>
    status === "quarantined_qa"
      ? "QUARANTINED (QA FIXTURE EVIDENCE)"
      : status.replace("_", " ").toUpperCase();

  if (loading) {
    return <p className="text-sm" style={{ color: "var(--rad-ink-muted)" }}>Loading checkpoints…</p>;
  }

  return (
    <div className="flex flex-col gap-2.5">
      {/* Manual educator checkpoint at playhead */}
      <div
        className="rounded-xl p-3 flex flex-col gap-2"
        style={{ background: "var(--rad-surface)", border: "1px solid var(--rad-border)" }}
      >
        <span className="text-[11px] font-semibold tracking-wider uppercase" style={{ color: "var(--rad-ink-muted)" }}>
          Manual educator review at playhead {formatMs(playheadMs)}
        </span>
        <div className="flex items-center gap-1.5">
          <input
            value={manualQuestion}
            onChange={(e) => setManualQuestion(e.target.value)}
            maxLength={300}
            placeholder="e.g. Was the phantom alignment steady through this span?"
            aria-label="Manual review question"
            className="flex-1 min-w-0 text-[13px] px-2.5 py-1 rounded-lg outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
            style={{ background: "var(--rad-surface-elevated)", border: "1px solid var(--rad-border)", color: "var(--rad-ink)" }}
          />
          <button
            type="button"
            onClick={addManualCheckpoint}
            disabled={manualBusy || manualQuestion.trim().length < 3 || !activeAssetId}
            aria-label="Add manual checkpoint at playhead"
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-medium cursor-pointer transition-colors hover:bg-[#164B5A] disabled:opacity-40 outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1] shrink-0"
            style={{ background: "var(--rad-accent, #2A7A8F)", color: "#E7F0F4", border: "1px solid var(--rad-border-strong, #2A4A58)" }}
          >
            {manualBusy ? <RefreshCw size={12} className="animate-spin" /> : <Plus size={12} />}
            Add
          </button>
        </div>
        <span className="text-[11px]" style={{ color: "var(--rad-ink-muted)" }}>
          Manual checkpoints carry no auto-generated evidence — they exist because an educator asked for them.
        </span>
      </div>

      {error && (
        <div
          className="text-sm px-3 py-2 rounded-lg"
          style={{ color: "#FCA5A5", background: "rgba(239,68,68,0.10)", border: "1px solid rgba(239,68,68,0.25)" }}
          role="alert"
        >
          {error}
        </div>
      )}

      {checkpoints.length === 0 && (
        <div className="flex flex-col gap-2">
          <p className="text-sm m-0" style={{ color: "var(--rad-ink-secondary)" }}>
            No checkpoints yet. Click "Generate from analysis" to create educator-defined review candidates from validated temporal observations, or add a manual review above.
          </p>
          <p className="text-xs m-0" style={{ color: "var(--rad-ink-muted)" }}>
            Checkpoints are derived from validated live-model context states — never from absence of evidence, and never from QA fixtures.
          </p>
        </div>
      )}

      {checkpoints.map((cp) => {
        const style = statusStyle(cp.status);
        const isPending = cp.status === "pending_review";
        const historyOpen = expandedHistory[cp.id] ?? false;
        return (
          <div
            key={cp.id}
            className="rounded-xl p-3.5 flex flex-col gap-2"
            style={{
              background: cp.status === "confirmed" ? "rgba(16,185,129,0.06)" : "var(--rad-surface)",
              border: `1px solid ${cp.status === "confirmed" ? "rgba(16,185,129,0.30)" : cp.status === "dismissed" ? "rgba(239,68,68,0.25)" : cp.status === "quarantined_qa" ? "rgba(239,169,68,0.40)" : "var(--rad-border)"}`,
            }}
          >
            <div className="flex items-center justify-between gap-2">
              <button
                type="button"
                onClick={() => onSelectCitation(cp.asset_id, cp.start_ms)}
                className="text-[13px] font-semibold tabular-nums bg-transparent border-0 p-0 cursor-pointer hover:underline outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1] rounded"
                style={{ color: "var(--rad-accent-text)", fontFamily: "var(--font-mono)" }}
                aria-label={`Open recording at ${formatMs(cp.start_ms)}`}
                title="Open the source recording at this span (cross-recording)"
              >
                {formatMs(cp.start_ms)} →
              </button>
              <span
                className="text-[11px] font-medium px-2 py-0.5 rounded-full"
                style={{ background: style.bg, color: style.fg, fontFamily: "var(--font-mono)" }}
              >
                {statusLabel(cp.status)}
              </span>
            </div>

            {/* The educator review QUESTION this checkpoint answers */}
            <p className="text-[13px] font-medium leading-snug m-0" style={{ color: "var(--rad-ink)" }}>
              {cp.review_question}
            </p>

            <div className="flex items-center gap-2 text-[11px]" style={{ color: "var(--rad-ink-muted)", fontFamily: "var(--font-mono)" }}>
              <span>rev {cp.state_revision}</span>
              <span>·</span>
              <span>{cp.evidence.length} auto-evidence item{cp.evidence.length === 1 ? "" : "s"}</span>
            </div>

            {/* Actual supporting evidence with provenance; click seeks cross-recording */}
            {cp.evidence.length > 0 && (
              <div className="flex flex-col gap-1">
                {cp.evidence.map((ev) => (
                  <button
                    key={ev.id}
                    type="button"
                    onClick={() => onSelectCitation(cp.asset_id, ev.start_ms)}
                    className="text-left rounded-lg px-2.5 py-1.5 cursor-pointer transition-colors hover:bg-[#152B37] outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
                    style={{ background: "var(--rad-surface-elevated)", border: "1px solid var(--rad-border)" }}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[11px] tabular-nums" style={{ color: "var(--rad-accent-text)", fontFamily: "var(--font-mono)" }}>
                        {formatMs(ev.start_ms)}–{formatMs(ev.end_ms)}
                      </span>
                      <span
                        className="text-[10px] px-1.5 py-0.5 rounded-full"
                        style={{
                          background: ev.evidence_kind === "qa_fixture" ? "rgba(239,169,68,0.16)" : "rgba(127,161,176,0.14)",
                          color: ev.evidence_kind === "qa_fixture" ? "#FBD38D" : "var(--rad-ink-secondary)",
                        }}
                      >
                        {ev.evidence_kind === "qa_fixture" ? "QA FIXTURE" : ev.evidence_kind ?? "unknown"}
                      </span>
                    </div>
                    <p className="text-xs m-0 mt-0.5 leading-snug" style={{ color: "var(--rad-ink-secondary)" }}>
                      {ev.description}
                    </p>
                  </button>
                ))}
              </div>
            )}

            {/* Append-only decision history */}
            {cp.decisions.length > 0 && (
              <div className="flex flex-col gap-1">
                <button
                  type="button"
                  onClick={() => setExpandedHistory((prev) => ({ ...prev, [cp.id]: !historyOpen }))}
                  aria-expanded={historyOpen}
                  className="inline-flex items-center gap-1 text-[11px] bg-transparent border-0 p-0 cursor-pointer hover:underline outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1] rounded"
                  style={{ color: "var(--rad-ink-muted)" }}
                >
                  {historyOpen ? <ChevronUp size={11} /> : <ChevronDown size={11} />}
                  <History size={11} />
                  Decision history ({cp.decisions.length})
                </button>
                {historyOpen &&
                  cp.decisions.map((d) => (
                    <div
                      key={d.revision}
                      className="rounded-lg px-2.5 py-1.5 text-[11px] flex items-center justify-between gap-2"
                      style={{ background: "var(--rad-surface)", border: "1px solid var(--rad-border)" }}
                    >
                      <span style={{ color: d.decision === "confirmed" ? "#6EE7B7" : d.decision === "dismissed" ? "#FCA5A5" : "var(--rad-ink-secondary)" }}>
                        rev {d.revision}: {d.decision}
                      </span>
                      <span className="truncate" style={{ color: "var(--rad-ink-muted)" }}>
                        {d.actor} · {new Date(d.created_at).toLocaleTimeString()}
                      </span>
                    </div>
                  ))}
              </div>
            )}

            {isPending && (
              <div className="flex items-center gap-2 pt-1">
                <button
                  type="button"
                  onClick={() => makeDecision(cp.id, "confirmed", cp.decisions.length)}
                  className="inline-flex items-center gap-1 text-xs font-medium px-2.5 py-1 rounded-lg cursor-pointer transition-colors hover:bg-[#1a3a2a]"
                  style={{ background: "rgba(16,185,129,0.14)", color: "#6EE7B7", border: "1px solid rgba(16,185,129,0.30)" }}
                >
                  <ThumbsUp size={12} /> Confirm
                </button>
                <button
                  type="button"
                  onClick={() => makeDecision(cp.id, "dismissed", cp.decisions.length)}
                  className="inline-flex items-center gap-1 text-xs font-medium px-2.5 py-1 rounded-lg cursor-pointer transition-colors hover:bg-[#3a1a1a]"
                  style={{ background: "rgba(239,68,68,0.10)", color: "#FCA5A5", border: "1px solid rgba(239,68,68,0.25)" }}
                >
                  <ThumbsDown size={12} /> Dismiss
                </button>
                <button
                  type="button"
                  onClick={() => makeDecision(cp.id, "unresolved", cp.decisions.length)}
                  className="text-xs px-2 py-1 rounded-lg cursor-pointer bg-transparent border-0 hover:underline"
                  style={{ color: "var(--rad-ink-muted)" }}
                >
                  Leave unresolved
                </button>
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}

function formatMs(ms: number): string {
  const totalSec = ms / 1000;
  const m = Math.floor(totalSec / 60);
  const s = (totalSec % 60).toFixed(1).padStart(4, "0");
  return `${m}:${s}`;
}
