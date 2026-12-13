import { useState } from "react";
import { api } from "../api.js";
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

function ReportForm({ commentId, onDone }) {
  const [reason, setReason] = useState("");
  const [state, setState] = useState({ busy: false, message: "", error: "" });

  const submit = async (e) => {
    e.preventDefault();
    setState({ busy: true, message: "", error: "" });
    try {
      await api.report(commentId, reason);
      setState({ busy: false, message: "Reported. A moderator will take a look.", error: "" });
      setTimeout(onDone, 1800);
    } catch (err) {
      const error = err.status === 409 ? "You've already reported this comment." : err.message;
      setState({ busy: false, message: "", error });
    }
  };

  if (state.message) return <p className="form-note" role="status">{state.message}</p>;
  return (
    <form className="report-form" onSubmit={submit}>
      <input
        autoFocus
        value={reason}
        onChange={(e) => setReason(e.target.value)}
        maxLength={300}
        placeholder="What's wrong with it? (optional)"
        aria-label="Reason for report"
      />
      <button type="submit" className="btn btn-danger-quiet" disabled={state.busy}>
        Send report
      </button>
      <button type="button" className="btn btn-quiet" onClick={onDone}>
        Cancel
      </button>
      {state.error && <p className="form-error" role="alert">{state.error}</p>}
    </form>
  );
}

export default function Comment({ id, depth, ctx }) {
  const { state, threadId, isModerator, loadReplies, onPosted, onModerate } = ctx;
  const c = state.byId[id];
  const list = state.lists[id];
  const [mode, setMode] = useState(null); // "reply" | "report" | null
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  if (!c) return null;
  const visible = c.status === "visible";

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
      <article className={visible ? "comment-card" : "comment-card comment-hidden"} aria-label={`Comment ${id}`}>
        <header className="comment-meta">
          <span className="author">{c.status === "removed" ? "Removed" : c.author_name || "Anonymous"}</span>
          <time dateTime={new Date(c.created_at / 1000).toISOString()}>{timeAgo(c.created_at)}</time>
        </header>

        {visible && <p className="comment-body">{c.body}</p>}
        {c.status === "removed" && <p className="comment-body placeholder">[removed] This comment was removed by a moderator.</p>}
        {c.status === "pending_review" && (
          <p className="comment-body placeholder">This comment is held for review by a moderator.</p>
        )}

        {visible && (
          <div className="comment-actions">
            <button className="link-btn" onClick={() => setMode(mode === "reply" ? null : "reply")}>
              Reply
            </button>
            <button className="link-btn" onClick={() => setMode(mode === "report" ? null : "report")}>
              Report
            </button>
            {isModerator && (
              <button className="link-btn link-danger" onClick={() => onModerate(id, "remove")}>
                Remove
              </button>
            )}
          </div>
        )}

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
        {mode === "report" && <ReportForm commentId={id} onDone={() => setMode(null)} />}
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
