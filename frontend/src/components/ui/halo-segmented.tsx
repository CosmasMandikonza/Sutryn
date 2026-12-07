/**
 * Cult UI — Halo Segmented (source-verified & adapted for Sutryn Surgical Radiography workspace)
 *
 * Official source inspected: https://www.cult-ui.com/docs/components/halo-segmented
 * Registry payload fetched:  https://www.cult-ui.com/r/halo-segmented.json
 * License / Tier:            Free component in Cult UI registry
 * Real dependencies used:    @base-ui/react (Toggle, ToggleGroup), motion (motion/react)
 *
 * Explicit Sutryn adaptation:
 * - Preserved: @base-ui/react ToggleGroup/Toggle accessible single-select semantics,
 *   keyboard navigation, ResizeObserver thumb tracking, motion layoutSpring
 *   (bounce: 0.12, damping: 34, stiffness: 420), and useReducedMotion().
 * - Removed: perpetual animated neon rainbow blob gradients (#ff0080/#f9cb28/#00d4ff)
 *   per docs/design/COMPONENT_SELECTION_AND_SCREEN_BLUEPRINT.md.
 * - Bound: surface, border, sliding thumb, and focus-visible ring to Surgical Radiography tokens.
 */
import {
  useCallback,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { Toggle } from "@base-ui/react/toggle";
import { ToggleGroup } from "@base-ui/react/toggle-group";
import { motion, useReducedMotion } from "motion/react";

import { cn } from "../../lib/utils";

const layoutSpring = {
  type: "spring" as const,
  bounce: 0.12,
  damping: 34,
  stiffness: 420,
};

export interface HaloSegmentedItem {
  value: string;
  label: ReactNode;
  disabled?: boolean;
}

export interface HaloSegmentedProps {
  items: HaloSegmentedItem[];
  value?: string;
  defaultValue?: string;
  onValueChange?: (next: string) => void;
  className?: string;
  disabled?: boolean;
  ariaLabel?: string;
}

export function HaloSegmented({
  items,
  value: valueProp,
  defaultValue,
  onValueChange,
  className,
  disabled = false,
  ariaLabel = "Inspector view",
}: HaloSegmentedProps) {
  const reduceMotion = useReducedMotion() ?? false;
  const trackRef = useRef<HTMLDivElement>(null);
  const itemRefs = useRef<Map<string, HTMLButtonElement>>(new Map());
  const [thumb, setThumb] = useState({ x: 0, width: 0 });

  const isControlled = valueProp !== undefined;
  const [uncontrolled, setUncontrolled] = useState(
    defaultValue ?? items[0]?.value ?? "",
  );
  const selected = isControlled ? (valueProp ?? "") : uncontrolled;

  const setSelected = useCallback(
    (next: string) => {
      if (!isControlled) {
        setUncontrolled(next);
      }
      onValueChange?.(next);
    },
    [isControlled, onValueChange],
  );

  const groupValue = useMemo(() => (selected ? [selected] : []), [selected]);

  const measureThumb = useCallback(() => {
    const track = trackRef.current;
    const active = selected ? itemRefs.current.get(selected) : undefined;
    if (!(track && active)) {
      setThumb({ x: 0, width: 0 });
      return;
    }
    const tr = track.getBoundingClientRect();
    const br = active.getBoundingClientRect();
    setThumb({
      x: br.left - tr.left,
      width: br.width,
    });
  }, [selected]);

  useLayoutEffect(() => {
    measureThumb();
  }, [measureThumb]);

  useLayoutEffect(() => {
    const track = trackRef.current;
    if (!track || typeof ResizeObserver === "undefined") {
      return;
    }
    const ro = new ResizeObserver(() => measureThumb());
    ro.observe(track);
    return () => ro.disconnect();
  }, [measureThumb]);

  return (
    <div
      className={cn("relative flex w-full max-w-full rounded-xl p-1", className)}
      style={{
        background: "rgba(7, 16, 21, 0.9)",
        border: "1px solid var(--rad-border)",
      }}
    >
      <div className="relative flex-1" ref={trackRef}>
        <motion.div
          animate={{
            x: thumb.width > 0 ? thumb.x : 0,
            width: thumb.width,
          }}
          aria-hidden
          className="pointer-events-none absolute top-0 bottom-0 left-0 rounded-lg"
          style={{
            background: "var(--rad-surface-elevated)",
            border: "1px solid var(--rad-border-strong)",
            boxShadow:
              "0 1px 6px rgba(0, 0, 0, 0.45), inset 0 1px 0 rgba(136, 217, 230, 0.16)",
          }}
          initial={false}
          transition={reduceMotion ? { duration: 0 } : layoutSpring}
        />

        <ToggleGroup
          aria-label={ariaLabel}
          className="relative z-10 flex min-w-0 w-full gap-0"
          disabled={disabled}
          multiple={false}
          onValueChange={(next) => {
            const first = next[0];
            if (typeof first === "string") {
              setSelected(first);
            }
          }}
          value={groupValue}
        >
          {items.map((item) => {
            const isActive = selected === item.value;
            return (
              <Toggle
                className={cn(
                  "relative flex min-h-9 min-w-0 flex-1 items-center justify-center gap-1 rounded-lg px-1.5 py-1.5",
                  "text-[12.5px] font-medium tracking-tight antialiased cursor-pointer",
                  "outline-none transition-colors duration-150 ease-out",
                  "hover:text-[#EDF5F8] focus-visible:ring-2 focus-visible:ring-[#47AFC1]/70 focus-visible:ring-offset-1 focus-visible:ring-offset-[#071015]",
                  "disabled:pointer-events-none disabled:opacity-45",
                )}
                style={{
                  color: isActive ? "var(--rad-ink)" : "var(--rad-ink-muted)",
                }}
                disabled={item.disabled}
                key={item.value}
                ref={(el) => {
                  if (el) {
                    itemRefs.current.set(item.value, el);
                  } else {
                    itemRefs.current.delete(item.value);
                  }
                }}
                value={item.value}
              >
                {item.label}
              </Toggle>
            );
          })}
        </ToggleGroup>
      </div>
    </div>
  );
}
