import { useEffect, useState } from "react";
import { api } from "../api";
import { fmtDuration, fmtMinutes } from "../format";
import { BarChart, HBars, LineChart } from "./Charts";

const short = (iso) => iso.slice(5).replace("-", "/");

export default function Analytics({ projectId, version }) {
  const [d, setD] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api.analytics(projectId).then(setD).catch((e) => setError(e.message));
  }, [projectId, version]); // refetches whenever live sync reports a change

  if (error) return <p className="error">{error}</p>;
  if (!d) return <p className="muted">Loading analytics…</p>;
  const s = d.summary;
  const pct = (n) => (n == null ? "-" : `${Math.round(n * 100)}%`);
  const tiles = [
    ["Completion", s.total ? `${Math.round((100 * s.done) / s.total)}%` : "-"],
    ["Velocity", `${s.velocity_7d}/day`],
    ["On-time", pct(s.on_time_rate)],
    ["Overdue", s.overdue, s.overdue > 0],
    ["Time tracked", fmtDuration(s.tracked_seconds)],
    ["Estimated", fmtMinutes(s.estimate_minutes || null)],
  ];

  return (
    <>
      <section className="stats">
        {tiles.map(([label, value, bad]) => (
          <div className={`card stat ${bad ? "danger" : ""}`} key={label}>
            <strong>{value}</strong><span className="muted">{label}</span>
          </div>
        ))}
      </section>

      <div className="charts">
        <div className="card">
          <LineChart title="Burndown: open tasks at end of day" data={d.per_day.map((p) => ({ label: short(p.date), value: p.remaining }))} />
        </div>
        <div className="card">
          <BarChart title="Tasks completed per day" color="#16a34a" data={d.per_day.map((p) => ({ label: short(p.date), value: p.completed }))} />
        </div>
        <div className="card">
          <BarChart title="Time tracked per day (minutes)" color="#f59e0b" unit="m"
            data={d.per_day.map((p) => ({ label: short(p.date), value: Math.round(p.tracked_seconds / 60) }))} />
        </div>
        <div className="card">
          <HBars title="By status" data={[
            { label: "To do", value: d.by_status.todo || 0, color: "#94a3b8" },
            { label: "In progress", value: d.by_status.in_progress || 0, color: "#4f46e5" },
            { label: "Done", value: d.by_status.done || 0, color: "#16a34a" },
          ]} />
          <HBars title="By priority" data={[
            { label: "High", value: d.by_priority.high || 0, color: "#dc2626" },
            { label: "Medium", value: d.by_priority.medium || 0, color: "#f59e0b" },
            { label: "Low", value: d.by_priority.low || 0, color: "#16a34a" },
          ]} />
        </div>
      </div>

      <h3>Time by task</h3>
      <div className="card">
        {d.by_task.length === 0 ? (
          <p className="muted">No time tracked yet. Start a timer on a task.</p>
        ) : (
          <table className="table">
            <thead><tr><th>Task</th><th>Tracked</th><th>Estimate</th><th>Used</th></tr></thead>
            <tbody>
              {d.by_task.map((t) => {
                const used = t.estimate_minutes ? Math.round((100 * t.tracked_seconds) / 60 / t.estimate_minutes) : null;
                return (
                  <tr key={t.task_id}>
                    <td>{t.title}</td>
                    <td>{fmtDuration(t.tracked_seconds)}</td>
                    <td>{fmtMinutes(t.estimate_minutes)}</td>
                    <td className={used > 100 ? "error" : ""}>{used == null ? "-" : `${used}%`}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>
    </>
  );
}
