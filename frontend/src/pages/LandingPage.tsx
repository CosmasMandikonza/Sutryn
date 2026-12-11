import { lazy, Suspense, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  ArrowRight,
  Eye,
  Film,
  History,
  Lightbulb,
  Menu,
  ShieldCheck,
  X,
} from "lucide-react";
import { casesApi } from "../lib/api";
import type { AnatomyAssetManifest, Case } from "../lib/types";

const AnatomyStage = lazy(() =>
  import("../components/workspace/AnatomyStage").then((m) => ({ default: m.AnatomyStage })),
);
const ProductStage = lazy(() =>
  import("../components/landing/ProductStage").then((m) => ({ default: m.ProductStage })),
);

const FOOTER_DISCLOSURE =
  "For research, education and evaluation. Not intended for clinical decision-making. Do not upload identifiable patient data.";

function useExampleCase() {
  const [example, setExample] = useState<Case | null>(null);
  const [checked, setChecked] = useState(false);
  useEffect(() => {
    let cancelled = false;
    casesApi
      .list("example")
      .then((rows) => {
        if (!cancelled) {
          setExample(rows[0] ?? null);
          setChecked(true);
        }
      })
      .catch(() => {
        if (!cancelled) setChecked(true);
      });
    return () => {
      cancelled = true;
    };
  }, []);
  return { example, checked };
}

function useAnatomyManifest(enabled: boolean) {
  const [manifest, setManifest] = useState<AnatomyAssetManifest | null>(null);
  useEffect(() => {
    if (!enabled) return;
    let cancelled = false;
    fetch("/anatomy/manifest.json")
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error("unavailable"))))
      .then((m) => {
        if (!cancelled) setManifest(m);
      })
      .catch(() => {
        /* poster fallback */
      });
    return () => {
      cancelled = true;
    };
  }, [enabled]);
  return manifest;
}

export function LandingPage() {
  const [menuOpen, setMenuOpen] = useState(false);
  const { example, checked } = useExampleCase();
  const anatomyManifest = useAnatomyManifest(true);

  useEffect(() => {
    document.title = "Sutryn — The operating room's second sight";
  }, []);

  const navLinks: { label: string; href?: string; to?: string }[] = [
    { label: "Platform", href: "#platform" },
    { label: "Technology", href: "#technology" },
    { label: "Case Library", to: "/cases" },
  ];

  return (
    <div
      className="min-h-screen flex flex-col"
      style={{ background: "var(--rad-canvas, #04080C)", color: "var(--rad-ink, #E7F0F4)", fontFamily: "var(--font-ui)" }}
    >
      {/* Navigation */}
      <header
        className="sticky top-0 z-40 border-b"
        style={{ background: "rgba(4, 8, 12, 0.9)", borderColor: "var(--rad-border, #1D3340)", backdropFilter: "blur(8px)" }}
      >
        <div className="max-w-6xl mx-auto px-4 md:px-6 h-14 flex items-center justify-between gap-4">
          <Link to="/" className="no-underline shrink-0" aria-label="Sutryn home">
            <span
              style={{
                fontFamily: "var(--font-serif, Georgia, serif)",
                fontSize: 21,
                letterSpacing: "0.01em",
                color: "var(--rad-ink, #E7F0F4)",
              }}
            >
              Sutryn
            </span>
          </Link>
          <nav className="hidden md:flex items-center gap-6" aria-label="Primary">
            {navLinks.map((l) =>
              l.to ? (
                <Link
                  key={l.label}
                  to={l.to}
                  className="text-[13px] font-medium no-underline transition-colors hover:text-[#EDF5F8] outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1] rounded px-1 py-0.5"
                  style={{ color: "var(--rad-ink-secondary, #B9CDD6)" }}
                >
                  {l.label}
                </Link>
              ) : (
                <a
                  key={l.label}
                  href={l.href}
                  className="text-[13px] font-medium no-underline transition-colors hover:text-[#EDF5F8] outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1] rounded px-1 py-0.5"
                  style={{ color: "var(--rad-ink-secondary, #B9CDD6)" }}
                >
                  {l.label}
                </a>
              ),
            )}
          </nav>
          <div className="flex items-center gap-2">
            <Link
              to="/cases"
              className="hidden sm:inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg text-[13px] font-medium no-underline transition-colors hover:bg-[#164B5A] outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
              style={{ background: "var(--rad-accent, #2A7A8F)", color: "#E7F0F4" }}
            >
              Open workspace
              <ArrowRight size={14} />
            </Link>
            <button
              type="button"
              className="md:hidden inline-flex items-center justify-center w-9 h-9 rounded-lg cursor-pointer outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
              style={{ background: "transparent", border: "1px solid var(--rad-border, #1D3340)", color: "var(--rad-ink-secondary)" }}
              aria-expanded={menuOpen}
              aria-label={menuOpen ? "Close menu" : "Open menu"}
              onClick={() => setMenuOpen((v) => !v)}
            >
              {menuOpen ? <X size={17} /> : <Menu size={17} />}
            </button>
          </div>
        </div>
        {menuOpen && (
          <div className="md:hidden border-t px-4 py-3 flex flex-col gap-1" style={{ borderColor: "var(--rad-border, #1D3340)" }}>
            {navLinks.map((l) =>
              l.to ? (
                <Link
                  key={l.label}
                  to={l.to}
                  onClick={() => setMenuOpen(false)}
                  className="text-[14px] font-medium no-underline py-2 outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1] rounded"
                  style={{ color: "var(--rad-ink-secondary, #B9CDD6)" }}
                >
                  {l.label}
                </Link>
              ) : (
                <a
                  key={l.label}
                  href={l.href}
                  onClick={() => setMenuOpen(false)}
                  className="text-[14px] font-medium no-underline py-2 outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1] rounded"
                  style={{ color: "var(--rad-ink-secondary, #B9CDD6)" }}
                >
                  {l.label}
                </a>
              ),
            )}
            <Link
              to="/cases"
              onClick={() => setMenuOpen(false)}
              className="mt-2 inline-flex items-center justify-center gap-1.5 px-3.5 py-2 rounded-lg text-[13px] font-medium no-underline"
              style={{ background: "var(--rad-accent, #2A7A8F)", color: "#E7F0F4" }}
            >
              Open workspace
              <ArrowRight size={14} />
            </Link>
          </div>
        )}
      </header>

      <main className="flex-1">
        {/* Section A — Signature hero */}
        <section
          id="platform"
          className="max-w-6xl mx-auto px-4 md:px-6 pt-14 md:pt-20 pb-10 md:pb-16 grid md:grid-cols-[minmax(0,5fr)_minmax(0,6fr)] gap-8 md:gap-12 items-center scroll-mt-14"
        >
          <div className="flex flex-col gap-5">
            <h1
              className="m-0"
              style={{
                fontFamily: "var(--font-serif, Georgia, serif)",
                fontSize: "clamp(34px, 5vw, 52px)",
                lineHeight: 1.08,
                letterSpacing: "-0.02em",
                fontWeight: 500,
              }}
            >
              The operating room's second sight.
            </h1>
            <p className="m-0 text-[15px] md:text-base leading-relaxed max-w-md" style={{ color: "var(--rad-ink-secondary, #B9CDD6)" }}>
              A surgical intelligence platform connecting procedural understanding, visual evidence and
              anatomical context in one continuous workspace.
            </p>
            <div className="flex flex-wrap items-center gap-3">
              <a
                href="#intelligence"
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg text-[13px] font-medium no-underline transition-colors hover:bg-[#164B5A] outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
                style={{ background: "var(--rad-accent, #2A7A8F)", color: "#E7F0F4" }}
              >
                Explore platform
                <ArrowRight size={14} />
              </a>
              <Link
                to="/cases"
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg text-[13px] font-medium no-underline transition-colors hover:bg-[#152B37] outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
                style={{ border: "1px solid var(--rad-border, #1D3340)", color: "var(--rad-ink-secondary, #B9CDD6)" }}
              >
                Open workspace
              </Link>
            </div>
          </div>

          {/* Anatomy stage — the real licensed reference assets */}
          <div
            className="rounded-2xl overflow-hidden"
            style={{ background: "rgba(7, 16, 21, 0.92)", border: "1px solid var(--rad-border-strong, #2A4A58)" }}
          >
            <div className="px-4 md:px-5 pt-3.5 pb-2 flex items-center justify-between gap-2">
              <span className="text-[11px] font-semibold tracking-wider uppercase" style={{ color: "var(--rad-ink-muted, #7FA1B0)" }}>
                Reference anatomy — interactive
              </span>
              <span className="text-[11px]" style={{ color: "var(--rad-ink-muted, #7FA1B0)" }}>
                Select a structure below
              </span>
            </div>
            {anatomyManifest ? (
              <Suspense
                fallback={
                  <div className="aspect-[4/3] flex items-center justify-center" style={{ background: "#04080C" }}>
                    <span className="text-xs" style={{ color: "var(--rad-ink-muted)" }}>
                      Preparing reference viewer…
                    </span>
                  </div>
                }
              >
                <AnatomyStage manifest={anatomyManifest} />
              </Suspense>
            ) : (
              <div
                className="aspect-[4/3] flex flex-col items-center justify-center gap-2"
                style={{ background: "#04080C" }}
                aria-label="Reference anatomy viewer unavailable"
              >
                <Eye size={22} style={{ color: "var(--rad-ink-muted)" }} />
                <p className="m-0 text-sm" style={{ color: "var(--rad-ink-muted)" }}>
                  Reference anatomy viewer needs WebGL.
                </p>
                <p className="m-0 text-xs" style={{ color: "var(--rad-ink-muted)" }}>
                  BodyParts3D/Anatomography (DBCLS), CC BY 4.0.
                </p>
              </div>
            )}
          </div>
        </section>

        {/* Section B — The problem */}
        <section
          className="max-w-6xl mx-auto px-4 md:px-6 py-10 md:py-16 border-t"
          style={{ borderColor: "var(--rad-border, #1D3340)" }}
        >
          <h2
            className="m-0 max-w-2xl"
            style={{ fontFamily: "var(--font-serif, Georgia, serif)", fontSize: "clamp(24px, 3.4vw, 34px)", lineHeight: 1.18, fontWeight: 500 }}
          >
            Surgery unfolds in moments. Understanding shouldn't disappear with them.
          </h2>
          <p className="mt-3 mb-8 text-[15px] max-w-2xl leading-relaxed" style={{ color: "var(--rad-ink-secondary, #B9CDD6)" }}>
            A recording is made, a few moments matter, and the reasoning behind them scatters across files,
            notes and memory. Sutryn keeps those moments connected to what was seen, said and decided — in
            one reviewable place.
          </p>
          <ol className="m-0 p-0 list-none grid grid-cols-2 md:grid-cols-4 gap-3" aria-label="From recording to understanding">
            {[
              { icon: <Film size={16} />, label: "Recording", line: "A training session is captured." },
              { icon: <Eye size={16} />, label: "Moments", line: "Source-linked observations mark what changed." },
              { icon: <Lightbulb size={16} />, label: "Context", line: "Moments gain procedural context." },
              { icon: <History size={16} />, label: "Understanding", line: "Anyone can return, question and review." },
            ].map((step, i) => (
              <li
                key={step.label}
                className="flex flex-col gap-2 p-4 rounded-xl"
                style={{ background: "rgba(7, 16, 21, 0.92)", border: "1px solid var(--rad-border, #1D3340)" }}
              >
                <div className="flex items-center gap-2">
                  <span style={{ color: "var(--rad-accent-text, #6FC3D4)" }}>{step.icon}</span>
                  <span className="text-[11px] tabular-nums" style={{ color: "var(--rad-ink-muted, #7FA1B0)", fontFamily: "var(--font-mono)" }}>
                    0{i + 1}
                  </span>
                </div>
                <span className="text-[14px] font-semibold" style={{ color: "var(--rad-ink, #E7F0F4)" }}>
                  {step.label}
                </span>
                <span className="text-[13px] leading-snug" style={{ color: "var(--rad-ink-secondary, #B9CDD6)" }}>
                  {step.line}
                </span>
              </li>
            ))}
          </ol>
        </section>

        {/* Sections C + D — Connected intelligence stage & evidence journey */}
        <section
          id="intelligence"
          className="max-w-6xl mx-auto px-4 md:px-6 py-10 md:py-16 border-t scroll-mt-14"
          style={{ borderColor: "var(--rad-border, #1D3340)" }}
        >
          <div className="flex flex-wrap items-end justify-between gap-3 mb-6">
            <h2
              className="m-0"
              style={{ fontFamily: "var(--font-serif, Georgia, serif)", fontSize: "clamp(24px, 3.4vw, 34px)", fontWeight: 500 }}
            >
              One stage. Three ways in.
            </h2>
            <span className="text-[13px]" style={{ color: "var(--rad-ink-muted, #7FA1B0)" }}>
              The product running on a stored example case — nothing staged.
            </span>
          </div>
          {checked && example ? (
            <ProductStage caseId={example.id} caseTitle={example.title} />
          ) : checked ? (
            <div
              className="rounded-2xl px-5 py-8 text-center text-[14px]"
              style={{ background: "rgba(7, 16, 21, 0.92)", border: "1px solid var(--rad-border, #1D3340)", color: "var(--rad-ink-muted, #7FA1B0)" }}
            >
              No example case is configured right now. Open the workspace to run the platform on your own
              recordings.
            </div>
          ) : (
            <div
              className="rounded-2xl px-5 py-10 text-center"
              style={{ background: "rgba(7, 16, 21, 0.92)", border: "1px solid var(--rad-border, #1D3340)" }}
            >
              <span className="text-sm" style={{ color: "var(--rad-ink-muted)" }}>
                Loading example…
              </span>
            </div>
          )}
        </section>

        {/* Section E — Applications, vision, closing CTA */}
        <section
          id="technology"
          className="max-w-6xl mx-auto px-4 md:px-6 py-10 md:py-16 border-t scroll-mt-14"
          style={{ borderColor: "var(--rad-border, #1D3340)" }}
        >
          <div className="grid sm:grid-cols-2 md:grid-cols-3 gap-3 mb-12">
            {[
              {
                icon: <Film size={15} />,
                title: "Surgical education & procedural review",
                line: "Turn recorded practice sessions into reviewable, evidence-linked learning material.",
              },
              {
                icon: <History size={15} />,
                title: "Evidence retrieval & knowledge retention",
                line: "Ask a case for a moment and return to the exact second it happened.",
              },
              {
                icon: <ShieldCheck size={15} />,
                title: "Human-reviewed understanding",
                line: "Educators confirm or question what the record shows — judgment stays with people.",
              },
            ].map((app) => (
              <div
                key={app.title}
                className="rounded-xl p-5 flex flex-col gap-2"
                style={{ background: "rgba(7, 16, 21, 0.92)", border: "1px solid var(--rad-border, #1D3340)" }}
              >
                <span style={{ color: "var(--rad-accent-text, #6FC3D4)" }}>{app.icon}</span>
                <span className="text-[14px] font-semibold" style={{ color: "var(--rad-ink, #E7F0F4)" }}>
                  {app.title}
                </span>
                <span className="text-[13px] leading-snug" style={{ color: "var(--rad-ink-secondary, #B9CDD6)" }}>
                  {app.line}
                </span>
              </div>
            ))}
          </div>
          <div
            className="rounded-2xl px-6 md:px-10 py-10 flex flex-col items-center text-center gap-5"
            style={{ background: "rgba(7, 16, 21, 0.92)", border: "1px solid var(--rad-border-strong, #2A4A58)" }}
          >
            <h2
              className="m-0"
              style={{ fontFamily: "var(--font-serif, Georgia, serif)", fontSize: "clamp(26px, 3.6vw, 38px)", fontWeight: 500 }}
            >
              See every moment in context.
            </h2>
            <p className="m-0 max-w-xl text-[14px] leading-relaxed" style={{ color: "var(--rad-ink-secondary, #B9CDD6)" }}>
              Real-time operating-room intelligence is the direction of this work; today Sutryn runs as a
              review workspace on recorded sessions. Start with your own training recordings.
            </p>
            <Link
              to="/cases"
              className="inline-flex items-center gap-1.5 rounded-lg text-[14px] font-medium no-underline transition-colors hover:bg-[#164B5A] outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
              style={{ background: "var(--rad-accent, #2A7A8F)", color: "#E7F0F4", padding: "10px 18px" }}
            >
              Open workspace
              <ArrowRight size={15} />
            </Link>
          </div>
        </section>
      </main>

      {/* Footer with concise current-use disclosure + factual data attribution */}
      <footer className="border-t mt-4" style={{ borderColor: "var(--rad-border, #1D3340)" }}>
        <div className="max-w-6xl mx-auto px-4 md:px-6 py-6 flex flex-col gap-2">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <span style={{ fontFamily: "var(--font-serif, Georgia, serif)", fontSize: 17, color: "var(--rad-ink, #E7F0F4)" }}>
              Sutryn
            </span>
            <div className="flex items-center gap-4">
              <Link to="/cases" className="text-xs no-underline" style={{ color: "var(--rad-ink-secondary, #B9CDD6)" }}>
                Case Library
              </Link>
              <a href="#platform" className="text-xs no-underline" style={{ color: "var(--rad-ink-secondary, #B9CDD6)" }}>
                Platform
              </a>
            </div>
          </div>
          <p className="m-0 text-xs leading-relaxed" style={{ color: "var(--rad-ink-muted, #7FA1B0)" }}>
            {FOOTER_DISCLOSURE}
          </p>
          <p className="m-0 text-[11px]" style={{ color: "var(--rad-ink-muted, #7FA1B0)" }}>
            Reference anatomy: BodyParts3D/Anatomography, DBCLS — CC BY 4.0. Example recordings shown on
            this page are documented training fixtures with recorded provenance.
          </p>
        </div>
      </footer>
    </div>
  );
}

export default LandingPage;
