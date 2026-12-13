import { useCallback, useEffect, useState } from "react";
import ModerationView from "./components/ModerationView.jsx";
import ThreadView from "./components/ThreadView.jsx";

function threadFromHash() {
  const id = window.location.hash.replace(/^#\/?/, "").toLowerCase();
  return /^[a-z0-9-]{1,64}$/.test(id) ? id : "general";
}

const STATUS_TEXT = { connecting: "Connecting", live: "Live", reconnecting: "Reconnecting" };

export default function App() {
  const [threadId, setThreadId] = useState(threadFromHash);
  const [isModerator, setIsModerator] = useState(() => localStorage.getItem("role") === "moderator");
  const [tab, setTab] = useState("thread");
  const [queueKey, setQueueKey] = useState(0);
  const [status, setStatus] = useState("connecting");

  useEffect(() => {
    const onHash = () => setThreadId(threadFromHash());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  const setRole = (next) => {
    setIsModerator(next);
    localStorage.setItem("role", next ? "moderator" : "reader");
    if (!next) setTab("thread");
  };

  const onQueueChanged = useCallback(() => setQueueKey((k) => k + 1), []);

  return (
    <div className="app">
      <header className="topbar">
        <div className="title">
          <h1>#{threadId}</h1>
          <span className={`live live-${status}`} role="status">
            <span className="live-dot" aria-hidden="true" />
            {STATUS_TEXT[status]}
          </span>
        </div>
        <div className="role-switch" role="group" aria-label="Viewing as">
          <span className="role-label">Viewing as</span>
          <button className={isModerator ? "role" : "role role-on"} aria-pressed={!isModerator} onClick={() => setRole(false)}>
            Regular user
          </button>
          <button className={isModerator ? "role role-on" : "role"} aria-pressed={isModerator} onClick={() => setRole(true)}>
            Moderator
          </button>
        </div>
      </header>

      {isModerator && (
        <nav className="tabs" aria-label="Views">
          <button className={tab === "thread" ? "tab tab-on" : "tab"} onClick={() => setTab("thread")}>
            Discussion
          </button>
          <button className={tab === "queue" ? "tab tab-on" : "tab"} onClick={() => setTab("queue")}>
            Review queue
          </button>
        </nav>
      )}

      <main>
        {/* The thread stays mounted so its live connection keeps running. */}
        <ThreadView
          key={threadId}
          threadId={threadId}
          isModerator={isModerator}
          onQueueChanged={onQueueChanged}
          onStatus={setStatus}
          hidden={tab !== "thread"}
        />
        {isModerator && <ModerationView refreshKey={queueKey} hidden={tab !== "queue"} />}
      </main>
    </div>
  );
}
