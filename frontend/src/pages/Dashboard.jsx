import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";

export default function Dashboard() {
  const [projects, setProjects] = useState([]);
  const [stats, setStats] = useState(null);
  const [form, setForm] = useState({ name: "", description: "" });
  const [error, setError] = useState("");

  const load = () =>
    Promise.all([api.projects(), api.stats()])
      .then(([p, s]) => {
        setProjects(p.projects);
        setStats(s);
      })
      .catch((e) => setError(e.message));

  useEffect(() => { load(); }, []);

  const create = async (e) => {
    e.preventDefault();
    setError("");
    try {
      await api.createProject(form);
      setForm({ name: "", description: "" });
      load();
    } catch (err) {
      setError(err.message);
    }
  };

  const remove = async (id) => {
    if (!window.confirm("Delete this project and all its tasks?")) return;
    await api.deleteProject(id).catch((e) => setError(e.message));
    load();
  };

  return (
    <>
      {stats && (
        <section className="stats">
          {[
            ["Projects", stats.projects],
            ["To do", stats.todo],
            ["In progress", stats.in_progress],
            ["Done", stats.done],
            ["Overdue", stats.overdue],
          ].map(([label, n]) => (
            <div className={`card stat ${label === "Overdue" && n > 0 ? "danger" : ""}`} key={label}>
              <strong>{n}</strong>
              <span className="muted">{label}</span>
            </div>
          ))}
        </section>
      )}

      <form className="card row-form" onSubmit={create}>
        <input
          placeholder="New project name"
          value={form.name}
          onChange={(e) => setForm({ ...form, name: e.target.value })}
          required
        />
        <input
          placeholder="Goal / description (helps the AI planner)"
          value={form.description}
          onChange={(e) => setForm({ ...form, description: e.target.value })}
        />
        <button className="btn">Add project</button>
      </form>
      {error && <p className="error">{error}</p>}

      <h2>Your projects</h2>
      {projects.length === 0 && <p className="muted">No projects yet - create one above.</p>}
      <div className="grid">
        {projects.map((p) => {
          const pct = p.task_count ? Math.round((100 * p.done_count) / p.task_count) : 0;
          return (
            <div className="card" key={p.id}>
              <h3><Link to={`/projects/${p.id}`}>{p.name}</Link></h3>
              <p className="muted">{p.description || "No description"}</p>
              <div className="bar"><div style={{ width: `${pct}%` }} /></div>
              <div className="row between">
                <small className="muted">{p.done_count}/{p.task_count} done</small>
                <button className="btn ghost small" onClick={() => remove(p.id)}>Delete</button>
              </div>
            </div>
          );
        })}
      </div>
    </>
  );
}
