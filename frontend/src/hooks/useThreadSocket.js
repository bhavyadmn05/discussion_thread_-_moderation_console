import { useEffect, useRef, useState } from "react";
import { wsUrl } from "../api.js";

// Keeps a WebSocket open to one thread. On every (re)connect it asks for the
// events after the last one it applied, so a dropped connection or a server
// restart never loses an update. `since` is null until the first page has
// loaded; the socket waits for it.
export function useThreadSocket(threadId, since, onEvent) {
  const [status, setStatus] = useState("connecting");
  const handler = useRef(onEvent);
  handler.current = onEvent;
  const lastId = useRef(since);

  useEffect(() => {
    lastId.current = since;
  }, [since]);

  useEffect(() => {
    if (since == null) return undefined;
    let socket;
    let retryTimer;
    let pingTimer;
    let attempt = 0;
    let stopped = false;

    const connect = () => {
      setStatus(attempt === 0 ? "connecting" : "reconnecting");
      socket = new WebSocket(wsUrl(threadId, lastId.current ?? 0));

      socket.onmessage = (msg) => {
        const event = JSON.parse(msg.data);
        if (event.type === "ready") {
          attempt = 0;
          setStatus("live");
          return;
        }
        if (event.type !== "resync" && event.id) {
          if (event.id <= lastId.current) return; // already applied
          lastId.current = event.id;
        }
        handler.current(event);
      };

      socket.onclose = () => {
        clearInterval(pingTimer);
        if (stopped) return;
        setStatus("reconnecting");
        const delay = Math.min(10000, 1000 * 2 ** attempt) + Math.random() * 500;
        attempt += 1;
        retryTimer = setTimeout(connect, delay);
      };

      pingTimer = setInterval(() => {
        if (socket.readyState === WebSocket.OPEN) socket.send("ping");
      }, 25000);
    };

    connect();
    return () => {
      stopped = true;
      clearTimeout(retryTimer);
      clearInterval(pingTimer);
      socket?.close();
    };
    // Reconnect only when the thread changes or after a full reload (resync).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [threadId, since == null]);

  return status;
}
