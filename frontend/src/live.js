import { getToken, refreshSession } from "./api";

// Real-time updates via Server-Sent Events, read with fetch() so the Authorization header can be sent.
// The server pushes a tiny "changed" event after any committed change to the project; the caller refetches.
// Reconnects with backoff, and calls onChange() after every (re)connect to catch up on missed changes.
export function connectLive(projectId, onChange, onStatus) {
  let stopped = false;
  let controller = null;
  let delay = 500;

  async function run() {
    while (!stopped) {
      controller = new AbortController();
      try {
        const res = await fetch(`/api/projects/${projectId}/stream`, {
          headers: { Authorization: `Bearer ${getToken()}` },
          signal: controller.signal,
        });
        if (res.status === 401) {
          try { await refreshSession(); continue; }
          catch { window.dispatchEvent(new Event("atlas:logout")); return; }
        }
        if (res.status === 501) { onStatus(false); return; } // disabled server-side: caller polls instead
        if (!res.ok) throw new Error(`stream ${res.status}`);
        onStatus(true);
        delay = 500;
        onChange();
        const reader = res.body.getReader();
        const decoder = new TextDecoder();
        let buf = "";
        for (;;) {
          const { value, done } = await reader.read();
          if (done) break;
          buf += decoder.decode(value, { stream: true });
          let i;
          while ((i = buf.indexOf("\n\n")) >= 0) {
            const chunk = buf.slice(0, i);
            buf = buf.slice(i + 2);
            if (chunk.startsWith("data:")) onChange();
          }
        }
      } catch {
        if (stopped) return;
      }
      onStatus(false);
      if (stopped) return;
      await new Promise((r) => setTimeout(r, delay));
      delay = Math.min(delay * 2, 8000);
    }
  }
  run();
  return () => { stopped = true; controller?.abort(); };
}
