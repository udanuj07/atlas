import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "./api";
import { fmtDuration } from "./format";
import { useNow } from "./pages/useNow";

// Header pill showing the timer that is running anywhere in Atlas (one timer per user).
export default function RunningTimer() {
  const [t, setT] = useState(null);
  const [offset, setOffset] = useState(0);
  const refresh = useCallback(
    () => api.currentTimer().then((d) => {
      setT(d.timer);
      if (d.timer) setOffset(new Date(d.timer.server_time) - Date.now());
    }).catch(() => {}),
    []
  );
  useEffect(() => {
    refresh();
    window.addEventListener("atlas:timer", refresh);
    window.addEventListener("focus", refresh);
    return () => {
      window.removeEventListener("atlas:timer", refresh);
      window.removeEventListener("focus", refresh);
    };
  }, [refresh]);

  const now = useNow(!!t, offset);
  if (!t) return null;
  const secs = (now - new Date(t.started_at)) / 1000;
  const stop = async () => {
    await api.stopTimer(t.task_id).catch(() => {});
    window.dispatchEvent(new Event("atlas:timer"));
  };
  return (
    <div className="runtimer" role="status">
      <span className="dot" />
      <Link to={`/projects/${t.project_id}`}>{t.task_title}</Link>
      <strong>{fmtDuration(secs)}</strong>
      <button className="btn small" onClick={stop} aria-label="Stop running timer">■</button>
    </div>
  );
}
