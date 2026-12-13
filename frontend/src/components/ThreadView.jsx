import { useCallback, useEffect, useReducer, useState } from "react";
import { api } from "../api.js";
import Comment from "./Comment.jsx";
import Composer from "./Composer.jsx";
import { initialState, threadReducer } from "../state/threadState.js";
import { useThreadSocket } from "../hooks/useThreadSocket.js";

export default function ThreadView({ threadId, isModerator, onQueueChanged, onStatus, hidden }) {
  const [state, dispatch] = useReducer(threadReducer, initialState);
  const [since, setSince] = useState(null);
  const [error, setError] = useState("");
  const [loadingMore, setLoadingMore] = useState(false);
  const [notice, setNotice] = useState("");

  const loadFirstPage = useCallback(async () => {
    setError("");
    setSince(null);
    try {
      const page = await api.listComments(threadId);
      dispatch({ type: "reset", page });
      setSince(page.last_event_id);
    } catch (err) {
      setError(err.message);
    }
  }, [threadId]);

  useEffect(() => {
    loadFirstPage();
  }, [loadFirstPage]);

  const status = useThreadSocket(threadId, since, (event) => {
    switch (event.type) {
      case "comment_created":
        dispatch({ type: "created", comment: event.data });
        break;
      case "comment_updated":
        dispatch({ type: "updated", comment: event.data });
        break;
      case "queue_changed":
        onQueueChanged();
        break;
      case "resync":
        // We were offline too long to replay; start from a fresh page.
        loadFirstPage();
        break;
      default:
    }
  });

  useEffect(() => onStatus(status), [status, onStatus]);

  const loadReplies = async (parentId, cursor) => {
    const page = await api.listComments(threadId, { parentId, cursor, limit: 10 });
    dispatch({ type: "page", parentId, page });
  };

  const loadMore = async () => {
    setLoadingMore(true);
    try {
      const page = await api.listComments(threadId, { cursor: state.lists.root.cursor });
      dispatch({ type: "page", parentId: null, page });
    } catch (err) {
      setError(err.message);
    } finally {
      setLoadingMore(false);
    }
  };

  const onModerate = async (id, action) => {
    try {
      const comment = await api.moderate(id, action);
      dispatch({ type: "updated", comment });
    } catch (err) {
      setNotice(err.message);
    }
  };

  const ctx = {
    state,
    threadId,
    isModerator,
    loadReplies,
    onModerate,
    onPosted: (comment) => dispatch({ type: "created", comment, own: true }),
  };

  const root = state.lists.root;
  return (
    <section className="thread" hidden={hidden} aria-label="Discussion">
      <Composer threadId={threadId} onPosted={ctx.onPosted} />

      {notice && (
        <p className="form-error" role="alert" onClick={() => setNotice("")}>
          {notice}
        </p>
      )}

      {error && !state.ready && (
        <div className="empty">
          <p>{error}</p>
          <button className="btn" onClick={loadFirstPage}>
            Try again
          </button>
        </div>
      )}
      {!state.ready && !error && <p className="empty">Loading comments…</p>}
      {state.ready && root.ids.length === 0 && (
        <p className="empty">No comments yet. Start the discussion above.</p>
      )}

      {state.ready && (
        <ul className="comments">
          {root.ids.map((id) => (
            <Comment key={id} id={id} depth={0} ctx={ctx} />
          ))}
        </ul>
      )}

      {root?.cursor && (
        <button className="btn load-more" onClick={loadMore} disabled={loadingMore}>
          {loadingMore ? "Loading…" : "Load more comments"}
        </button>
      )}
      {error && state.ready && <p className="form-error" role="alert">{error}</p>}
    </section>
  );
}
