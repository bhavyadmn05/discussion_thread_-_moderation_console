import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "../api.js";
import { useCooldown } from "../hooks/useCooldown.js";

const MAX = 2000;

export default function Composer({ threadId, parentId = null, onPosted, onCancel, autoFocus = false }) {
  const [body, setBody] = useState("");
  const [name, setName] = useState(() => localStorage.getItem("authorName") || "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [cooldown, startCooldown] = useCooldown();
  const textRef = useRef(null);

  useEffect(() => {
    if (autoFocus) textRef.current?.focus();
  }, [autoFocus]);

  const submit = async (e) => {
    e.preventDefault();
    if (!body.trim() || busy || cooldown) return;
    setBusy(true);
    setError("");
    localStorage.setItem("authorName", name.trim());
    try {
      const comment = await api.postComment(threadId, { body, parentId, authorName: name.trim() });
      setBody("");
      onPosted(comment);
    } catch (err) {
      if (err instanceof ApiError && err.status === 429) {
        startCooldown(err.retryAfter);
        setError("");
      } else {
        setError(err.message);
      }
    } finally {
      setBusy(false);
    }
  };

  const onKeyDown = (e) => {
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) submit(e);
    if (e.key === "Escape" && onCancel) onCancel();
  };

  const left = MAX - body.length;
  return (
    <form className={parentId ? "composer composer-reply" : "composer"} onSubmit={submit}>
      <textarea
        ref={textRef}
        value={body}
        onChange={(e) => setBody(e.target.value)}
        onKeyDown={onKeyDown}
        maxLength={MAX}
        rows={parentId ? 2 : 3}
        placeholder={parentId ? "Write a reply" : "Add to the discussion"}
        aria-label={parentId ? "Reply" : "Comment"}
      />
      <div className="composer-bar">
        <input
          className="name-input"
          value={name}
          onChange={(e) => setName(e.target.value)}
          maxLength={40}
          placeholder="Your name (optional)"
          aria-label="Your name"
        />
        <span className={left < 100 ? "counter counter-low" : "counter"}>{left}</span>
        {onCancel && (
          <button type="button" className="btn btn-quiet" onClick={onCancel}>
            Cancel
          </button>
        )}
        <button type="submit" className="btn btn-primary" disabled={!body.trim() || busy || cooldown > 0}>
          {cooldown > 0 ? `Wait ${cooldown}s` : busy ? "Posting…" : parentId ? "Post reply" : "Post comment"}
        </button>
      </div>
      {cooldown > 0 && (
        <p className="form-note" role="status">
          You're posting too fast. You can post again in {cooldown} second{cooldown === 1 ? "" : "s"}.
        </p>
      )}
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
    </form>
  );
}
