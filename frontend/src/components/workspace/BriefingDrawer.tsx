import { useEffect, useState } from "react";
import { ClipboardList, Loader2 } from "lucide-react";
import { DrawerShell } from "./DrawerShell";

interface BriefingData {
  case_id: string;
  title: string;
  procedure_type: string;
  description: string;
  simulation_objectives: string;
  equipment_notes: string;
  status: string;
}

/**
 * BriefingDrawer — editable simulation briefing (Issue #12, contract §6).
 * Reads and persists via GET/PUT /api/cases/{id}/briefing. The two editable
 * fields are stored in the case record; title / procedure type come from the
 * actual case entry and are shown read-only.
 */
export function BriefingDrawer({
  caseId,
  open,
  onClose,
}: {
  caseId: string;
  open: boolean;
  onClose: () => void;
}) {
  const [briefing, setBriefing] = useState<BriefingData | null>(null);
  const [objectives, setObjectives] = useState("");
  const [equipment, setEquipment] = useState("");
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [saveMessage, setSaveMessage] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);

  useEffect(() => {
    if (!open || !caseId) return;
    let cancelled = false;
    setLoading(true);
    setLoadError(null);
    setSaveMessage(null);
    setSaveError(null);
    fetch(`/api/cases/${caseId}/briefing`)
      .then(async (r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.json();
      })
      .then((data: BriefingData) => {
        if (cancelled) return;
        setBriefing(data);
        const notProvided = "Not provided";
        setObjectives(data.simulation_objectives === notProvided ? "" : data.simulation_objectives);
        setEquipment(data.equipment_notes === notProvided ? "" : data.equipment_notes);
      })
      .catch((e: unknown) => {
        if (!cancelled) setLoadError((e as Error).message ?? "Failed to load briefing");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [caseId, open]);

  async function handleSave() {
    if (!caseId || saving) return;
    setSaving(true);
    setSaveMessage(null);
    setSaveError(null);
    try {
      const res = await fetch(`/api/cases/${caseId}/briefing`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ simulation_objectives: objectives, equipment_notes: equipment }),
      });
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        throw new Error(body?.detail?.message ?? `HTTP ${res.status}`);
      }
      const data: BriefingData = await res.json();
      setBriefing(data);
      setSaveMessage("Briefing saved to the case record.");
    } catch (err: unknown) {
      setSaveError((err as Error).message ?? "Save failed");
    } finally {
      setSaving(false);
    }
  }

  const readOnlyRow = (label: string, value: string) => (
    <div className="flex flex-col gap-1">
      <span className="text-[11px] font-medium tracking-wider uppercase" style={{ color: "var(--rad-ink-muted)" }}>
        {label}
      </span>
      <span
        className="text-[13px] px-3 py-2 rounded-lg"
        style={{
          background: "var(--rad-surface, #0C1C26)",
          border: "1px solid var(--rad-border)",
          color: "var(--rad-ink-secondary)",
        }}
      >
        {value}
      </span>
    </div>
  );

  return (
    <DrawerShell
      title="Simulation Briefing"
      subtitle="Editable case briefing — entered information only, never generated"
      open={open}
      onClose={onClose}
    >
      {loading && (
        <p className="m-0 flex items-center gap-2 text-[13px]" style={{ color: "var(--rad-ink-muted)" }}>
          <Loader2 size={14} className="animate-spin" /> Loading briefing…
        </p>
      )}
      {loadError && (
        <p className="m-0 text-[13px] px-3 py-2 rounded-lg" style={{ color: "#FCA5A5", background: "rgba(239,68,68,0.10)", border: "1px solid rgba(239,68,68,0.25)" }} role="alert">
          {loadError}
        </p>
      )}

      {briefing && !loading && (
        <>
          <div
            className="flex items-center justify-between text-xs px-3 py-2 rounded-lg"
            style={{ background: "rgba(127,161,176,0.14)", border: "1px solid var(--rad-border)" }}
          >
            <span className="inline-flex items-center gap-1.5" style={{ color: "var(--rad-ink-secondary)" }}>
              <ClipboardList size={13} style={{ color: "var(--rad-accent-text)" }} />
              Simulation-only workspace
            </span>
            <span style={{ color: "var(--rad-ink-muted)", fontFamily: "var(--font-mono)" }}>{briefing.status}</span>
          </div>

          {readOnlyRow("Case title", briefing.title)}
          {readOnlyRow("Procedure type", briefing.procedure_type)}

          <label className="flex flex-col gap-1.5">
            <span className="text-[11px] font-medium tracking-wider uppercase" style={{ color: "var(--rad-ink-muted)" }}>
              Simulation objectives
            </span>
            <textarea
              value={objectives}
              onChange={(e) => setObjectives(e.target.value)}
              maxLength={2000}
              rows={4}
              placeholder="What should this practice session achieve?"
              className="text-[13px] leading-relaxed px-3 py-2 rounded-lg resize-y outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
              style={{
                background: "var(--rad-surface-elevated, #122733)",
                border: "1px solid var(--rad-border)",
                color: "var(--rad-ink)",
              }}
            />
          </label>

          <label className="flex flex-col gap-1.5">
            <span className="text-[11px] font-medium tracking-wider uppercase" style={{ color: "var(--rad-ink-muted)" }}>
              Equipment notes
            </span>
            <textarea
              value={equipment}
              onChange={(e) => setEquipment(e.target.value)}
              maxLength={2000}
              rows={4}
              placeholder="Trainer hardware, instruments, camera setup…"
              className="text-[13px] leading-relaxed px-3 py-2 rounded-lg resize-y outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
              style={{
                background: "var(--rad-surface-elevated, #122733)",
                border: "1px solid var(--rad-border)",
                color: "var(--rad-ink)",
              }}
            />
          </label>

          <div className="flex items-center justify-between gap-2 mt-1">
            <span className="text-xs" style={{ color: "var(--rad-ink-muted)" }}>
              {objectives.length + equipment.length} / 4000 chars
            </span>
            <button
              type="button"
              onClick={handleSave}
              disabled={saving}
              className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg text-[13px] font-medium cursor-pointer transition-colors hover:bg-[#164B5A] disabled:opacity-50 outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
              style={{
                background: "var(--rad-accent, #2A7A8F)",
                color: "#E7F0F4",
                border: "1px solid var(--rad-border-strong, #2A4A58)",
              }}
            >
              {saving ? <Loader2 size={13} className="animate-spin" /> : <ClipboardList size={13} />}
              {saving ? "Saving…" : "Save briefing"}
            </button>
          </div>

          {saveMessage && (
            <p className="m-0 text-xs" style={{ color: "#6EE7B7" }} role="status">
              ✓ {saveMessage}
            </p>
          )}
          {saveError && (
            <p className="m-0 text-xs" style={{ color: "#FCA5A5" }} role="alert">
              {saveError}
            </p>
          )}
        </>
      )}
    </DrawerShell>
  );
}
