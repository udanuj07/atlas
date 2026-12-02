import { useEffect, useState } from "react";
import { api } from "../api";
import { useAuth } from "../auth";

export default function TaskComments({ taskId, onChange }) {
  const { user } = useAuth();
  const [items, setItems] = useState(null);
  const [text, setText] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    api.comments(taskId).then((d) => setItems(d.comments)).catch((e) => setError(e.message));
  }, [taskId]);

  const add = async (e) => {
    e.preventDefault();
    try {
      const d = await api.addComment(taskId, text);
      setItems([...items, d.comment]);
      setText("");
      onChange();
    } catch (err) { setError(err.message); }
  };
  const remove = async (id) => {
    try {
      await api.deleteComment(id);
      setItems(items.filter((c) => c.id !== id));
      onChange();
    } catch (err) { setError(err.message); }
  };

  if (!items) return <p className="muted small-text">{error || "Loading…"}</p>;
  return (
    <div className="comments">
      {items.map((c) => (
        <div className="comment" key={c.id}>
          <strong>{c.author}</strong> <small>{new Date(c.created_at).toLocaleString()}</small>
          {c.user_id === user.id && (
            <button className="btn ghost small" style={{ marginLeft: 6 }} onClick={() => remove(c.id)}>✕</button>
          )}
          <div>{c.body}</div>
        </div>
      ))}
      <form className="row" onSubmit={add}>
        <input style={{ flex: 1 }} placeholder="Add a comment…" value={text} required maxLength={2000}
          onChange={(e) => setText(e.target.value)} />
        <button className="btn small">Post</button>
      </form>
      {error && <small className="error">{error}</small>}
    </div>
  );
}
