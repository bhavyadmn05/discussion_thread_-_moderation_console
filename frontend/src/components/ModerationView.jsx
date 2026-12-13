import { useCallback, useEffect, useState } from "react";
import { api } from "../api.js";

function Why({ item }) {
  const lines = [];
  if (item.ai_status === "flagged") {
    lines.push(
      <li key="ai">
        <strong>AI flagged it</strong> with a score of {item.ai_score?.toFixed(2)}
        {item.ai_categories.length > 0 && ` for ${item.ai_categories.join(", ")}`}. It is hidden until you decide.
        {item.ai_reason && <span className="ai-reason">“{item.ai_reason}”</span>}
      </li>,
    );
  }
  if (item.ai_status === "unchecked") {
    lines.push(
      <li key="ai">
        <strong>AI check failed</strong> after {item.ai_attempts ?? "several"} attempts. The comment stayed visible; please
        check it by hand.
      </li>,
    );
  }
  if (item.report_count > 0) {
    lines.push(
      <li key="reports">
        <strong>
          Reported by {item.report_count} {item.report_count === 1 ? "person" : "people"}
        </strong>
        <ul className="report-reasons">
          {item.reports.map((r, i) => (
            <li key={i}>{r.reason}</li>
          ))}
        </ul>
      </li>,
    );
  }
  return <ul className="why">{lines}</ul>;
}

export default function ModerationView({ refreshKey, hidden }) {
  const [items, setItems] = useState(null);
  const [error, setError] = useState("");
  const [busyId, setBusyId] = useState(null);

  const load = useCallback(async () => {
    try {
      const data = await api.queue();
      setItems(data.items);
      setError("");
    } catch (err) {
      setError(err.message);
    }
  }, []);

  // Refresh on live queue events for this thread, and every 15s for others.
  useEffect(() => {
    load();
  }, [load, refreshKey]);
  useEffect(() => {
    if (hidden) return undefined;
    const t = setInterval(load, 15000);
    return () => clearInterval(t);
  }, [load, hidden]);

  const act = async (id, action) => {
    setBusyId(id);
    try {
      await api.moderate(id, action);
      setItems((prev) => prev.filter((i) => i.id !== id));
    } catch (err) {
      setError(err.message);
      load();
    } finally {
      setBusyId(null);
    }
  };

  return (
    <section className="queue" hidden={hidden} aria-label="Moderation queue">
      <div className="queue-head">
        <p>
          {items == null
            ? "Loading the queue…"
            : items.length === 0
              ? "Nothing needs review right now."
              : `${items.length} ${items.length === 1 ? "comment needs" : "comments need"} a decision. Oldest first.`}
        </p>
        <button className="btn btn-quiet" onClick={load}>
          Refresh
        </button>
      </div>
      {error && <p className="form-error" role="alert">{error}</p>}

      <ol className="queue-list">
        {items?.map((item) => (
          <li key={item.id} className="queue-item">
            <div className="queue-comment">
              <div className="comment-meta">
                <span className="author">{item.author_name || "Anonymous"}</span>
                <span className="thread-tag">#{item.thread_id}</span>
                <span className={`status-tag status-${item.status}`}>
                  {item.status === "pending_review" ? "Hidden" : "Visible"}
                </span>
              </div>
              <p className="comment-body">{item.body}</p>
            </div>
            <Why item={item} />
            <div className="queue-actions">
              <button className="btn btn-primary" disabled={busyId === item.id} onClick={() => act(item.id, "approve")}>
                Keep it
              </button>
              <button className="btn btn-danger" disabled={busyId === item.id} onClick={() => act(item.id, "remove")}>
                Remove it
              </button>
            </div>
          </li>
        ))}
      </ol>
    </section>
  );
}
