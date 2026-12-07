import { useEffect, useRef } from "react";
import { X } from "lucide-react";

/**
 * DrawerShell — right-side overlay panel shared by Briefing and Report drawers.
 * Surgical Radiography styling; Esc + backdrop close; focus moves to the close
 * button on open and returns to the previous focus on close.
 */
export function DrawerShell({
  title,
  subtitle,
  open,
  onClose,
  children,
  width = "460px",
}: {
  title: string;
  subtitle?: string;
  open: boolean;
  onClose: () => void;
  children: React.ReactNode;
  width?: string;
}) {
  const closeRef = useRef<HTMLButtonElement>(null);
  const restoreRef = useRef<HTMLElement | null>(null);

  useEffect(() => {
    if (!open) return;
    restoreRef.current = document.activeElement as HTMLElement | null;
    closeRef.current?.focus();
    // Lock background page scroll while the drawer is open (prevents the
    // horizontal scrollbar bleed-through seen on narrow viewports).
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = prevOverflow;
      restoreRef.current?.focus?.();
    };
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 flex justify-end" role="dialog" aria-modal="true" aria-label={title}>
      <div
        className="absolute inset-0"
        style={{ background: "rgba(4, 12, 17, 0.55)" }}
        onClick={onClose}
        aria-hidden="true"
      />
      <div
        className="relative h-full flex flex-col shadow-2xl"
        style={{
          width: "100%",
          maxWidth: width,
          background: "var(--rad-surface, #0C1C26)",
          borderLeft: "1px solid var(--rad-border, #1D3340)",
        }}
      >
        <div
          className="flex items-start justify-between gap-3 px-4 py-3.5 border-b shrink-0"
          style={{ borderColor: "var(--rad-border, #1D3340)" }}
        >
          <div className="min-w-0">
            <h2
              className="m-0 text-sm font-semibold truncate"
              style={{ color: "var(--rad-ink, #E7F0F4)", letterSpacing: "-0.01em" }}
            >
              {title}
            </h2>
            {subtitle && (
              <p className="m-0 mt-0.5 text-xs truncate" style={{ color: "var(--rad-ink-muted, #7FA1B0)" }}>
                {subtitle}
              </p>
            )}
          </div>
          <button
            ref={closeRef}
            type="button"
            onClick={onClose}
            aria-label="Close panel"
            className="inline-flex items-center justify-center w-7 h-7 rounded-lg cursor-pointer transition-colors hover:bg-[#152B37] outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1] shrink-0"
            style={{ background: "transparent", border: "1px solid var(--rad-border, #1D3340)", color: "var(--rad-ink-secondary, #B9CDD6)" }}
          >
            <X size={14} />
          </button>
        </div>
        <div className="flex-1 overflow-y-auto px-4 py-4 flex flex-col gap-4">{children}</div>
      </div>
    </div>
  );
}
