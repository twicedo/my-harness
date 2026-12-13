import { useState } from "react";

export default function Composer({
  running,
  onWhisper,
}: {
  running: boolean;
  onWhisper: (text: string) => void;
}) {
  const [text, setText] = useState("");

  const submit = () => {
    const t = text.trim();
    if (!t) return;
    onWhisper(t);
    setText("");
  };

  return (
    <div id="composer">
      <span className="glyph">{running ? "👻" : "›"}</span>
      <input
        value={text}
        placeholder={running ? "whisper to the agent — delivered at the next safe boundary" : "type a task and press Start"}
        disabled={!running}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter") submit();
        }}
      />
      {running && (
        <button onClick={submit} disabled={!text.trim()}>
          whisper
        </button>
      )}
    </div>
  );
}
