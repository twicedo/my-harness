import type { AppState } from "../reducer";

const SEG_COLORS: Record<string, string> = {
  sys: "#8b8b96",
  tools: "#3fb6c9",
  chat: "#e0af68",
  files: "#c792ea",
};

export default function StatusBar({ state, running, error, paused }: { state: AppState; running: boolean; error: string | null; paused: boolean }) {
  const ctx = state.context;
  const segs = ctx
    ? (Object.entries(ctx.segments) as [string, number][]).map(([name, v]) => ({ name, v }))
    : [];
  const total = segs.reduce((a, b) => a + b.v, 0) || 1;
  const frac = ctx ? Math.min(ctx.tokens / ctx.budget, 1) : 0;

  return (
    <footer id="status">
      <span className={paused ? "paused" : running ? "spinner" : "done"}>{paused ? "⏸" : running ? "◉" : error ? "✗" : "✓"}</span>
      <span className="dim">{state.sessionTime.toFixed(0)}s</span>
      {state.tokensTotal > 0 && <span>{state.tokensTotal.toLocaleString()} tok</span>}
      {ctx && (
        <span className="gauge" title={segs.map((s) => `${s.name} ${s.v}`).join(" · ")}>
          {segs.map((s) => (
            <span
              key={s.name}
              className="seg"
              style={{ flexGrow: Math.max(s.v / total, 0.001), background: SEG_COLORS[s.name] }}
            />
          ))}
        </span>
      )}
      {ctx && <span className="dim">ctx {(frac * 100).toFixed(0)}%</span>}
      <span className="diff">
        <span className="add">+{state.added}</span>
        <span className="del">−{state.removed}</span>
      </span>
      <span className="mode">{paused ? "PAUSED" : state.mode.toUpperCase()}</span>
      {state.checkpoints.length > 0 && <span className="dim">{state.checkpoints[state.checkpoints.length - 1].checkpoint_id}</span>}
      {error && <span className="fail">driver error</span>}
    </footer>
  );
}
