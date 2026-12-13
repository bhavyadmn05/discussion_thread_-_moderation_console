import { describe, expect, it } from "vitest";
import { initialState, threadReducer } from "./threadState.js";

let nextId = 1;
function comment(fields = {}) {
  const id = fields.id ?? nextId++;
  return {
    id,
    thread_id: "general",
    parent_id: null,
    author_name: "Asha",
    body: `comment ${id}`,
    status: "visible",
    reply_count: 0,
    created_at: id,
    ...fields,
  };
}

const page = (items, next_cursor = null) => ({ items, next_cursor });
const reset = (items, cursor = null) => threadReducer(initialState, { type: "reset", page: page(items, cursor) });

describe("threadReducer", () => {
  it("loads the first page and the reply previews that come with it", () => {
    const reply = comment({ parent_id: 100 });
    const state = reset([comment({ id: 100, reply_count: 4, replies: page([reply], "c1") })], "root-cursor");

    expect(state.ready).toBe(true);
    expect(state.lists.root).toEqual({ ids: [100], cursor: "root-cursor" });
    expect(state.lists[100]).toEqual({ ids: [reply.id], cursor: "c1" });
    expect(state.byId[100].replies).toBeUndefined();
  });

  it("never shows a comment twice when a page overlaps what is already loaded", () => {
    const a = comment();
    const b = comment();
    let state = reset([a], "x");
    state = threadReducer(state, { type: "page", parentId: null, page: page([a, b]) });

    expect(state.lists.root.ids).toEqual([a.id, b.id]);
    expect(state.lists.root.cursor).toBeNull();
  });

  it("appends a live comment when the list is fully loaded", () => {
    const a = comment();
    const live = comment();
    let state = reset([a]);
    state = threadReducer(state, { type: "created", comment: live });

    expect(state.lists.root.ids).toEqual([a.id, live.id]);
  });

  it("holds back someone else's live comment while older pages are still unloaded", () => {
    const a = comment();
    const live = comment();
    let state = reset([a], "more-to-load");
    state = threadReducer(state, { type: "created", comment: live });

    // Known, but not placed out of order; it arrives with the next "load more".
    expect(state.byId[live.id]).toBeDefined();
    expect(state.lists.root.ids).toEqual([a.id]);
  });

  it("shows your own post at once even while older pages are unloaded", () => {
    const a = comment();
    const mine = comment();
    let state = reset([a], "more-to-load");
    state = threadReducer(state, { type: "created", comment: mine, own: true });

    expect(state.lists.root.ids).toEqual([a.id, mine.id]);
  });

  it("counts a reply once when it arrives from both the POST response and the live feed", () => {
    const parent = comment({ reply_count: 0 });
    const reply = comment({ parent_id: parent.id });
    let state = reset([parent]);
    state = threadReducer(state, { type: "created", comment: reply, own: true });
    state = threadReducer(state, { type: "created", comment: reply });

    expect(state.byId[parent.id].reply_count).toBe(1);
    expect(state.lists[parent.id].ids).toEqual([reply.id]);
  });

  it("applies a moderation update in place and keeps the replies", () => {
    const parent = comment({ reply_count: 1 });
    const reply = comment({ parent_id: parent.id });
    let state = reset([{ ...parent, replies: page([reply]) }]);
    state = threadReducer(state, {
      type: "updated",
      comment: { ...parent, status: "removed", body: null, author_name: null },
    });

    expect(state.byId[parent.id].status).toBe("removed");
    expect(state.byId[parent.id].body).toBeNull();
    expect(state.lists[parent.id].ids).toEqual([reply.id]);
  });

  it("ignores an update for a comment it has never loaded", () => {
    const state = reset([comment()]);
    expect(threadReducer(state, { type: "updated", comment: comment() })).toBe(state);
  });
});
