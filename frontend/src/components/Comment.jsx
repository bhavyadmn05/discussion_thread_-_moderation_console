import { useState } from "react";
import Composer from "./Composer.jsx";

function timeAgo(createdAtUs) {
  const seconds = Math.round((Date.now() - createdAtUs / 1000) / 1000);
  if (seconds < 45) return "just now";
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours} h ago`;
  return new Date(createdAtUs / 1000).toLocaleDateString();
}

export default function Comment({ id, depth, ctx }) {
  const { state, threadId, loadReplies, onPosted } = ctx;
  const c = state.byId[id];
  const list = state.lists[id];
  const [mode, setMode] = useState(null); // "reply" | null
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  if (!c) return null;

  const load = async () => {
    setLoading(true);
    setError("");
    try {
      await loadReplies(id, list?.cursor);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  const shown = list?.ids.length ?? 0;
  const hiddenCount = Math.max(0, c.reply_count - shown);

  return (
    <li className={`comment depth-${Math.min(depth, 6)}`}>
      <article className="comment-card" aria-label={`Comment ${id}`}>
        <header className="comment-meta">
          <span className="author">{c.author_name || "Anonymous"}</span>
          <time dateTime={new Date(c.created_at / 1000).toISOString()}>{timeAgo(c.created_at)}</time>
        </header>

        <p className="comment-body">{c.body}</p>

        <div className="comment-actions">
          <button className="link-btn" onClick={() => setMode(mode === "reply" ? null : "reply")}>
            Reply
          </button>
        </div>

        {mode === "reply" && (
          <Composer
            threadId={threadId}
            parentId={id}
            autoFocus
            onCancel={() => setMode(null)}
            onPosted={(comment) => {
              setMode(null);
              onPosted(comment);
            }}
          />
        )}
      </article>

      {shown > 0 && (
        <ul className="replies">
          {list.ids.map((childId) => (
            <Comment key={childId} id={childId} depth={depth + 1} ctx={ctx} />
          ))}
        </ul>
      )}
      {hiddenCount > 0 && (!list || list.cursor) && (
        <button className="more-replies" onClick={load} disabled={loading}>
          {loading
            ? "Loading…"
            : shown === 0
              ? `Load ${hiddenCount} ${hiddenCount === 1 ? "reply" : "replies"}`
              : `Load ${hiddenCount} more ${hiddenCount === 1 ? "reply" : "replies"}`}
        </button>
      )}
      {error && <p className="form-error" role="alert">{error}</p>}
    </li>
  );
}
