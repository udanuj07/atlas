import { useState } from "react";
import { api } from "../api";
import { useAuth } from "../auth";
import PasswordInput from "./PasswordInput";

export default function ProfilePage() {
  const { user, setUser, changePassword, logoutAll } = useAuth();
  const [name, setName] = useState(user.name);
  const [pw, setPw] = useState({ current_password: "", new_password: "" });
  const [msg, setMsg] = useState({ type: "", text: "" });

  const run = (fn, ok) => async (e) => {
    e?.preventDefault();
    try {
      await fn();
      setMsg({ type: "success", text: ok });
    } catch (err) {
      setMsg({ type: "error", text: err.message });
    }
  };

  return (
    <div className="narrow">
      <h1>Profile</h1>
      <p className="muted">{user.email}</p>
      <form className="card" onSubmit={run(async () => setUser((await api.updateMe({ name })).user), "Name updated")}>
        <label>Display name<input value={name} onChange={(e) => setName(e.target.value)} required /></label>
        <button className="btn">Save name</button>
      </form>
      <form
        className="card"
        onSubmit={run(async () => {
          await changePassword(pw);
          setPw({ current_password: "", new_password: "" });
        }, "Password changed. Other devices were signed out.")}
      >
        <h3>Change password</h3>
        <PasswordInput label="Current password" value={pw.current_password} autoComplete="current-password"
          onChange={(e) => setPw({ ...pw, current_password: e.target.value })} />
        <PasswordInput label="New password" value={pw.new_password} autoComplete="new-password" showRules
          onChange={(e) => setPw({ ...pw, new_password: e.target.value })} />
        <button className="btn">Update password</button>
      </form>
      <div className="card">
        <h3>Sessions</h3>
        <p className="muted small-text">Sign out of Atlas on every device, including this one.</p>
        <button className="btn ghost" onClick={logoutAll}>Log out everywhere</button>
      </div>
      {msg.text && <p className={msg.type} role="status">{msg.text}</p>}
    </div>
  );
}
