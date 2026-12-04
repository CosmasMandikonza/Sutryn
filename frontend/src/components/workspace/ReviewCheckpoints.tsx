import { useEffect, useState } from "react";
import { ThumbsDown, ThumbsUp } from "lucide-react";

interface Checkpoint {
  id: string;
  asset_id: string;
  status: string;
  start_ms: number;
  end_ms: number;
  evidence_ids: string[];
}

interface ReviewCheckpointsProps {
  caseId: string;
  onSeekMs: (ms: number) => void;
}

export function ReviewCheckpoints({ caseId, onSeekMs }: ReviewCheckpointsProps) {
  const [checkpoints, setCheckpoints] = useState<Checkpoint[]>([]);
  const [loading, setLoading] = useState(true);
  const [decisionRevision, setDecisionRevision] = useState<Record<string, number>>({});
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    fetch(`/api/cases/${caseId}/checkpoints`)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
      .then((data) => {
        if (!cancelled) setCheckpoints(data);
        setLoading(false);
      })
      .catch(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [caseId]);

  async function makeDecision(cpId: string, decision: string) {
    const expected = decisionRevision[cpId] ?? 0;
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
      const data = await res.json();
      setDecisionRevision((prev) => ({ ...prev, [cpId]: data.revision }));
      setCheckpoints((prev) =>
        prev.map((cp) => (cp.id === cpId ? { ...cp, status: decision } : cp)),
      );
    } else {
      const body = await res.json().catch(() => ({}));
      setError(body?.detail?.message ?? "Decision failed");
    }
  }

  if (loading) {
    return <p className="text-sm" style={{ color: "var(--rad-ink-muted)" }}>Loading checkpoints…</p>;
  }

  if (checkpoints.length === 0) {
    return (
      <div className="flex flex-col gap-2">
        <p className="text-sm m-0" style={{ color: "var(--rad-ink-secondary)" }}>
          No checkpoints yet. Click "Generate from analysis" to create educator-defined review candidates from validated temporal observations.
        </p>
        <p className="text-xs m-0" style={{ color: "var(--rad-ink-muted)" }}>
          Checkpoints are derived from validated context states — never from absence of evidence.
        </p>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-2.5">
      {error && (
        <div
          className="text-sm px-3 py-2 rounded-lg"
          style={{ color: "#FCA5A5", background: "rgba(239,68,68,0.10)", border: "1px solid rgba(239,68,68,0.25)" }}
          role="alert"
        >
          {error}
        </div>
      )}
      {checkpoints.map((cp) => (
        <div
          key={cp.id}
          className="rounded-xl p-3.5 flex flex-col gap-2"
          style={{
            background: cp.status === "confirmed" ? "rgba(16,185,129,0.06)" : "var(--rad-surface)",
            border: `1px solid ${cp.status === "confirmed" ? "rgba(16,185,129,0.30)" : cp.status === "dismissed" ? "rgba(239,68,68,0.25)" : "var(--rad-border)"}`,
          }}
        >
          <div className="flex items-center justify-between gap-2">
            <button
              type="button"
              onClick={() => onSeekMs(cp.start_ms)}
              className="text-[13px] font-semibold tabular-nums bg-transparent border-0 p-0 cursor-pointer hover:underline outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1] rounded"
              style={{ color: "var(--rad-accent-text)", fontFamily: "var(--font-mono)" }}
              aria-label={`Seek to ${formatMs(cp.start_ms)}`}
            >
              {formatMs(cp.start_ms)} →
            </button>
            <span
              className="text-[11px] font-medium px-2 py-0.5 rounded-full"
              style={{
                background: cp.status === "confirmed" ? "rgba(16,185,129,0.14)" : cp.status === "dismissed" ? "rgba(239,68,68,0.14)" : "var(--rad-accent-soft)",
                color: cp.status === "confirmed" ? "#6EE7B7" : cp.status === "dismissed" ? "#FCA5A5" : "var(--rad-accent-text)",
                fontFamily: "var(--font-mono)",
              }}
            >
              {cp.status.replace("_", " ").toUpperCase()}
            </span>
          </div>
          <p className="text-[13px] leading-snug m-0" style={{ color: "var(--rad-ink-secondary)" }}>
            Evidence-backed activity candidate at {formatMs(cp.start_ms)}–{formatMs(cp.end_ms)}.
            {cp.evidence_ids?.length > 0 && ` ${cp.evidence_ids.length} supporting observation(s).`}
          </p>
          {cp.status === "pending_review" && (
            <div className="flex items-center gap-2 pt-1">
              <button
                type="button"
                onClick={() => makeDecision(cp.id, "confirmed")}
                className="inline-flex items-center gap-1 text-xs font-medium px-2.5 py-1 rounded-lg cursor-pointer transition-colors hover:bg-[#1a3a2a]"
                style={{ background: "rgba(16,185,129,0.14)", color: "#6EE7B7", border: "1px solid rgba(16,185,129,0.30)" }}
              >
                <ThumbsUp size={12} /> Confirm
              </button>
              <button
                type="button"
                onClick={() => makeDecision(cp.id, "dismissed")}
                className="inline-flex items-center gap-1 text-xs font-medium px-2.5 py-1 rounded-lg cursor-pointer transition-colors hover:bg-[#3a1a1a]"
                style={{ background: "rgba(239,68,68,0.10)", color: "#FCA5A5", border: "1px solid rgba(239,68,68,0.25)" }}
              >
                <ThumbsDown size={12} /> Dismiss
              </button>
              <button
                type="button"
                onClick={() => makeDecision(cp.id, "unresolved")}
                className="text-xs px-2 py-1 rounded-lg cursor-pointer bg-transparent border-0 hover:underline"
                style={{ color: "var(--rad-ink-muted)" }}
              >
                Leave unresolved
              </button>
            </div>
          )}
        </div>
      ))}
    </div>
  );
}

function formatMs(ms: number): string {
  const totalSec = ms / 1000;
  const m = Math.floor(totalSec / 60);
  const s = (totalSec % 60).toFixed(1).padStart(4, "0");
  return `${m}:${s}`;
}
