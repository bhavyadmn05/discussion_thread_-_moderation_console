// Normalised thread state. Comments live in `byId`; `lists` maps a parent
// ("root" for top level) to the IDs loaded under it and the cursor for the
// next page (null once everything is loaded).

export const initialState = { byId: {}, lists: {}, ready: false };

const keyOf = (parentId) => (parentId == null ? "root" : String(parentId));

function addItems(state, key, items, cursor) {
  const byId = { ...state.byId };
  const lists = { ...state.lists };
  const current = lists[key] || { ids: [], cursor: null };
  const ids = [...current.ids];

  for (const item of items) {
    const { replies, ...comment } = item;
    byId[comment.id] = { ...byId[comment.id], ...comment };
    if (!ids.includes(comment.id)) ids.push(comment.id);
    if (replies && !lists[comment.id]) {
      // Preview of the first replies came with the page.
      for (const r of replies.items) byId[r.id] = r;
      lists[comment.id] = { ids: replies.items.map((r) => r.id), cursor: replies.next_cursor };
    } else if (!lists[comment.id] && comment.reply_count === 0) {
      lists[comment.id] = { ids: [], cursor: null };
    }
  }
  lists[key] = { ids, cursor };
  return { ...state, byId, lists };
}

export function threadReducer(state, action) {
  switch (action.type) {
    case "reset":
      return { ...addItems(initialState, "root", action.page.items, action.page.next_cursor), ready: true };

    case "page":
      return addItems(state, keyOf(action.parentId), action.page.items, action.page.next_cursor);

    case "created": {
      // From the live feed or from our own POST; whichever arrives first wins.
      const c = action.comment;
      const isNew = !state.byId[c.id];
      const byId = { ...state.byId, [c.id]: { ...c, ...state.byId[c.id] } };
      const lists = { ...state.lists };
      if (!lists[c.id]) lists[c.id] = { ids: [], cursor: null };

      const key = keyOf(c.parent_id);
      const list = lists[key];
      // Add it to the visible list when that list is fully loaded (it belongs
      // at the end), or when it's our own post so the author sees it at once.
      // Otherwise it will arrive in order with the next "load more".
      if (list && (list.cursor == null || action.own) && !list.ids.includes(c.id)) {
        lists[key] = { ...list, ids: [...list.ids, c.id] };
      }
      if (isNew && c.parent_id != null && byId[c.parent_id]) {
        const parent = byId[c.parent_id];
        byId[c.parent_id] = { ...parent, reply_count: parent.reply_count + 1 };
      }
      return { ...state, byId, lists };
    }

    case "updated": {
      const c = action.comment;
      if (!state.byId[c.id]) return state;
      return { ...state, byId: { ...state.byId, [c.id]: { ...state.byId[c.id], ...c } } };
    }

    default:
      return state;
  }
}
