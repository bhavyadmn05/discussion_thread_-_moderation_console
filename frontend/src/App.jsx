import { useEffect, useState } from "react";
import ThreadView from "./components/ThreadView.jsx";

function threadFromHash() {
  const id = window.location.hash.replace(/^#\/?/, "").toLowerCase();
  return /^[a-z0-9-]{1,64}$/.test(id) ? id : "general";
}

export default function App() {
  const [threadId, setThreadId] = useState(threadFromHash);

  useEffect(() => {
    const onHash = () => setThreadId(threadFromHash());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  return (
    <div className="app">
      <header className="topbar">
        <div className="title">
          <h1>#{threadId}</h1>
        </div>
      </header>

      <main>
        <ThreadView key={threadId} threadId={threadId} />
      </main>
    </div>
  );
}
