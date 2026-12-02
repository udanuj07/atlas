import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, downloadExport } from "../api";
import { fmtMinutes } from "../format";
import { connectLive } from "../live";
import Analytics from "./Analytics";
import TaskModal, { TimerButton } from "./TaskModal";

const COLUMNS = [
  ["todo", "To do"],
  ["in_progress", "In progress"],
  ["done", "Done"],
];
const label = (src) => (src === "ai" ? "AI" : "offline planner");

export default function ProjectPage() {
  const { id } = useParams();
  const [project, setProject] = useState(null);
  const [activity, setActivity] = useState([]);
  const [error, setError] = useState("");
  const [view, setView] = useState("board");
  const [live, setLive] = useState(false);
  const [version, setVersion] = useState(0); // bumps on every refetch; child panels watch it
  const [offset, setOffset] = useState(0); // server time minus client time
  const [quick, setQuick] = useState({ title: "", priority: "medium" });
  const [modal, setModal] = useState(undefined); // undefined = closed, null = new task, object = existing
  const [suggestions, setSuggestions] = useState(null);
  const [summary, setSummary] = useState(null);
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState(null);
  const [aiBusy, setAiBusy] = useState("");
  const [query, setQuery] = useState("");
  const [prio, setPrio] = useState("all");
  const [renaming, setRenaming] = useState(null);
  const [dragOver, setDragOver] = useState(null);

  const load = useCallback(
    () =>
      Promise.all([api.project(id), api.activity(id)])
        .then(([p, a]) => {
          setProject(p.project);
          setActivity(a.activity);
          setOffset(new Date(p.project.server_time) - Date.now());
          setVersion((v) => v + 1);
        })
        .catch((e) => setError(e.message)),
    [id]
  );

  // Real-time sync: refetch (debounced) whenever the server says this project changed.
  const timer = useRef(null);
  useEffect(() => {
    const refetch = () => {
      clearTimeout(timer.current);
      timer.current = setTimeout(load, 60);
    };
    const stop = connectLive(id, refetch, setLive);
    return () => { stop(); clearTimeout(timer.current); setLive(false); };
  }, [id, load]);
  useEffect(() => { load(); }, [load]);
  // Fallback: if the live stream is down (e.g. a proxy that buffers SSE), poll every 5 s instead.
  useEffect(() => {
    if (live) return undefined;
    const t = setInterval(load, 5000);
    return () => clearInterval(t);
  }, [live, load]);

  const guard = (fn) => async (...args) => {
    setError("");
    try { await fn(...args); } catch (e) { setError(e.message); }
  };
  const ai = (kind, fn) => guard(async () => {
    setAiBusy(kind);
    try { await fn(); } finally { setAiBusy(""); }
  });

  const addQuick = guard(async (e) => {
    e.preventDefault();
    await api.createTask(id, quick);
    setQuick({ title: "", priority: "medium" });
    await load();
  });
  const move = guard(async (task, status) => {
    if (task.status === status) return;
    await api.updateTask(task.id, { status });
    await load();
  });
  const remove = guard(async (task) => { await api.deleteTask(task.id); await load(); });
  const saveProject = guard(async (e) => {
    e.preventDefault();
    await api.updateProject(id, renaming);
    setRenaming(null);
    await load();
  });

  const suggest = ai("plan", async () => setSuggestions(await api.aiBreakdown(id)));
  const summarize = ai("summary", async () => setSummary(await api.aiSummary(id)));
  const applySuggestions = guard(async () => { await api.aiBreakdown(id, true); setSuggestions(null); await load(); });
  const askAi = (e) => { e.preventDefault(); return ai("ask", async () => setAnswer(await api.aiAsk(id, question)))(); };

  const onDrop = (status) => (e) => {
    e.preventDefault();
    setDragOver(null);
    const task = project.tasks.find((t) => t.id === Number(e.dataTransfer.getData("text/plain")));
    if (task) move(task, status);
  };

  if (!project) return error ? <p className="error">{error}</p> : <p className="muted">Loading…</p>;

  const matches = (t) =>
    (prio === "all" || t.priority === prio) &&
    [t.title, t.description, ...t.tags].join(" ").toLowerCase().includes(query.toLowerCase());
  // Keep an open modal pointed at the freshest copy of its task (so timers/history stay live).
  const modalTask = modal ? project.tasks.find((t) => t.id === modal.id) || modal : modal;

  return (
    <>
      <Link to="/" className="muted">← All projects</Link>
      {renaming ? (
        <form className="card row-form" onSubmit={saveProject}>
          <input value={renaming.name} required onChange={(e) => setRenaming({ ...renaming, name: e.target.value })} />
          <input value={renaming.description} placeholder="Description"
            onChange={(e) => setRenaming({ ...renaming, description: e.target.value })} />
          <button className="btn">Save</button>
          <button type="button" className="btn ghost" onClick={() => setRenaming(null)}>Cancel</button>
        </form>
      ) : (
        <>
          <div className="row between">
            <h1>
              {project.name}{" "}
              <span className={`live ${live ? "on" : ""}`} title={live ? "Changes appear instantly" : "Refreshing every 5 seconds"}>
                ● {live ? "Live" : "Auto-refresh"}
              </span>
            </h1>
            <div className="row">
              <button className="btn ghost small" onClick={() => downloadExport(id, "csv").catch((e) => setError(e.message))}>Export CSV</button>
              <button className="btn ghost small" onClick={() => downloadExport(id, "json").catch((e) => setError(e.message))}>Export JSON</button>
              <button className="btn ghost small"
                onClick={() => setRenaming({ name: project.name, description: project.description })}>Edit project</button>
            </div>
          </div>
          <p className="muted">{project.description}</p>
        </>
      )}

      <div className="tabs main">
        <button className={view === "board" ? "active" : ""} onClick={() => setView("board")}>Board</button>
        <button className={view === "analytics" ? "active" : ""} onClick={() => setView("analytics")}>Analytics</button>
      </div>
      {error && <p className="error">{error}</p>}

      {view === "analytics" ? (
        <Analytics projectId={id} version={version} />
      ) : (
        <>
          <section className="card ai">
            <div className="row between">
              <h3>✨ AI assistant</h3>
              <div className="row">
                <button className="btn ghost" onClick={summarize} disabled={!!aiBusy}>
                  {aiBusy === "summary" ? "Thinking…" : "Status summary"}
                </button>
                <button className="btn" onClick={suggest} disabled={!!aiBusy}>
                  {aiBusy === "plan" ? "Planning…" : "Suggest tasks"}
                </button>
              </div>
            </div>
            {summary && <p>{summary.summary} <small className="muted">({label(summary.source)})</small></p>}
            {suggestions && (
              <>
                <p className="muted">{suggestions.suggestions.length} suggestions ({label(suggestions.source)}):</p>
                <ul>
                  {suggestions.suggestions.map((s, i) => (
                    <li key={i}><strong>{s.title}</strong> <span className={`tag ${s.priority}`}>{s.priority}</span></li>
                  ))}
                </ul>
                <div className="row">
                  <button className="btn" onClick={applySuggestions}>Add all to board</button>
                  <button className="btn ghost" onClick={() => setSuggestions(null)}>Dismiss</button>
                </div>
              </>
            )}
            <form className="row" style={{ marginTop: 12 }} onSubmit={askAi}>
              <input style={{ flex: 1 }} placeholder="Ask about this project, e.g. “What should I do first?”"
                value={question} maxLength={500} required onChange={(e) => setQuestion(e.target.value)} />
              <button className="btn" disabled={!!aiBusy}>{aiBusy === "ask" ? "Thinking…" : "Ask"}</button>
            </form>
            {answer && <p className="answer">{answer.answer} <small className="muted">({label(answer.source)})</small></p>}
          </section>

          <form className="card row-form" onSubmit={addQuick}>
            <input placeholder="Quick add a task…" value={quick.title} required
              onChange={(e) => setQuick({ ...quick, title: e.target.value })} />
            <select value={quick.priority} onChange={(e) => setQuick({ ...quick, priority: e.target.value })}>
              <option value="low">Low</option><option value="medium">Medium</option><option value="high">High</option>
            </select>
            <button className="btn">Add</button>
            <button type="button" className="btn ghost" onClick={() => setModal(null)}>Full form…</button>
          </form>

          <div className="row filters">
            <input placeholder="Search title, description or tag…" value={query} onChange={(e) => setQuery(e.target.value)} />
            <select value={prio} onChange={(e) => setPrio(e.target.value)}>
              <option value="all">All priorities</option>
              <option value="high">High</option><option value="medium">Medium</option><option value="low">Low</option>
            </select>
          </div>

          <div className="board">
            {COLUMNS.map(([status, title]) => {
              const items = project.tasks.filter((t) => t.status === status && matches(t));
              return (
                <div
                  className={`column ${dragOver === status ? "over" : ""}`}
                  key={status}
                  onDragOver={(e) => { e.preventDefault(); setDragOver(status); }}
                  onDragLeave={() => setDragOver(null)}
                  onDrop={onDrop(status)}
                >
                  <h3>{title} <span className="muted">({items.length})</span></h3>
                  {items.map((t) => (
                    <div className="card task" key={t.id} draggable
                      onDragStart={(e) => e.dataTransfer.setData("text/plain", String(t.id))}>
                      <div className="row between">
                        <button className="linkbtn" onClick={() => setModal(t)}><strong>{t.title}</strong></button>
                        <span className={`tag ${t.priority}`}>{t.priority}</span>
                      </div>
                      {t.description && <p className="muted small-text">{t.description}</p>}
                      {t.tags.length > 0 && <div className="row">{t.tags.map((g) => <span className="chip" key={g}>#{g}</span>)}</div>}
                      <div className="row">
                        <TimerButton task={t} offset={offset} onChange={load} />
                        {t.estimate_minutes != null && <small className="muted">/ {fmtMinutes(t.estimate_minutes)}</small>}
                        {t.due_date && <small className={t.overdue ? "error" : "muted"}>{t.overdue ? "Overdue · " : "Due "}{t.due_date}</small>}
                      </div>
                      <div className="row">
                        {COLUMNS.filter(([s]) => s !== status).map(([s, l]) => (
                          <button key={s} className="btn ghost small" onClick={() => move(t, s)}>→ {l}</button>
                        ))}
                        <button className="btn ghost small" onClick={() => setModal(t)}>Open · 💬 {t.comment_count}</button>
                        <button className="btn ghost small" onClick={() => remove(t)}>✕</button>
                      </div>
                    </div>
                  ))}
                </div>
              );
            })}
          </div>

          <h2>Activity</h2>
          <section className="card">
            {activity.length === 0 ? <p className="muted">Nothing yet.</p> : (
              <ul className="feed">
                {activity.map((a) => (
                  <li key={a.id}>
                    <strong>{a.user}</strong> {a.text}{" "}
                    <small className="muted">{new Date(a.created_at).toLocaleString()}</small>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </>
      )}

      {modal !== undefined && (
        <TaskModal task={modalTask} projectId={id} offset={offset} version={version}
          onSaved={load} onClose={() => setModal(undefined)} />
      )}
    </>
  );
}
