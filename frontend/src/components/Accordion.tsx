import { useId, type ReactNode } from "react";
import { IconChevron } from "./Icons";

export function Accordion({
  title, open, onToggle, children, id,
}: { title: string; open: boolean; onToggle: () => void; children: ReactNode; id?: string }) {
  const panelId = useId();
  return (
    <section className={open ? "acc open" : "acc"} id={id}>
      <h2>
        <button type="button" aria-expanded={open} aria-controls={panelId} onClick={onToggle}>
          <span>{title}</span>
          <IconChevron size={20} />
        </button>
      </h2>
      {open && <div id={panelId} className="acc-panel">{children}</div>}
    </section>
  );
}
