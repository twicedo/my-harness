import type { AppState } from "../reducer";

const GLYPH: Record<string, string> = { done: "✓", active: "●", pending: "○" };

export default function LatticePane({ state }: { state: AppState }) {
  return (
    <section className="pane" id="lattice">
      <h2>LATTICE</h2>
      {state.plan.length === 0 ? (
        <div className="dim">no plan yet</div>
      ) : (
        <ol className="plan">
          {state.plan.map((s) => (
            <li key={s.id} className={`step ${s.status}`}>
              <span className="glyph">{GLYPH[s.status] ?? "○"}</span> {s.title}
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}
