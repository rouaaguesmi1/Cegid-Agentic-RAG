"use client";
import { useEffect, useLayoutEffect, useRef } from "react";

const FOCUSABLE =
  'a[href], button:not([disabled]), textarea:not([disabled]), input:not([disabled]):not([type="hidden"]), ' +
  'select:not([disabled]), [tabindex]:not([tabindex="-1"])';

/**
 * Modal dialog behaviour: focus moves into the dialog, Tab stays inside it,
 * Escape closes it (unless `preventClose`), and focus returns to the element
 * that opened it. Put the returned ref on the dialog panel, with
 * role="dialog" aria-modal="true" and an aria-labelledby.
 */
export function useDialog<T extends HTMLElement = HTMLDivElement>(
  open: boolean,
  onClose: () => void,
  { preventClose = false }: { preventClose?: boolean } = {},
) {
  const ref = useRef<T>(null);
  const onCloseRef = useRef(onClose);
  useLayoutEffect(() => { onCloseRef.current = onClose; }, [onClose]);

  useEffect(() => {
    if (!open) return;
    const previous = document.activeElement as HTMLElement | null;
    const panel = ref.current;
    const focusables = () =>
      panel ? Array.from(panel.querySelectorAll<HTMLElement>(FOCUSABLE)).filter((el) => !el.hasAttribute("disabled")) : [];

    // Prefer the first form field, else the first control.
    const first = panel?.querySelector<HTMLElement>("input, textarea, select") ?? focusables()[0] ?? panel;
    first?.focus();

    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !preventClose) {
        e.stopPropagation();
        onCloseRef.current();
        return;
      }
      if (e.key !== "Tab" || !panel) return;
      const items = focusables();
      if (!items.length) { e.preventDefault(); return; }
      const [head, tail] = [items[0], items[items.length - 1]];
      const active = document.activeElement;
      if (e.shiftKey && (active === head || !panel.contains(active))) { e.preventDefault(); tail.focus(); }
      else if (!e.shiftKey && (active === tail || !panel.contains(active))) { e.preventDefault(); head.focus(); }
    };
    document.addEventListener("keydown", onKeyDown, true);
    return () => {
      document.removeEventListener("keydown", onKeyDown, true);
      if (previous && document.contains(previous)) previous.focus();
    };
  }, [open, preventClose]);

  return ref;
}
