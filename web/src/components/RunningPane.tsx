export interface RunningTool {
  callId: string;
  tool: string;
  summary: string;
}

export default function RunningPane({ tools, onStop }: { tools: RunningTool[]; onStop: (callId: string) => void }) {
  return (
    <section className="pane" id="running">
      <h2>RUNNING</h2>
      {tools.length === 0 ? (
        <div className="dim">no live commands</div>
      ) : (
        <ul className="running">
          {tools.map((t) => (
            <li key={t.callId} className="running-item">
              <span className="spinner">◉</span>
              <code>{t.tool}</code>
              <span className="summary">{t.summary}</span>
              <button className="danger" onClick={() => onStop(t.callId)}>
                ■ stop
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
