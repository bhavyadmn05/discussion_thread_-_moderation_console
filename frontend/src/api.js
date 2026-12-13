// Thin wrapper around the backend API. Every request carries the anonymous
// client ID; moderator requests also carry the role header (a stand-in for
// real auth, which is out of scope).

const API_BASE = (import.meta.env.VITE_API_BASE || "").replace(/\/$/, "");

function loadClientId() {
  let id = localStorage.getItem("clientId");
  if (!id || !/^[A-Za-z0-9_-]{8,64}$/.test(id)) {
    id = crypto.randomUUID();
    localStorage.setItem("clientId", id);
  }
  return id;
}

export const clientId = loadClientId();

export class ApiError extends Error {
  constructor(status, message, retryAfter = 0) {
    super(message);
    this.status = status;
    this.retryAfter = retryAfter;
  }
}

async function request(path, { method = "GET", body, moderator = false } = {}) {
  const headers = { "X-Client-Id": clientId };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (moderator) headers["X-Role"] = "moderator";

  let res;
  try {
    res = await fetch(API_BASE + path, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, "Can't reach the server. Check your connection and try again.");
  }

  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = data.detail;
    if (res.status === 429) {
      const wait = detail?.retry_after ?? Number(res.headers.get("Retry-After")) ?? 30;
      throw new ApiError(429, detail?.message || "Too many requests.", wait);
    }
    const message = typeof detail === "string" ? detail : Array.isArray(detail) ? detail[0]?.msg : null;
    throw new ApiError(res.status, message || `Request failed (${res.status}).`);
  }
  return data;
}

export function wsUrl(threadId, since) {
  const base = API_BASE || window.location.origin;
  return `${base.replace(/^http/, "ws")}/ws/threads/${threadId}?since=${since}`;
}

export const api = {
  listComments: (threadId, { parentId, cursor, limit = 10, preview = 3 } = {}) => {
    const q = new URLSearchParams({ limit, preview });
    if (parentId != null) q.set("parent_id", parentId);
    if (cursor) q.set("cursor", cursor);
    return request(`/api/threads/${threadId}/comments?${q}`);
  },
  postComment: (threadId, { body, parentId, authorName }) =>
    request(`/api/threads/${threadId}/comments`, {
      method: "POST",
      body: { body, parent_id: parentId ?? null, author_name: authorName || null },
    }),
  report: (commentId, reason) =>
    request(`/api/comments/${commentId}/report`, { method: "POST", body: { reason } }),
  queue: () => request("/api/moderation/queue", { moderator: true }),
  moderate: (commentId, action) =>
    request(`/api/moderation/comments/${commentId}/${action}`, { method: "POST", moderator: true }),
  health: () => request("/api/health"),
};
