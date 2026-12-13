import type { AppState } from "../reducer";

export default function FocusPane({ state }: { state: AppState }) {
  const g = state.ghost;
  return (
    <section className="pane" id="focus">
      <h2>FOCUS</h2>
      {state.focusPath ? (
        <>
          <div className="focus-path">
            <strong>{state.focusPath}</strong>{" "}
            <span className={state.focusModified ? "modified" : "unmodified"}>
              {state.focusModified ? "● modified" : "○ unmodified"}
            </span>
          </div>
          {g && (
            <div className="ghost">
              <div className="ghost-title">
                ┄ ghost edit · +{g.added} −{g.removed} ┄
              </div>
              {g.hunks.map((h, i) => (
                <pre key={i}>
                  {h.old
                    .split("\n")
                    .filter(Boolean)
                    .map((l, j) => (
                      <div key={`o${j}`} className="del">
                        - {l}
                      </div>
                    ))}
                  {h.new
                    .split("\n")
                    .filter(Boolean)
                    .map((l, j) => (
                      <div key={`n${j}`} className="add">
                        + {l}
                      </div>
                    ))}
                </pre>
              ))}
            </div>
          )}
        </>
      ) : (
        <div className="dim">· unmodified</div>
      )}
    </section>
  );
}
