import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import { fmtDuration, fmtMinutes, when } from "../format";
import TaskComments from "./TaskComments";
import { useNow } from "./useNow";

const FIELD_LABEL = {
  title: "title", description: "description", status: "status", priority: "priority",
  due_date: "due date", tags: "tags", estimate_minutes: "estimate (min)",
};
const pretty = (v) => (v == null || v === "" ? "none" : String(v).replace("_", " "));

function DetailsForm({ task, projectId, onSaved, onClose }) {
  const isNew = !task;
  const est = task?.estimate_minutes ?? "";
  const [f, setF] = useState({
    title: task?.title || "",
    description: task?.description || "",
    status: task?.status || "todo",
    priority: task?.priority || "medium",
    due_date: task?.due_date || "",
    tags: (task?.tags || []).join(", "),
    estH: est === "" ? "" : Math.floor(est / 60),
    estM: est === "" ? "" : est % 60,
  });
  const [error, setError] = useState("");
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });

  const submit = async (e) => {
    e.preventDefault();
    setError("");
    const hasEst = f.estH !== "" || f.estM !== "";
    const body = {
      title: f.title, description: f.description, status: f.status, priority: f.priority,
      due_date: f.due_date || null, tags: f.tags,
      estimate_minutes: hasEst ? Number(f.estH || 0) * 60 + Number(f.estM || 0) : null,
    };
    try {
      if (isNew) await api.createTask(projectId, body);
      else await api.updateTask(task.id, body);
      onSaved();
      onClose();
    } catch (err) { setError(err.message); }
  };

  return (
    <form onSubmit={submit} className="tform">
      <label>Title<input value={f.title} onChange={set("title")} required maxLength={200} autoFocus /></label>
      <label>Description<textarea rows={3} value={f.description} onChange={set("description")} /></label>
      <div className="two">
        <label>Status
          <select value={f.status} onChange={set("status")}>
            <option value="todo">To do</option><option value="in_progress">In progress</option><option value="done">Done</option>
          </select>
        </label>
        <label>Priority
          <select value={f.priority} onChange={set("priority")}>
            <option value="low">Low</option><option value="medium">Medium</option><option value="high">High</option>
          </select>
        </label>
      </div>
      <div className="two">
        <label>Due date<input type="date" value={f.due_date} onChange={set("due_date")} /></label>
        <label>Time estimate
          <span className="row">
            <input type="number" min="0" max="1600" placeholder="h" value={f.estH} onChange={set("estH")} style={{ width: 70 }} />
            <input type="number" min="0" max="59" placeholder="m" value={f.estM} onChange={set("estM")} style={{ width: 70 }} />
          </span>
        </label>
      </div>
      <label>Tags (comma separated, max 5)<input value={f.tags} onChange={set("tags")} placeholder="backend, api" /></label>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="row">
        <button className="btn">{isNew ? "Create task" : "Save changes"}</button>
        <button type="button" className="btn ghost" onClick={onClose}>Cancel</button>
      </div>
    </form>
  );
}

export function TimerButton({ task, offset, onChange, small = true }) {
  const now = useNow(!!task.timer_started_at, offset);
  const running = !!task.timer_started_at;
  const secs = task.time_done_seconds + (running ? (now - new Date(task.timer_started_at)) / 1000 : 0);
  const toggle = async () => {
    try {
      await (running ? api.stopTimer(task.id) : api.startTimer(task.id));
    } finally {
      window.dispatchEvent(new Event("atlas:timer"));
      onChange();
    }
  };
  return (
    <button type="button" className={`btn ${running ? "" : "ghost"} ${small ? "small" : ""}`}
      onClick={toggle} aria-label={running ? "Stop timer" : "Start timer"} data-running={running}>
      {running ? "■" : "▶"} {fmtDuration(secs)}
    </button>
  );
}

function TimePanel({ task, offset, version, onChange }) {
  const [data, setData] = useState(null);
  const [mins, setMins] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState("");
  const load = useCallback(() => api.taskTime(task.id).then(setData).catch((e) => setError(e.message)), [task.id]);
  useEffect(() => { load(); }, [load, version]);

  const add = async (e) => {
    e.preventDefault();
    setError("");
    try {
      await api.logTime(task.id, { minutes: Number(mins), note });
      setMins(""); setNote("");
      onChange();
    } catch (err) { setError(err.message); }
  };
  const del = async (id) => { await api.deleteTime(id).catch((e) => setError(e.message)); onChange(); };

  if (!data) return <p className="muted">{error || "Loading…"}</p>;
  const est = task.estimate_minutes;
  const pct = est ? Math.min(100, Math.round((100 * task.tracked_seconds) / 60 / est)) : null;
  return (
    <div className="tform">
      <div className="row between">
        <div>
          <strong>{fmtDuration(task.tracked_seconds)}</strong> tracked
          {est != null && <span className="muted"> of {fmtMinutes(est)} estimated</span>}
        </div>
        <TimerButton task={task} offset={offset} onChange={onChange} small={false} />
      </div>
      {pct != null && <div className="bar"><div style={{ width: `${pct}%`, background: task.tracked_seconds / 60 > est ? "var(--danger)" : undefined }} /></div>}
      <form className="row" onSubmit={add}>
        <input type="number" min="1" max="1440" placeholder="minutes" value={mins} required
          onChange={(e) => setMins(e.target.value)} style={{ width: 100 }} />
        <input placeholder="What did you do? (optional)" value={note} maxLength={200}
          onChange={(e) => setNote(e.target.value)} style={{ flex: 1 }} />
        <button className="btn small">Log time</button>
      </form>
      {error && <p className="error">{error}</p>}
      <ul className="feed">
        {data.entries.length === 0 && <li className="muted">No time logged yet.</li>}
        {data.entries.map((e) => (
          <li key={e.id}>
            <strong>{e.running ? "running…" : fmtDuration(e.seconds)}</strong>{" "}
            <span className="muted">{when(e.started_at)}</span> {e.note && <em>· {e.note}</em>}
            {!e.running && <button className="btn ghost small" style={{ marginLeft: 6 }} onClick={() => del(e.id)}>✕</button>}
          </li>
        ))}
      </ul>
    </div>
  );
}

function HistoryPanel({ task, version }) {
  const [items, setItems] = useState(null);
  useEffect(() => { api.taskHistory(task.id).then((d) => setItems(d.history)).catch(() => setItems([])); }, [task.id, version]);
  if (!items) return <p className="muted">Loading…</p>;
  return (
    <ul className="feed">
      {items.map((e) => (
        <li key={e.id}>
          <strong>{e.user}</strong>{" "}
          {e.field === "created" ? <>created this task</> : (
            <>changed {FIELD_LABEL[e.field] || e.field} from <em>{pretty(e.old)}</em> to <em>{pretty(e.new)}</em></>
          )}{" "}
          <small className="muted">{when(e.created_at)}</small>
        </li>
      ))}
    </ul>
  );
}

export default function TaskModal({ task, projectId, offset, version, onSaved, onClose }) {
  const [tab, setTab] = useState("details");
  useEffect(() => {
    const onKey = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const tabs = task ? [["details", "Details"], ["time", "Time"], ["history", "History"], ["comments", `Comments (${task.comment_count})`]] : [["details", "New task"]];
  return (
    <div className="overlay" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="modal" role="dialog" aria-modal="true" aria-label={task ? task.title : "New task"}>
        <div className="row between">
          <h2 style={{ margin: 0 }}>{task ? task.title : "New task"}</h2>
          <button className="btn ghost small" onClick={onClose} aria-label="Close">✕</button>
        </div>
        <div className="tabs">
          {tabs.map(([k, l]) => (
            <button key={k} className={tab === k ? "active" : ""} onClick={() => setTab(k)}>{l}</button>
          ))}
        </div>
        {tab === "details" && <DetailsForm task={task} projectId={projectId} onSaved={onSaved} onClose={onClose} />}
        {tab === "time" && <TimePanel task={task} offset={offset} version={version} onChange={onSaved} />}
        {tab === "history" && <HistoryPanel task={task} version={version} />}
        {tab === "comments" && <TaskComments taskId={task.id} onChange={onSaved} />}
      </div>
    </div>
  );
}
