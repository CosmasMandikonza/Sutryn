import { useState } from "react";
import { Link } from "react-router-dom";
import { motion, useReducedMotion } from "motion/react";
import { ArrowRight, CheckCircle2, Clock, Eye, Search, ShieldCheck, Upload } from "lucide-react";
import workspacePreviewImg from "../assets/workspace-preview.png";
import workspaceMediaImg from "../assets/workspace-media-preview.png";

type PillarId = "sight" | "memory" | "sentinel";

interface PillarChapter {
  id: PillarId;
  index: string;
  name: string;
  headline: string;
  statusLabel: string;
  statusTone: "live" | "ready" | "planned";
  description: string;
  proofPoints: string[];
  stageTitle: string;
  stageCaption: string;
  image: string | null;
}

const PILLARS: PillarChapter[] = [
  {
    id: "sight",
    index: "01",
    name: "Sight",
    headline: "Grounded media perception tied to exact source milliseconds.",
    statusLabel: "FFmpeg Live · Gemini SDK Ready",
    statusTone: "ready",
    description:
      "Every uploaded simulation recording is validated with FFprobe, sampled into deterministic source-timed keyframes and 16 kHz mono audio, and analyzed for real visual transitions—with official google-genai multimodal hooks ready when credentials are configured.",
    proofPoints: [
      "Bounded 8 MiB chunked upload with HTTP 206 byte-range seeking",
      "Single-producer fanout dispatcher prevents duplicate frame submissions",
      "Explicit uncertainty & offline-AI states—never fabricated clinical phases",
    ],
    stageTitle: "Real Radiography Media Stage · 00:12.4 / 00:16.0",
    stageCaption:
      "Actual Chrome 158 capture of the Sutryn workspace showing real video playback, clickable visual-shift diamond markers, and separated FFprobe validation vs browser playback diagnostics.",
    image: workspaceMediaImg,
  },
  {
    id: "memory",
    index: "02",
    name: "Memory",
    headline: "Ask for a moment. Jump straight to the original footage.",
    statusLabel: "Live · SQLite FTS5 + VideoDB Adapter",
    statusTone: "live",
    description:
      "Source-derived observations are indexed strictly per surgical case in SQLite FTS5 (with an isolated per-case VideoDB adapter when configured). Natural-language queries return provenance-labeled citations that switch recordings and seek the player to the exact millisecond.",
    proofPoints: [
      "Strict SQL case_id partitioning—zero cross-case evidence leakage",
      "Every hit carries source_asset_id, start_ms, provider, and Relevance != Truth",
      "Unrelated queries return truthful 'No matching moments found'",
    ],
    stageTitle: "Case-Scoped Evidence Search · Citation 0:02.1 (2080ms)",
    stageCaption:
      "Actual Chrome 158 capture during live playback (00:07.3 / 00:16.0) with Cult UI HaloSegmented, Selected Source Moment detail card, and auto-collapsed filmstrip.",
    image: workspacePreviewImg,
  },
  {
    id: "sentinel",
    index: "03",
    name: "Sentinel",
    headline: "Human-reviewed checkpoints & reference anatomy—never black-box claims.",
    statusLabel: "Planned Roadmap · Issues #8–#10",
    statusTone: "planned",
    description:
      "Next milestones add a Procedural State Engine with explicit unknown states, interactive GLTF reference anatomy (clearly separated from patient-registered anatomy), and evidence-backed checkpoints requiring explicit clinician confirmation.",
    proofPoints: [
      "Procedural phase state always supports 'unknown' and 'ambiguous' states",
      "Generic 3D reference anatomy is never misrepresented as patient registration",
      "Durable reviewer confirm / dismiss / unresolved audit log per case",
    ],
    stageTitle: "Planned Architecture · Issues #8, #9, #10 & #12",
    stageCaption:
      "Truthful roadmap disclosure: Sentinel checkpoints, Procedural State Engine, and 3D reference anatomy are scheduled next milestones—not fabricated in the current prototype.",
    image: null,
  },
];

export function LandingPage() {
  const [activePillar, setActivePillar] = useState<PillarId>("memory");
  const reduceMotion = useReducedMotion() ?? false;

  const current = PILLARS.find((p) => p.id === activePillar) ?? PILLARS[0];

  return (
    <div
      className="min-h-screen flex flex-col"
      style={{
        background: "var(--rad-canvas)",
        color: "var(--rad-ink)",
        fontFamily: "var(--font-ui)",
      }}
    >
      {/* Slim Editorial Radiography Header */}
      <header
        className="sticky top-0 z-30 border-b backdrop-blur-md"
        style={{
          background: "rgba(7, 16, 21, 0.88)",
          borderColor: "var(--rad-border)",
        }}
      >
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-14 flex items-center justify-between gap-4">
          <Link
            to="/"
            className="text-sm font-semibold tracking-[0.22em] no-underline shrink-0"
            style={{ color: "var(--rad-ink)", fontFamily: "var(--font-mono)" }}
          >
            SUTRYN
          </Link>

          <nav className="hidden md:flex items-center gap-7 text-[13px]" aria-label="Landing sections">
            <a
              href="#problem"
              className="no-underline transition-colors hover:text-[#EDF5F8]"
              style={{ color: "var(--rad-ink-secondary)" }}
            >
              Problem
            </a>
            <a
              href="#capabilities"
              className="no-underline transition-colors hover:text-[#EDF5F8]"
              style={{ color: "var(--rad-ink-secondary)" }}
            >
              Capabilities
            </a>
            <Link
              to="/cases"
              className="no-underline transition-colors hover:text-[#EDF5F8]"
              style={{ color: "var(--rad-ink-secondary)" }}
            >
              Case Library
            </Link>
          </nav>

          <div className="flex items-center gap-2.5 shrink-0">
            <span
              className="hidden sm:inline-block text-[11px] px-2 py-0.5 rounded"
              style={{
                background: "rgba(127, 161, 176, 0.14)",
                color: "var(--rad-ink-secondary)",
                fontFamily: "var(--font-mono)",
              }}
            >
              SIMULATION
            </span>
            <Link
              to="/cases"
              className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg text-[13px] font-medium no-underline transition-colors hover:bg-[#3A99AA]"
              style={{ background: "var(--rad-accent)", color: "#041015" }}
            >
              <span>Open Prototype</span>
              <ArrowRight size={14} />
            </Link>
          </div>
        </div>
      </header>

      <main className="flex-1">
        {/* 01 — ASYMMETRICAL EDITORIAL HERO (~60% Visual Stage on Desktop) */}
        <section className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 pt-10 pb-14 lg:pt-16 lg:pb-20">
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 lg:gap-10 items-center">
            {/* Left Editorial Narrative (5 cols) */}
            <motion.div
              initial={reduceMotion ? false : { opacity: 0, y: 12 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: reduceMotion ? 0 : 0.45, ease: "easeOut" }}
              className="lg:col-span-5 flex flex-col gap-5"
            >
              <div className="inline-flex items-center gap-2 self-start px-3 py-1 rounded-full text-xs" style={{ background: "var(--rad-surface)", border: "1px solid var(--rad-border)", color: "var(--rad-accent-text)" }}>
                <span className="w-1.5 h-1.5 rounded-full" style={{ background: "var(--rad-accent)" }} />
                <span>Surgical Intelligence Workspace</span>
              </div>

              <h1
                className="m-0 leading-[1.03]"
                style={{
                  fontFamily: "var(--font-display)",
                  fontStyle: "italic",
                  fontWeight: 400,
                  fontSize: "clamp(2.75rem, 5.4vw, 4.4rem)",
                  letterSpacing: "-0.02em",
                  color: "var(--rad-ink)",
                }}
              >
                The operating room&apos;s second sight.
              </h1>

              <p
                className="m-0 text-base sm:text-[17px] leading-relaxed"
                style={{ color: "var(--rad-ink-secondary)" }}
              >
                A video-first intelligence console that processes real surgical simulation recordings,
                anchors observations to exact source milliseconds, and jumps reviewers directly to the
                original footage.
              </p>

              <div className="flex flex-wrap items-center gap-3 pt-1">
                <Link
                  to="/cases"
                  className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl text-sm font-medium no-underline transition-colors hover:bg-[#3A99AA]"
                  style={{ background: "var(--rad-accent)", color: "#041015" }}
                >
                  <span>Explore Case Library</span>
                  <ArrowRight size={15} />
                </Link>
                <Link
                  to="/cases/new"
                  className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl text-sm font-medium no-underline transition-colors hover:bg-[#152B37]"
                  style={{
                    background: "var(--rad-surface)",
                    color: "var(--rad-ink)",
                    border: "1px solid var(--rad-border-strong)",
                  }}
                >
                  <Upload size={15} />
                  <span>Upload Recording</span>
                </Link>
              </div>

              <p
                className="m-0 pt-2 text-xs leading-relaxed"
                style={{ color: "var(--rad-ink-muted)" }}
              >
                Local simulation &amp; educational prototype — not cleared for clinical care. Never upload real patient data.
              </p>
            </motion.div>

            {/* Right Dominant Product Stage (~60% footprint: 7 cols) */}
            <motion.div
              initial={reduceMotion ? false : { opacity: 0, y: 16 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: reduceMotion ? 0 : 0.55, delay: reduceMotion ? 0 : 0.08, ease: "easeOut" }}
              className="lg:col-span-7 flex flex-col gap-3"
            >
              <div
                className="relative rounded-2xl overflow-hidden p-2 sm:p-2.5"
                style={{
                  background: "var(--rad-inspector)",
                  border: "1px solid var(--rad-border-strong)",
                  boxShadow: "0 24px 64px rgba(0, 0, 0, 0.55)",
                }}
              >
                {/* Top instrument bar */}
                <div className="flex items-center justify-between gap-2 px-2 pb-2 text-[11px]" style={{ color: "var(--rad-ink-muted)", fontFamily: "var(--font-mono)" }}>
                  <span className="truncate">REAL WORKSPACE CAPTURE · /cases/:caseId</span>
                  <span className="shrink-0" style={{ color: "var(--rad-accent-text)" }}>HTTP 206 · FTS5</span>
                </div>

                <div className="rounded-xl overflow-hidden" style={{ border: "1px solid var(--rad-border)" }}>
                  <img
                    src={workspacePreviewImg}
                    alt="Sutryn Surgical Radiography workspace playing a real 16-second micro-robotic simulation recording with source timeline and selected evidence citation"
                    className="w-full h-auto block"
                  />
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 px-1 text-xs" style={{ color: "var(--rad-ink-muted)" }}>
                <span>Captured live in Chrome 158 — playback active at 00:07.3 with citation seek verified.</span>
                <Link to="/cases" className="no-underline hover:underline" style={{ color: "var(--rad-accent-text)" }}>
                  Launch live workspace →
                </Link>
              </div>
            </motion.div>
          </div>
        </section>

        {/* 02 — PROBLEM NARRATIVE (Editorial Beat, Zero Generic Pain-Point Cards) */}
        <section
          id="problem"
          className="border-t border-b py-14 lg:py-20"
          style={{ background: "var(--rad-inspector)", borderColor: "var(--rad-border)" }}
        >
          <div className="max-w-5xl mx-auto px-4 sm:px-6 lg:px-8 grid grid-cols-1 md:grid-cols-12 gap-8 items-start">
            <div className="md:col-span-5">
              <span
                className="text-xs tracking-widest uppercase block mb-3"
                style={{ color: "var(--rad-accent-text)", fontFamily: "var(--font-mono)" }}
              >
                Why Sutryn Exists
              </span>
              <h2
                className="m-0 leading-tight"
                style={{
                  fontFamily: "var(--font-display)",
                  fontWeight: 400,
                  fontSize: "clamp(1.85rem, 3.2vw, 2.6rem)",
                  color: "var(--rad-ink)",
                }}
              >
                Surgery unfolds in moments. Understanding shouldn&apos;t disappear with them.
              </h2>
            </div>

            <div className="md:col-span-7 flex flex-col gap-4 text-[15px] leading-relaxed" style={{ color: "var(--rad-ink-secondary)" }}>
              <p className="m-0">
                Trainees at smaller hospitals and surgical teaching programs record hours of box-trainer
                and phantom simulations, yet reviewing critical technique still means scrubbing blindly
                through raw video without an indexed memory trail.
              </p>
              <p className="m-0">
                Sutryn pairs deterministic local media processing with source-linked retrieval on
                ordinary laptop hardware—so every observation links back to the exact millisecond in the
                original recording, and uncertainty is stated plainly instead of hidden behind confident AI guesses.
              </p>
            </div>
          </div>
        </section>

        {/* 03 — SIGHT · MEMORY · SENTINEL SHARED-CANVAS STORYBOARD
            Adapted from Cult UI Feature Sticky Section pattern (native Vite <img> + accessible tablist) */}
        <section id="capabilities" className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-14 lg:py-20">
          <div className="max-w-2xl mb-10">
            <span
              className="text-xs tracking-widest uppercase block mb-2.5"
              style={{ color: "var(--rad-accent-text)", fontFamily: "var(--font-mono)" }}
            >
              Three Connected Pillars
            </span>
            <h2
              className="m-0 leading-tight"
              style={{
                fontFamily: "var(--font-display)",
                fontWeight: 400,
                fontSize: "clamp(1.9rem, 3.4vw, 2.75rem)",
                color: "var(--rad-ink)",
              }}
            >
              Intelligence you can inspect against original footage.
            </h2>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 lg:gap-8 items-start">
            {/* Chapter Triggers (Left 5 cols) */}
            <div className="lg:col-span-5 flex flex-col gap-3" role="tablist" aria-label="Sutryn capabilities">
              {PILLARS.map((p) => {
                const selected = p.id === activePillar;
                const Icon = p.id === "sight" ? Eye : p.id === "memory" ? Search : ShieldCheck;
                return (
                  <button
                    key={p.id}
                    type="button"
                    role="tab"
                    aria-selected={selected}
                    onClick={() => setActivePillar(p.id)}
                    className="text-left rounded-2xl p-4 sm:p-5 cursor-pointer transition-colors duration-150 outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
                    style={{
                      background: selected ? "var(--rad-surface-elevated)" : "var(--rad-inspector)",
                      border: selected ? "1px solid var(--rad-accent)" : "1px solid var(--rad-border)",
                    }}
                  >
                    <div className="flex items-center justify-between gap-2 mb-2">
                      <span className="inline-flex items-center gap-2 text-sm font-semibold" style={{ color: "var(--rad-ink)" }}>
                        <Icon size={15} style={{ color: selected ? "var(--rad-accent-text)" : "var(--rad-ink-muted)" }} />
                        <span>
                          {p.index} · {p.name}
                        </span>
                      </span>
                      <span
                        className="text-[11px] font-medium px-2 py-0.5 rounded-full shrink-0"
                        style={{
                          background:
                            p.statusTone === "live"
                              ? "rgba(16, 185, 129, 0.14)"
                              : p.statusTone === "ready"
                                ? "var(--rad-accent-soft)"
                                : "rgba(127, 161, 176, 0.14)",
                          color:
                            p.statusTone === "live"
                              ? "#6EE7B7"
                              : p.statusTone === "ready"
                                ? "var(--rad-accent-text)"
                                : "var(--rad-ink-secondary)",
                        }}
                      >
                        {p.statusLabel}
                      </span>
                    </div>

                    <p className="text-sm font-medium m-0 mb-1.5" style={{ color: "var(--rad-ink)" }}>
                      {p.headline}
                    </p>
                    <p className="text-[13px] leading-relaxed m-0" style={{ color: "var(--rad-ink-secondary)" }}>
                      {p.description}
                    </p>
                  </button>
                );
              })}
            </div>

            {/* ONE Shared Media & Specification Canvas (Right 7 cols) */}
            <div
              role="tabpanel"
              aria-label={`${current.name} stage preview`}
              className="lg:col-span-7 lg:sticky lg:top-20 rounded-2xl p-5 flex flex-col gap-4"
              style={{
                background: "var(--rad-inspector)",
                border: "1px solid var(--rad-border)",
              }}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span
                  className="text-xs font-medium"
                  style={{ color: "var(--rad-accent-text)", fontFamily: "var(--font-mono)" }}
                >
                  {current.stageTitle}
                </span>
                <span className="text-xs" style={{ color: "var(--rad-ink-muted)" }}>
                  {current.statusLabel}
                </span>
              </div>

              {current.image ? (
                <div className="rounded-xl overflow-hidden" style={{ border: "1px solid var(--rad-border)" }}>
                  <img
                    src={current.image}
                    alt={current.stageTitle}
                    className="w-full h-auto block"
                  />
                </div>
              ) : (
                <div
                  className="rounded-xl px-6 py-12 flex flex-col items-center justify-center text-center gap-3"
                  style={{
                    background: "var(--rad-canvas)",
                    border: "1px dashed var(--rad-border-strong)",
                  }}
                >
                  <Clock size={26} style={{ color: "var(--rad-accent-text)" }} />
                  <p className="text-base font-medium m-0" style={{ color: "var(--rad-ink)" }}>
                    Planned Milestone — Not Yet Implemented
                  </p>
                  <p className="text-sm m-0 max-w-md leading-relaxed" style={{ color: "var(--rad-ink-secondary)" }}>
                    Sutryn never simulates unbuilt clinical features in screenshots. Procedural phase
                    tracking (#8), interactive GLTF reference anatomy (#9), and human-reviewed Sentinel
                    checkpoints (#10) are next on the engineering roadmap.
                  </p>
                </div>
              )}

              <p className="text-[13px] leading-relaxed m-0" style={{ color: "var(--rad-ink-secondary)" }}>
                {current.stageCaption}
              </p>

              <ul className="m-0 p-0 list-none flex flex-col gap-2 pt-2 border-t" style={{ borderColor: "var(--rad-border)" }}>
                {current.proofPoints.map((pt) => (
                  <li key={pt} className="flex items-start gap-2 text-[13px]" style={{ color: "var(--rad-ink)" }}>
                    <CheckCircle2 size={14} className="shrink-0 mt-0.5" style={{ color: "var(--rad-accent-text)" }} />
                    <span>{pt}</span>
                  </li>
                ))}
              </ul>
            </div>
          </div>
        </section>

        {/* 04 — CLOSING CTA & TRUTHFUL FOOTER */}
        <section
          className="border-t py-14 lg:py-16"
          style={{ background: "var(--rad-inspector)", borderColor: "var(--rad-border)" }}
        >
          <div className="max-w-4xl mx-auto px-4 sm:px-6 text-center flex flex-col items-center gap-5">
            <h2
              className="m-0 leading-tight"
              style={{
                fontFamily: "var(--font-display)",
                fontStyle: "italic",
                fontWeight: 400,
                fontSize: "clamp(2rem, 4vw, 3.2rem)",
                color: "var(--rad-ink)",
              }}
            >
              See what the operating room can remember.
            </h2>
            <p className="text-sm sm:text-base m-0 max-w-xl leading-relaxed" style={{ color: "var(--rad-ink-secondary)" }}>
              Create a simulation case, upload a real recording, extract source-timed frames, and
              verify every retrieved moment against the original video.
            </p>
            <div className="flex flex-wrap justify-center gap-3 pt-1">
              <Link
                to="/cases"
                className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl text-sm font-medium no-underline transition-colors hover:bg-[#3A99AA]"
                style={{ background: "var(--rad-accent)", color: "#041015" }}
              >
                <span>Open Case Library</span>
                <ArrowRight size={15} />
              </Link>
              <Link
                to="/cases/new"
                className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl text-sm font-medium no-underline transition-colors hover:bg-[#152B37]"
                style={{
                  background: "var(--rad-surface)",
                  color: "var(--rad-ink)",
                  border: "1px solid var(--rad-border-strong)",
                }}
              >
                <span>Upload Simulation Recording</span>
              </Link>
            </div>
          </div>
        </section>
      </main>

      <footer
        className="border-t py-6 px-4 sm:px-6 text-xs"
        style={{ background: "var(--rad-canvas)", borderColor: "var(--rad-border)", color: "var(--rad-ink-muted)" }}
      >
        <div className="max-w-7xl mx-auto flex flex-col sm:flex-row items-start sm:items-center justify-between gap-2">
          <span>
            SUTRYN · Simulation &amp; educational prototype only — unauthenticated local development server. Never upload real patient data.
          </span>
          <span style={{ fontFamily: "var(--font-mono)" }}>
            Foundation: IBM Bob · Extended: Z.ai
          </span>
        </div>
      </footer>
    </div>
  );
}
