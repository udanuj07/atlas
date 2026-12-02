import { useEffect, useState } from "react";

// Returns the current server-corrected time, re-rendering every second while `active`.
export function useNow(active, offsetMs = 0) {
  const [, tick] = useState(0);
  useEffect(() => {
    if (!active) return undefined;
    const id = setInterval(() => tick((n) => n + 1), 1000);
    return () => clearInterval(id);
  }, [active]);
  return new Date(Date.now() + offsetMs);
}
