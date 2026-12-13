import { useEffect, useState } from "react";

// Counts down the seconds a rate-limited user has to wait.
export function useCooldown() {
  const [until, setUntil] = useState(0);
  const [now, setNow] = useState(Date.now());

  useEffect(() => {
    if (until <= now) return undefined;
    const t = setTimeout(() => setNow(Date.now()), 250);
    return () => clearTimeout(t);
  }, [until, now]);

  const remaining = Math.max(0, Math.ceil((until - now) / 1000));
  const start = (seconds) => {
    setNow(Date.now());
    setUntil(Date.now() + seconds * 1000);
  };
  return [remaining, start];
}
