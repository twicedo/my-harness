import { useCallback, useEffect, useRef, useState } from "react";
import ApprovalModal from "./components/ApprovalModal";
import ErrorBoundary from "./components/ErrorBoundary";
import Composer from "./components/Composer";
import FocusPane from "./components/FocusPane";
import LatticePane from "./components/LatticePane";
import QueuePane from "./components/QueuePane";
import RunningPane from "./components/RunningPane";
import type { RunningTool } from "./components/RunningPane";
import StatusBar from "./components/StatusBar";
import ThreadPane from "./components/ThreadPane";
import { initialState, reduce } from "./reducer";
import type { ApprovalAction, Envelope, Mode, ServerMessage } from "./types";

export default function App() {
  const [state, setState] = useState(initialState);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [connected, setConnected] = useState(false);
  const [paused, setPaused] = useState(false);
  const [task, setTask] = useState("");
  const [mode, setMode] = useState<Mode>("watch");
  const wsRef = useRef<WebSocket | null>(null);
  const bufferRef = useRef<Envelope[]>([]);
  const pausedRef = useRef(false);
  const pendingRef = useRef<Envelope[]>([]);
  const rafRef = useRef<number | null>(null);

  const apply = useCallback((msg: ServerMessage) => {
    if (msg.type === "driver_done") {
      setRunning(false);
      wsRef.current?.close();
      wsRef.current = null;
    } else if (msg.type === "driver_error") {
      setError(msg.error);
      setRunning(false);
      wsRef.current?.close();
      wsRef.current = null;
    } else {
      if (pausedRef.current) {
        bufferRef.current.push(msg);
      } else {
        pendingRef.current.push(msg);
        if (rafRef.current === null) {
          rafRef.current = requestAnimationFrame(() => {
            rafRef.current = null;
            const batch = pendingRef.current;
            pendingRef.current = [];
            if (batch.length > 0) setState((s) => batch.reduce(reduce, s));
          });
        }
      }
    }
  }, []);

  const start = useCallback(() => {
    const t = task.trim();
    if (!t || wsRef.current) return;
    const ws = new WebSocket(`ws://${location.host}/ws`);
    wsRef.current = ws;
    setError(null);
    setState(initialState());
    ws.onopen = () => {
      setConnected(true);
      ws.send(JSON.stringify({ type: "start", task: t, mode }));
      setRunning(true);
    };
    ws.onmessage = (m) => apply(JSON.parse(m.data) as ServerMessage);
    ws.onclose = () => {
      setConnected(false);
      setRunning(false);
      if (wsRef.current === ws) wsRef.current = null;
    };
    ws.onerror = () => setError("websocket error — is the loom server running?");
  }, [task, mode, apply]);

  const decide = useCallback((requestId: string, action: ApprovalAction) => {
    wsRef.current?.send(JSON.stringify({ type: "approval", request_id: requestId, action }));
  }, []);

  const whisper = useCallback((text: string) => {
    wsRef.current?.send(JSON.stringify({ type: "whisper", text }));
  }, []);

  const stopTool = useCallback((callId: string) => {
    wsRef.current?.send(JSON.stringify({ type: "cancel", call_id: callId }));
  }, []);

  const runningTools: RunningTool[] = Object.values(state.toolCalls)
    .filter((c) => !state.toolResults[c.call_id])
    .map((c) => ({ callId: c.call_id, tool: c.tool, summary: c.summary }));

  const changeMode = useCallback((m: Mode) => {
    setMode(m);
    wsRef.current?.send(JSON.stringify({ type: "mode", mode: m }));
  }, []);

  const togglePause = useCallback(() => {
    setPaused((p) => {
      const next = !p;
      pausedRef.current = next;
      if (!next && bufferRef.current.length > 0) {
        const pending = bufferRef.current;
        bufferRef.current = [];
        setState((s) => pending.reduce(reduce, s));
      }
      return next;
    });
  }, []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement)?.tagName === "INPUT") return;
      if (e.key === "p") togglePause();
      else if (e.key === "y" && state.queue[0]) decide(state.queue[0].request_id, "allow");
      else if (e.key === "n" && state.queue[0]) decide(state.queue[0].request_id, "deny");
      else if (e.key === "a" && state.queue[0]) decide(state.queue[0].request_id, "always_allow");
      else if (e.key === "1") changeMode("watch");
      else if (e.key === "2") changeMode("steer");
      else if (e.key === "3") changeMode("pair");
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [state.queue, decide, changeMode, togglePause]);

  useEffect(() => () => wsRef.current?.close(), []);

  return (
    <ErrorBoundary>
    <div id="cockpit">
      <header id="topbar">
        <span className="logo">LOOM</span>
        {!running ? (
          <div id="start">
            <input
              autoFocus
              value={task}
              placeholder="describe the task — e.g. make a pomodoro react app"
              onChange={(e) => setTask(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") start();
              }}
            />
            <select value={mode} onChange={(e) => setMode(e.target.value as Mode)}>
              <option value="watch">watch</option>
              <option value="steer">steer</option>
              <option value="pair">pair</option>
            </select>
            <button onClick={start} disabled={!task.trim()}>
              start
            </button>
          </div>
        ) : (
          <div id="session-info">
            <span className="dim">{task}</span>
            <select value={mode} onChange={(e) => changeMode(e.target.value as Mode)}>
              <option value="watch">watch</option>
              <option value="steer">steer</option>
              <option value="pair">pair</option>
            </select>
            <button onClick={togglePause}>{paused ? "resume" : "pause"}</button>
          </div>
        )}
        <span className={`conn ${connected ? "on" : "off"}`}>{connected ? "connected" : "offline"}</span>
      </header>

      {error && <div id="error">{error}</div>}
      {running && !paused && state.queue.length > 0 && (
        <div id="blocked" className="pulsing">
          ⏸ the agent is waiting for you — allow or deny in QUEUE ({state.queue.length} pending)
        </div>
      )}

      <main id="grid">
        <FocusPane state={state} />
        <LatticePane state={state} />
        <RunningPane tools={runningTools} onStop={stopTool} />
        <QueuePane queue={state.queue} busy={!connected} onDecision={decide} />
        <ThreadPane state={state} />
      </main>

      <Composer running={running} onWhisper={whisper} />
      <StatusBar state={state} running={running} error={error} paused={paused} />

      {state.pendingModal && <ApprovalModal request={state.pendingModal} onDecision={decide} />}
    </div>
    </ErrorBoundary>
  );
}
