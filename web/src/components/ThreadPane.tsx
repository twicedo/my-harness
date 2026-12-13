import { useEffect, useRef } from "react";
import type { AppState } from "../reducer";

function glyphFor(kind: string, ok?: boolean): { glyph: string; cls: string } {
  if (kind === "tool_call") return { glyph: "●", cls: "tool" };
  if (kind === "tool_result") return ok ? { glyph: "✓", cls: "ok" } : { glyph: "✗", cls: "fail" };
  if (kind === "approval_request") return { glyph: "?", cls: "warn" };
  if (kind === "approval") return { glyph: "›", cls: "ok" };
  if (kind === "edit") return { glyph: "✎", cls: "warn" };
  if (kind === "whisper" || kind === "whisper_delivered") return { glyph: "👻", cls: "whisper" };
  return { glyph: "≡", cls: "narration" };
}

export default function ThreadPane({ state }: { state: AppState }) {
  const endRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    endRef.current?.scrollIntoView({ block: "end", behavior: "instant" as ScrollBehavior });
  }, [state.thread.length]);

  return (
    <section className="pane" id="thread">
      <h2>THREAD</h2>
      <div className="thread-scroll">
        {state.thread.length === 0 && <div className="dim">idle — the agent's stream lands here</div>}
        {state.thread.map((e) => {
          const { glyph, cls } = glyphFor(e.kind, e.ok);
          const dur = e.durationMs != null ? ` ${e.durationMs}ms` : "";
          return (
            <div key={e.eventId} className={`entry ${cls}`}>
              <span className="ts">{e.sessionTime.toFixed(1)}</span>
              <span className={`glyph ${cls}`}>{glyph}</span>
              <span className="text">
                {e.text}
                {dur}
              </span>
            </div>
          );
        })}
        <div ref={endRef} />
      </div>
    </section>
  );
}
