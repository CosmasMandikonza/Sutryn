import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowRight, Eye, History, Menu, ShieldCheck, X } from "lucide-react";
import { motion, useReducedMotion } from "motion/react";
import { casesApi } from "../lib/api";
import type { Case } from "../lib/types";
import workspacePreviewImg from "../assets/workspace-preview.png";
import workspaceMediaImg from "../assets/workspace-media-preview.png";

/* ---------------------------------------------------------------------------
 * Brand assets (founder-supplied). Until these files exist locally the site
 * renders the documented temporary layout — unrelated substitutes are never
 * used. Drop the files at these exact paths and set the constants below:
 *   - src/assets/brand/sutryn-logomark.svg  (SUTRYN SVG logomark)
 *   - src/assets/brand/campaign-hero.jpg    (text-free cinematic campaign
 *     photograph — blue-gloved hands, instrument, continuous thread;
 *     >= 1920px wide, subject right / negative space left)
 * ------------------------------------------------------------------------ */
const BRAND_LOGOMARK_SRC: string | null = null; // e.g. new URL("../assets/brand/sutryn-logomark.svg", import.meta.url).href
const BRAND_HERO_SRC: string | null = null; // e.g. new URL("../assets/brand/campaign-hero.jpg", import.meta.url).href

const FOOTER_DISCLOSURE =
  "For research, education and evaluation. Not intended for clinical decision-making. Do not upload identifiable patient data.";

const CHAPTERS = [
  {
    id: "sight",
    label: "SIGHT — Understand.",
    icon: <Eye size={14} />,
    benefit: "Inspect supported procedural observations and their source context.",
  },
  {
    id: "memory",
    label: "MEMORY — Recall.",
    icon: <History size={14} />,
    benefit: "Find an important moment and return to its original evidence.",
  },
  {
    id: "sentinel",
    label: "SENTINEL — Verify.",
    icon: <ShieldCheck size={14} />,
    benefit: "Inspect evidence-backed review checkpoints and human decisions.",
  },
] as const;

export function LandingPage() {
  const [menuOpen, setMenuOpen] = useState(false);
  const [hasExample, setHasExample] = useState(false);
  const reduceMotion = useReducedMotion();

  useEffect(() => {
    document.title = "Sutryn — Surgical intelligence";
    let cancelled = false;
    casesApi
      .list("example")
      .then((rows: Case[]) => {
        if (!cancelled) setHasExample(rows.length > 0);
      })
      .catch(() => {
        if (!cancelled) setHasExample(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const navLinks: { label: string; href?: string; to?: string }[] = [
    { label: "Platform", href: "#platform" },
    { label: "Technology", href: "#technology" },
    { label: "Case Library", to: "/cases" },
  ];

  const entrance = reduceMotion
    ? {}
    : {
        initial: { opacity: 0, y: 18 },
        animate: { opacity: 1, y: 0 },
        transition: { duration: 0.7, ease: [0.22, 1, 0.36, 1] as const },
      };

  return (
    <div className="min-h-screen flex flex-col" style={{ background: "#071015", color: "#EDF5F8", fontFamily: "var(--font-ui)" }}>
      {/* Navigation — compact, logomark + wordmark */}
      <header
        className="fixed top-0 inset-x-0 z-40 border-b"
        style={{ background: "rgba(7, 16, 21, 0.88)", borderColor: "#1D3340", backdropFilter: "blur(10px)" }}
      >
        <div className="max-w-6xl mx-auto px-4 md:px-6 h-14 flex items-center justify-between gap-4">
          <Link to="/" className="flex items-center gap-2.5 no-underline shrink-0" aria-label="Sutryn home">
            {BRAND_LOGOMARK_SRC ? (
              <img src={BRAND_LOGOMARK_SRC} alt="" className="h-6 w-auto" />
            ) : (
              <span
                aria-hidden="true"
                className="inline-flex items-center justify-center h-6 w-6 rounded-md"
                style={{ border: "1.5px solid #47AFC1", color: "#47AFC1", fontFamily: "var(--font-display)", fontSize: 15 }}
              >
                S
              </span>
            )}
            <span style={{ fontFamily: "var(--font-display)", fontSize: 20, letterSpacing: "0.14em", color: "#EDF5F8" }}>
              SUTRYN
            </span>
          </Link>
          <nav className="hidden md:flex items-center gap-6" aria-label="Primary">
            {navLinks.map((l) =>
              l.to ? (
                <Link
                  key={l.label}
                  to={l.to}
                  className="text-[13px] font-medium no-underline transition-colors hover:text-[#EDF5F8] outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1] rounded px-1 py-0.5"
                  style={{ color: "#B9CDD6" }}
                >
                  {l.label}
                </Link>
              ) : (
                <a
                  key={l.label}
                  href={l.href}
                  className="text-[13px] font-medium no-underline transition-colors hover:text-[#EDF5F8] outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1] rounded px-1 py-0.5"
                  style={{ color: "#B9CDD6" }}
                >
                  {l.label}
                </a>
              ),
            )}
          </nav>
          <div className="flex items-center gap-2">
            <Link
              to="/cases"
              className="hidden sm:inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg text-[13px] font-medium no-underline transition-colors hover:bg-[#5AC3D4] outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
              style={{ background: "#47AFC1", color: "#071015" }}
            >
              Open workspace
              <ArrowRight size={14} />
            </Link>
            <button
              type="button"
              className="md:hidden inline-flex items-center justify-center w-9 h-9 rounded-lg cursor-pointer outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
              style={{ background: "transparent", border: "1px solid #1D3340", color: "#B9CDD6" }}
              aria-expanded={menuOpen}
              aria-label={menuOpen ? "Close menu" : "Open menu"}
              onClick={() => setMenuOpen((v) => !v)}
            >
              {menuOpen ? <X size={17} /> : <Menu size={17} />}
            </button>
          </div>
        </div>
        {menuOpen && (
          <div className="md:hidden border-t px-4 py-3 flex flex-col gap-1" style={{ borderColor: "#1D3340" }}>
            {navLinks.map((l) =>
              l.to ? (
                <Link
                  key={l.label}
                  to={l.to}
                  onClick={() => setMenuOpen(false)}
                  className="text-[14px] font-medium no-underline py-2 outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1] rounded"
                  style={{ color: "#B9CDD6" }}
                >
                  {l.label}
                </Link>
              ) : (
                <a
                  key={l.label}
                  href={l.href}
                  onClick={() => setMenuOpen(false)}
                  className="text-[14px] font-medium no-underline py-2 outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1] rounded"
                  style={{ color: "#B9CDD6" }}
                >
                  {l.label}
                </a>
              ),
            )}
            <Link
              to="/cases"
              onClick={() => setMenuOpen(false)}
              className="mt-2 inline-flex items-center justify-center gap-1.5 px-3.5 py-2 rounded-lg text-[13px] font-medium no-underline"
              style={{ background: "#47AFC1", color: "#071015" }}
            >
              Open workspace
              <ArrowRight size={14} />
            </Link>
          </div>
        )}
      </header>

      <main className="flex-1">
        {/* Hero — full-width cinematic composition (temporary layout until the
            founder campaign photograph lands at the documented path). ~85vh,
            dark left negative space for copy, subject space right. */}
        <section
          id="platform"
          className="relative w-full overflow-hidden"
          style={{
            minHeight: "min(86vh, 760px)",
            background: "radial-gradient(120% 90% at 78% 40%, #10212B 0%, #0B171F 46%, #071015 100%)",
          }}
        >
          {BRAND_HERO_SRC && (
            <img
              src={BRAND_HERO_SRC}
              alt="Surgical instrument and gloved hands during a procedure"
              className="absolute inset-0 w-full h-full object-cover"
              style={{ objectPosition: "72% 40%" }}
            />
          )}
          <div
            className="absolute inset-0"
            aria-hidden="true"
            style={{
              background: BRAND_HERO_SRC
                ? "linear-gradient(90deg, rgba(7,16,21,0.94) 0%, rgba(7,16,21,0.82) 34%, rgba(7,16,21,0.28) 68%, rgba(7,16,21,0.12) 100%)"
                : "linear-gradient(90deg, rgba(7,16,21,0.9) 0%, rgba(11,23,31,0.55) 55%, rgba(16,33,43,0.35) 100%)",
            }}
          />
          <div className="relative max-w-6xl mx-auto px-4 md:px-6 flex items-center" style={{ minHeight: "min(86vh, 760px)" }}>
            <motion.div {...entrance} className="max-w-xl flex flex-col gap-5 py-20">
              <span className="text-[11px] font-semibold tracking-[0.24em] uppercase" style={{ color: "#47AFC1" }}>
                Surgical intelligence
              </span>
              <h1
                className="m-0"
                style={{
                  fontFamily: "var(--font-display)",
                  fontSize: "clamp(36px, 5.4vw, 58px)",
                  lineHeight: 1.05,
                  letterSpacing: "-0.01em",
                  fontWeight: 400,
                }}
              >
                The operating room's second sight.
              </h1>
              <p className="m-0 text-[15px] md:text-base leading-relaxed max-w-lg" style={{ color: "#B9CDD6" }}>
                Multimodal intelligence designed to strengthen procedural awareness, preserve surgical
                knowledge and support a safer future for healthcare.
              </p>
              <div className="flex flex-wrap items-center gap-3 pt-1">
                <a
                  href="#intelligence"
                  className="inline-flex items-center gap-1.5 rounded-lg text-[13px] font-medium no-underline transition-colors hover:bg-[#5AC3D4] outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
                  style={{ background: "#47AFC1", color: "#071015", padding: "10px 18px" }}
                >
                  Explore Sutryn
                  <ArrowRight size={14} />
                </a>
                <Link
                  to="/cases"
                  className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-lg text-[13px] font-medium no-underline transition-colors hover:bg-[#152B37] outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
                  style={{ border: "1px solid #2A4A58", color: "#EDF5F8" }}
                >
                  Open workspace
                </Link>
              </div>
            </motion.div>
          </div>
        </section>

        {/* Problem — editorial + WHO figures */}
        <section className="max-w-6xl mx-auto px-4 md:px-6 py-14 md:py-20 border-t" style={{ borderColor: "#132733" }}>
          <h2
            className="m-0 max-w-3xl"
            style={{ fontFamily: "var(--font-display)", fontSize: "clamp(26px, 3.6vw, 38px)", lineHeight: 1.16, fontWeight: 400 }}
          >
            Surgery can last hours. A critical moment can last seconds.
          </h2>
          <p className="mt-4 mb-10 text-[15px] max-w-2xl leading-relaxed" style={{ color: "#B9CDD6" }}>
            Important procedural knowledge can become fragmented across recordings, documentation and human
            recollection. Sutryn is designed to keep that knowledge connected, accessible and reviewable.
          </p>
          <div className="grid sm:grid-cols-2 gap-10 md:gap-16 max-w-3xl">
            <div className="flex flex-col gap-2">
              <span
                className="tabular-nums"
                style={{ fontFamily: "var(--font-display)", fontSize: "clamp(44px, 6vw, 72px)", lineHeight: 1, color: "#EDF5F8" }}
              >
                300M+
              </span>
              <span className="text-[13px] leading-snug max-w-[240px]" style={{ color: "#B9CDD6" }}>
                Surgical procedures performed worldwide annually.
              </span>
            </div>
            <div className="flex flex-col gap-2">
              <span
                className="tabular-nums"
                style={{ fontFamily: "var(--font-display)", fontSize: "clamp(44px, 6vw, 72px)", lineHeight: 1, color: "#47AFC1" }}
              >
                10%
              </span>
              <span className="text-[13px] leading-snug max-w-[240px]" style={{ color: "#B9CDD6" }}>
                Approximately the share of reported preventable patient harm occurring in surgical settings.
              </span>
            </div>
          </div>
          <a
            href="https://www.who.int/news-room/fact-sheets/detail/patient-safety"
            target="_blank"
            rel="noreferrer noopener"
            className="inline-block mt-4 text-xs no-underline hover:underline outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1] rounded"
            style={{ color: "#7FA1B0" }}
          >
            Source: World Health Organization — Patient safety fact sheet
          </a>
          <div className="mt-12 flex items-stretch gap-0 overflow-x-auto pb-2" aria-hidden="true">
            {["Recording", "Moments", "Context", "Review", "Knowledge"].map((stage, i) => (
              <div key={stage} className="flex items-center shrink-0">
                <span
                  className="px-4 py-2 text-[12px] tracking-wide whitespace-nowrap"
                  style={{
                    color: i === 0 ? "#47AFC1" : "#B9CDD6",
                    borderTop: "1px solid #132733",
                    borderBottom: "1px solid #132733",
                    borderLeft: i === 0 ? "none" : "1px dashed #2A4A58",
                  }}
                >
                  {stage}
                </span>
                {i < 4 && <ArrowRight size={12} style={{ color: "#2A4A58", margin: "0 6px" }} />}
              </div>
            ))}
          </div>
        </section>

        {/* Connected intelligence — capability chapters over approved media */}
        <section
          id="intelligence"
          className="max-w-6xl mx-auto px-4 md:px-6 py-14 md:py-20 border-t scroll-mt-14"
          style={{ borderColor: "#132733" }}
        >
          <h2
            className="m-0 mb-10"
            style={{ fontFamily: "var(--font-display)", fontSize: "clamp(26px, 3.6vw, 38px)", fontWeight: 400 }}
          >
            One procedure. Three dimensions of intelligence.
          </h2>
          <div className="grid md:grid-cols-3 gap-8 md:gap-10">
            {CHAPTERS.map((ch) => (
              <motion.div
                key={ch.id}
                {...(reduceMotion
                  ? {}
                  : {
                      initial: { opacity: 0, y: 14 },
                      whileInView: { opacity: 1, y: 0 },
                      viewport: { once: true, margin: "-80px" },
                      transition: { duration: 0.55, ease: [0.22, 1, 0.36, 1] as const },
                    })}
                className="flex flex-col gap-3"
              >
                <div className="flex items-center gap-2.5">
                  <span style={{ color: "#47AFC1" }}>{ch.icon}</span>
                  <span className="text-[13px] font-semibold tracking-[0.14em]" style={{ color: "#EDF5F8" }}>
                    {ch.label}
                  </span>
                </div>
                <p className="m-0 text-[14px] leading-relaxed" style={{ color: "#B9CDD6" }}>
                  {ch.benefit}
                </p>
              </motion.div>
            ))}
          </div>

          {/* Demonstration media: approved permissioned footage only. Until a
              dataset is approved, present the campaign imagery and a concise
              capability explanation — synthetic test cards never dominate. */}
          <div className="mt-10 rounded-2xl overflow-hidden" style={{ background: "#0B171F", border: "1px solid #2A4A58" }}>
            <div className="grid md:grid-cols-2">
              <div
                className="relative min-h-[260px]"
                style={{ background: "radial-gradient(110% 130% at 30% 30%, #10212B 0%, #0B171F 55%, #071015 100%)" }}
              >
                {BRAND_HERO_SRC && (
                  <img
                    src={BRAND_HERO_SRC}
                    alt="Surgical instrument detail"
                    className="absolute inset-0 w-full h-full object-cover"
                    style={{ objectPosition: "60% 45%" }}
                  />
                )}
              </div>
              <div className="p-6 md:p-8 flex flex-col gap-4 justify-center">
                <p className="m-0 text-[14px] leading-relaxed" style={{ color: "#B9CDD6" }}>
                  Sutryn works across the full arc of a recorded session: procedural observations with
                  source-linked context, case-bounded retrieval that returns to the exact moment, and
                  evidence-backed checkpoints that keep human judgment in control.
                </p>
                <p className="m-0 text-[13px] leading-relaxed" style={{ color: "#7FA1B0" }}>
                  The interactive demonstration runs on an explicitly approved example dataset. Recordings
                  and cases you add stay private to your workspace.
                </p>
                {hasExample && (
                  <Link
                    to="/cases"
                    className="inline-flex items-center gap-1.5 text-[13px] font-medium no-underline hover:underline outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1] rounded w-fit"
                    style={{ color: "#47AFC1" }}
                  >
                    View the example in the workspace
                    <ArrowRight size={13} />
                  </Link>
                )}
              </div>
            </div>
          </div>
        </section>

        {/* Workflow — BEFORE / DURING / AFTER */}
        <section
          id="technology"
          className="max-w-6xl mx-auto px-4 md:px-6 py-14 md:py-20 border-t scroll-mt-14"
          style={{ borderColor: "#132733" }}
        >
          <h2
            className="m-0 mb-10"
            style={{ fontFamily: "var(--font-display)", fontSize: "clamp(26px, 3.6vw, 38px)", fontWeight: 400 }}
          >
            One continuous experience — before, during and after.
          </h2>
          <div className="flex flex-col gap-10">
            {[
              {
                phase: "BEFORE",
                title: "Prepare with context.",
                line: "Case briefing, preparation objectives and relevant reference information.",
                img: workspacePreviewImg,
                alt: "Sutryn case library workspace",
              },
              {
                phase: "DURING",
                title: "Stay connected to what matters.",
                line: "Procedural observations, source-linked memory, anatomical context and conversational workspace interaction on recorded sessions.",
                img: workspaceMediaImg,
                alt: "Sutryn review stage with source footage and evidence",
              },
              {
                phase: "AFTER",
                title: "Turn experience into knowledge.",
                line: "Captured evidence, human-reviewed checkpoints and persistent session reports.",
                img: workspacePreviewImg,
                alt: "Sutryn session report and review records",
              },
            ].map((step, i) => (
              <div
                key={step.phase}
                className={`grid md:grid-cols-2 gap-6 md:gap-10 items-center ${i % 2 === 1 ? "md:[&>*:first-child]:order-2" : ""}`}
              >
                <img src={step.img} alt={step.alt} loading="lazy" className="w-full rounded-xl" style={{ border: "1px solid #1D3340" }} />
                <div className="flex flex-col gap-2.5">
                  <span className="text-[11px] font-semibold tracking-[0.24em] uppercase" style={{ color: "#47AFC1" }}>
                    {step.phase}
                  </span>
                  <span style={{ fontFamily: "var(--font-display)", fontSize: "clamp(20px, 2.6vw, 28px)", color: "#EDF5F8" }}>
                    {step.title}
                  </span>
                  <p className="m-0 text-[14px] leading-relaxed max-w-md" style={{ color: "#B9CDD6" }}>
                    {step.line}
                  </p>
                </div>
              </div>
            ))}
          </div>
          <p className="mt-8 m-0 text-[13px] max-w-2xl leading-relaxed" style={{ color: "#7FA1B0" }}>
            Today Sutryn operates on recorded sessions for review and education. Real-time operating-room
            assistance is our broader development direction and is not claimed as currently available.
          </p>
        </section>

        {/* Closing brand statement — full-width editorial */}
        <section
          className="w-full py-24 md:py-32 border-t"
          style={{ borderColor: "#132733", background: "radial-gradient(110% 120% at 50% 100%, #10212B 0%, #071015 70%)" }}
        >
          <div className="max-w-4xl mx-auto px-4 md:px-6 text-center flex flex-col items-center gap-6">
            <h2
              className="m-0"
              style={{ fontFamily: "var(--font-display)", fontSize: "clamp(28px, 4.2vw, 46px)", lineHeight: 1.14, fontWeight: 400, color: "#EDF5F8" }}
            >
              What is learned in one operating room should have the potential to benefit the next.
            </h2>
            <p className="m-0 text-[14px] tracking-wide" style={{ color: "#B9CDD6" }}>
              Preserving knowledge. Strengthening awareness. Building toward safer surgery.
            </p>
            <Link
              to="/cases"
              className="inline-flex items-center gap-1.5 rounded-lg text-[14px] font-medium no-underline transition-colors hover:bg-[#5AC3D4] outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
              style={{ background: "#47AFC1", color: "#071015", padding: "11px 22px" }}
            >
              Open workspace
              <ArrowRight size={15} />
            </Link>
          </div>
        </section>
      </main>

      {/* Footer */}
      <footer className="border-t" style={{ borderColor: "#132733" }}>
        <div className="max-w-6xl mx-auto px-4 md:px-6 py-6 flex flex-col gap-2">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <span className="flex items-center gap-2">
              {BRAND_LOGOMARK_SRC && <img src={BRAND_LOGOMARK_SRC} alt="" className="h-5 w-auto" />}
              <span style={{ fontFamily: "var(--font-display)", fontSize: 16, letterSpacing: "0.14em", color: "#EDF5F8" }}>
                SUTRYN
              </span>
            </span>
            <div className="flex items-center gap-4">
              <Link to="/cases" className="text-xs no-underline" style={{ color: "#B9CDD6" }}>
                Case Library
              </Link>
              <a href="#platform" className="text-xs no-underline" style={{ color: "#B9CDD6" }}>
                Platform
              </a>
            </div>
          </div>
          <p className="m-0 text-xs leading-relaxed" style={{ color: "#7FA1B0" }}>
            {FOOTER_DISCLOSURE}
          </p>
          <p className="m-0 text-[11px]" style={{ color: "#7FA1B0" }}>
            Reference anatomy: BodyParts3D/Anatomography, DBCLS — CC BY 4.0.
          </p>
        </div>
      </footer>
    </div>
  );
}

export default LandingPage;
