import type { Approval } from "../lib/types";

/** Where work is in its approval chain: each step, who took it, and whose turn it is. */
export default function ChainSteps({ a }: { a: Approval }) {
  return (
    <ol className="chain-steps" style={{ listStyle: "none", margin: "0 0 8px", padding: 0, display: "grid", gap: 6 }}>
      {a.steps.map((s) => (
        <li key={s.step} style={{ display: "flex", gap: 8, alignItems: "baseline" }}>
          <span aria-hidden>{s.done ? "\u2713" : s.current ? "\u25B6" : "\u25CB"}</span>
          <span><strong>{s.name}</strong>{" "}
            <span className="ge-muted ge-small">{s.done ? `approved by ${s.done.by_name}` : s.current ? "waiting" : "later"}</span></span>
        </li>))}
    </ol>
  );
}
