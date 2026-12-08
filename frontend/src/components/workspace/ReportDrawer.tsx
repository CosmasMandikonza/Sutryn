import { useCallback, useEffect, useState } from "react";
import { Download, FileText, History, Loader2, Save } from "lucide-react";
import { DrawerShell } from "./DrawerShell";

interface ReportFinding {
  asset_id: string;
  recording: string;
  start_ms: number;
  end_ms: number;
  description: string;
  activity: string | null;
  visibility: string;
  evidence_kind?: string | null;
  provider?: string | null;
  model?: string | null;
  uncertainty_note?: string | null;
  observation_id?: string | null;
}

interface ReportDraft {
  case_id: string;
  case_title: string;
  generated_at: string;
  status: string;
  findings: ReportFinding[];
  captures: { asset_id: string; at_ms: number; image_url: string; note: string | null }[];
  review_decisions: { checkpoint_id: string; decision: string; note: string | null; revision: number }[];
  checkpoints: { id: string; status: string; start_ms: number }[];
  source_hashes: Record<string, string>;
  qa_fixture_present?: boolean;
  provenance_note?: string;
  disclaimer: string;
}

function formatMs(ms: number): string {
  const totalSec = ms / 1000;
  const m = Math.floor(totalSec / 60);
  const s = (totalSec % 60).toFixed(1).padStart(4, "0");
  return `${m}:${s}`;
}

/**
 * ReportDrawer — deterministic session review draft (Issue #12, contract §6).
 * Renders exactly what GET /reports/draft returns: temporal findings, source
 * captures, review decisions, checkpoints, source hashes. No AI narrative is
 * composed client-side. Export downloads the raw draft JSON.
 */
export function ReportDrawer({
  caseId,
  open,
  onClose,
  onSelectCitation,
}: {
  caseId: string;
  open: boolean;
  onClose: () => void;
  onSelectCitation: (assetId: string, startMs: number) => void;
}) {
  const [report, setReport] = useState<ReportDraft | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [revisions, setRevisions] = useState<{ id: string; revision_no: number; actor: string; created_at: string }[]>([]);
  const [saving, setSaving] = useState(false);
  const [saveMsg, setSaveMsg] = useState<string | null>(null);

  const loadRevisions = useCallback(() => {
    if (!caseId) return;
    fetch(`/api/cases/${caseId}/reports/revisions`)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
      .then((rows) => setRevisions(rows))
      .catch(() => setRevisions([]));
  }, [caseId]);

  useEffect(() => {
    if (!open || !caseId) return;
    let cancelled = false;
    setLoading(true);
    setError(null);
    fetch(`/api/cases/${caseId}/reports/draft`)
      .then(async (r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.json();
      })
      .then((data: ReportDraft) => {
        if (!cancelled) setReport(data);
      })
      .catch((e: unknown) => {
        if (!cancelled) setError((e as Error).message ?? "Failed to load report");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    loadRevisions();
    return () => {
      cancelled = true;
    };
  }, [caseId, open, loadRevisions]);

  function handleExport() {
    if (!report) return;
    const blob = new Blob([JSON.stringify(report, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `sutryn-session-report-${report.case_id}.json`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  async function handleSaveRevision() {
    if (!caseId || saving) return;
    setSaving(true);
    setSaveMsg(null);
    try {
      const res = await fetch(`/api/cases/${caseId}/reports/save`, { method: "POST" });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      setSaveMsg(`Saved immutable revision #${data.revision_no}.`);
      loadRevisions();
    } catch (e) {
      setSaveMsg((e as Error).message);
    } finally {
      setSaving(false);
    }
  }

  async function handleMarkdownExport() {
    if (!caseId) return;
    const res = await fetch(`/api/cases/${caseId}/reports/draft/markdown`);
    if (!res.ok) return;
    const text = await res.text();
    const blob = new Blob([text], { type: "text/markdown" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `sutryn-session-report-${caseId}.md`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  async function handleRevisionExport(revNo: number) {
    const res = await fetch(`/api/cases/${caseId}/reports/revisions/${revNo}`);
    if (!res.ok) return;
    const snapshot = await res.json();
    const blob = new Blob([JSON.stringify(snapshot, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `sutryn-session-report-${caseId}-rev${revNo}.json`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  const sectionTitle = (label: string, count: number) => (
    <div className="flex items-center justify-between mt-1">
      <span className="text-[11px] font-semibold tracking-wider uppercase" style={{ color: "var(--rad-ink-muted)" }}>
        {label}
      </span>
      <span className="text-xs tabular-nums" style={{ color: "var(--rad-ink-muted)", fontFamily: "var(--font-mono)" }}>
        {count}
      </span>
    </div>
  );

  return (
    <DrawerShell
      title="Session Report"
      subtitle="Deterministic review draft — exported as structured JSON"
      open={open}
      onClose={onClose}
      width="520px"
    >
      {loading && (
        <p className="m-0 flex items-center gap-2 text-[13px]" style={{ color: "var(--rad-ink-muted)" }}>
          <Loader2 size={14} className="animate-spin" /> Compiling report from real records…
        </p>
      )}
      {error && (
        <p className="m-0 text-[13px] px-3 py-2 rounded-lg" style={{ color: "#FCA5A5", background: "rgba(239,68,68,0.10)", border: "1px solid rgba(239,68,68,0.25)" }} role="alert">
          {error}
        </p>
      )}

      {report && !loading && (
        <>
          <div
            className="px-3 py-2.5 rounded-lg text-xs leading-relaxed"
            style={{ background: "rgba(127,161,176,0.14)", border: "1px solid var(--rad-border)", color: "var(--rad-ink-secondary)" }}
          >
            <span className="inline-flex items-center gap-1.5 font-medium" style={{ color: "var(--rad-ink)" }}>
              <FileText size={13} style={{ color: "var(--rad-accent-text)" }} />
              {report.status}
            </span>
            <div style={{ color: "var(--rad-ink-muted)" }}>
              {report.case_title} · generated {new Date(report.generated_at).toLocaleString()}
            </div>
          </div>

          <p className="m-0 text-xs leading-relaxed px-3 py-2 rounded-lg" style={{ background: "rgba(239,169,68,0.10)", border: "1px solid rgba(239,169,68,0.30)", color: "#FBD38D" }}>
            {report.disclaimer}
          </p>

          {report.qa_fixture_present && (
            <p className="m-0 text-xs leading-relaxed px-3 py-2 rounded-lg font-medium" style={{ background: "rgba(239,169,68,0.16)", border: "1px solid rgba(239,169,68,0.40)", color: "#FBD38D" }}>
              QA fixtures present — findings marked "QA FIXTURE" were produced by a local test double, not a live model call. They are excluded from AI citation counts.
            </p>
          )}

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={handleSaveRevision}
              disabled={saving}
              className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg text-[13px] font-medium cursor-pointer transition-colors hover:bg-[#164B5A] disabled:opacity-50 outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
              style={{ background: "var(--rad-accent, #2A7A8F)", color: "#E7F0F4", border: "1px solid var(--rad-border-strong, #2A4A58)" }}
            >
              {saving ? <Loader2 size={13} className="animate-spin" /> : <Save size={13} />}
              Save revision
            </button>
            <button
              type="button"
              onClick={handleExport}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium cursor-pointer transition-colors hover:bg-[#152B37] outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
              style={{ background: "transparent", color: "var(--rad-ink-secondary)", border: "1px solid var(--rad-border)" }}
            >
              <Download size={12} /> Export JSON
            </button>
            <button
              type="button"
              onClick={handleMarkdownExport}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium cursor-pointer transition-colors hover:bg-[#152B37] outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
              style={{ background: "transparent", color: "var(--rad-ink-secondary)", border: "1px solid var(--rad-border)" }}
            >
              <Download size={12} /> Export report (.md)
            </button>
          </div>
          {saveMsg && (
            <p className="m-0 text-xs" style={{ color: "#6EE7B7" }} role="status">
              {saveMsg}
            </p>
          )}

          {revisions.length > 0 && (
            <div className="flex flex-col gap-2">
              <div className="flex items-center gap-1.5">
                <History size={12} style={{ color: "var(--rad-ink-muted)" }} />
                <span className="text-[11px] font-semibold tracking-wider uppercase" style={{ color: "var(--rad-ink-muted)" }}>
                  Saved revisions (immutable)
                </span>
              </div>
              {revisions.map((r) => (
                <div
                  key={r.id}
                  className="flex items-center justify-between gap-2 rounded-lg px-3 py-2"
                  style={{ background: "var(--rad-surface-elevated)", border: "1px solid var(--rad-border)" }}
                >
                  <span className="text-xs" style={{ color: "var(--rad-ink)" }}>
                    <span style={{ fontFamily: "var(--font-mono)", color: "var(--rad-accent-text)" }}>#{r.revision_no}</span>{" "}
                    saved {new Date(r.created_at).toLocaleString()} · {r.actor}
                  </span>
                  <button
                    type="button"
                    onClick={() => handleRevisionExport(r.revision_no)}
                    className="text-[11px] px-2 py-0.5 rounded-md cursor-pointer transition-colors hover:bg-[#152B37] outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
                    style={{ background: "transparent", border: "1px solid var(--rad-border)", color: "var(--rad-accent-text)" }}
                  >
                    Export
                  </button>
                </div>
              ))}
            </div>
          )}

          {/* Findings */}
          <div className="flex flex-col gap-2">
            {sectionTitle("Temporal findings", report.findings.length)}
            {report.findings.length === 0 && (
              <p className="m-0 text-[13px]" style={{ color: "var(--rad-ink-muted)" }}>
                No temporal observations recorded yet. Run temporal analysis on a recording first.
              </p>
            )}
            {report.findings.map((f, i) => (
              <div
                key={i}
                className="rounded-lg px-3 py-2.5 flex flex-col gap-1.5"
                style={{ background: "var(--rad-surface-elevated, #122733)", border: "1px solid var(--rad-border)" }}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs tabular-nums" style={{ color: "var(--rad-accent-text)", fontFamily: "var(--font-mono)" }}>
                    {formatMs(f.start_ms)}–{formatMs(f.end_ms)}
                  </span>
                  <span className="flex items-center gap-1.5">
                    {f.evidence_kind && (
                      <span
                        className="text-[11px] px-2 py-0.5 rounded-full font-medium"
                        style={{
                          background: f.evidence_kind === "qa_fixture" ? "rgba(239,169,68,0.16)" : f.evidence_kind === "live_model" ? "var(--rad-accent-soft)" : "rgba(127,161,176,0.14)",
                          color: f.evidence_kind === "qa_fixture" ? "#FBD38D" : f.evidence_kind === "live_model" ? "var(--rad-accent-text)" : "var(--rad-ink-secondary)",
                        }}
                      >
                        {f.evidence_kind === "qa_fixture"
                          ? "QA FIXTURE — not AI evidence"
                          : f.evidence_kind === "live_model"
                            ? `Live model · ${f.provider}`
                            : f.evidence_kind === "deterministic"
                              ? "Deterministic"
                              : "Human"}
                      </span>
                    )}
                    <span className="text-[11px] px-2 py-0.5 rounded-full" style={{ background: "rgba(127,161,176,0.14)", color: "var(--rad-ink-secondary)" }}>
                      {f.visibility}
                    </span>
                  </span>
                </div>
                {f.activity && (
                  <span className="text-xs font-medium" style={{ color: "var(--rad-ink)" }}>
                    {f.activity}
                  </span>
                )}
                <p className="m-0 text-[13px] leading-relaxed" style={{ color: "var(--rad-ink-secondary)" }}>
                  {f.description}
                </p>
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[11px] truncate" style={{ color: "var(--rad-ink-muted)" }}>
                    {f.recording}
                  </span>
                  <button
                    type="button"
                    onClick={() => onSelectCitation(f.asset_id, f.start_ms)}
                    className="text-xs px-2 py-0.5 rounded-md cursor-pointer transition-colors hover:bg-[#152B37] outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
                    style={{ background: "transparent", border: "1px solid var(--rad-border)", color: "var(--rad-accent-text)" }}
                  >
                    Open at source
                  </button>
                </div>
              </div>
            ))}
          </div>

          {/* Captures */}
          <div className="flex flex-col gap-2">
            {sectionTitle("Source captures", report.captures.length)}
            {report.captures.length === 0 && (
              <p className="m-0 text-[13px]" style={{ color: "var(--rad-ink-muted)" }}>
                No frames captured during review yet.
              </p>
            )}
            <div className="grid grid-cols-3 gap-2">
              {report.captures.map((c, i) => (
                <figure key={i} className="m-0 flex flex-col gap-1">
                  <img
                    src={c.image_url}
                    alt={`Capture at ${formatMs(c.at_ms)}`}
                    className="w-full rounded-lg object-cover"
                    style={{ aspectRatio: "16/9", border: "1px solid var(--rad-border)" }}
                  />
                  <figcaption className="text-[11px] tabular-nums" style={{ color: "var(--rad-ink-muted)", fontFamily: "var(--font-mono)" }}>
                    {formatMs(c.at_ms)}
                  </figcaption>
                </figure>
              ))}
            </div>
          </div>

          {/* Review decisions */}
          <div className="flex flex-col gap-2">
            {sectionTitle("Review decisions", report.review_decisions.length)}
            {report.review_decisions.length === 0 && (
              <p className="m-0 text-[13px]" style={{ color: "var(--rad-ink-muted)" }}>
                No checkpoint decisions recorded yet.
              </p>
            )}
            {report.review_decisions.map((d, i) => (
              <div
                key={i}
                className="flex items-center justify-between gap-2 rounded-lg px-3 py-2"
                style={{ background: "var(--rad-surface-elevated, #122733)", border: "1px solid var(--rad-border)" }}
              >
                <span
                  className="text-xs font-medium"
                  style={{ color: d.decision === "confirmed" ? "#6EE7B7" : d.decision === "dismissed" ? "#FCA5A5" : "var(--rad-ink-secondary)" }}
                >
                  {d.decision}
                </span>
                <span className="text-[11px] truncate" style={{ color: "var(--rad-ink-muted)" }}>
                  {d.note ?? "—"} · rev {d.revision}
                </span>
              </div>
            ))}
          </div>

          {/* Checkpoint status counts */}
          <div className="flex flex-col gap-2">
            {sectionTitle("Checkpoints", report.checkpoints.length)}
            {report.checkpoints.length > 0 && (
              <div className="flex flex-wrap gap-1.5">
                {Object.entries(
                  report.checkpoints.reduce<Record<string, number>>((acc, cp) => {
                    acc[cp.status] = (acc[cp.status] ?? 0) + 1;
                    return acc;
                  }, {}),
                ).map(([status, n]) => (
                  <span key={status} className="text-xs px-2 py-0.5 rounded-full" style={{ background: "rgba(127,161,176,0.14)", color: "var(--rad-ink-secondary)" }}>
                    {status}: {n}
                  </span>
                ))}
              </div>
            )}
          </div>

          {/* Source hashes */}
          {Object.keys(report.source_hashes).length > 0 && (
            <div className="flex flex-col gap-2">
              {sectionTitle("Source integrity (SHA-256)", Object.keys(report.source_hashes).length)}
              {Object.entries(report.source_hashes).map(([assetId, hash]) => (
                <div key={assetId} className="text-[11px] break-all rounded-lg px-3 py-2" style={{ background: "var(--rad-surface)", border: "1px solid var(--rad-border)", color: "var(--rad-ink-muted)", fontFamily: "var(--font-mono)" }}>
                  {hash.slice(0, 32)}…
                  <div style={{ color: "var(--rad-ink-muted)", opacity: 0.7 }}>asset {assetId.slice(0, 8)}…</div>
                </div>
              ))}
            </div>
          )}
        </>
      )}
    </DrawerShell>
  );
}
