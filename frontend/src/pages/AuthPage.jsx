import { useState } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "../auth";
import PasswordInput, { passwordProblems } from "./PasswordInput";

export default function AuthPage({ mode }) {
  const { login, register } = useAuth();
  const isLogin = mode === "login";
  const [form, setForm] = useState({ name: "", email: "", password: "" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });

  const submit = async (e) => {
    e.preventDefault();
    setError("");
    if (!isLogin && passwordProblems(form.password).length) {
      setError("Password needs 8+ characters, a letter and a number");
      return;
    }
    setBusy(true);
    try {
      await (isLogin ? login({ email: form.email, password: form.password }) : register(form));
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <form className="card auth" onSubmit={submit}>
      <h2>{isLogin ? "Welcome back" : "Create your account"}</h2>
      {!isLogin && (
        <label>Name<input value={form.name} onChange={set("name")} autoComplete="name" required /></label>
      )}
      <label>Email<input type="email" value={form.email} onChange={set("email")} autoComplete="email" required /></label>
      <PasswordInput
        label="Password"
        value={form.password}
        onChange={set("password")}
        autoComplete={isLogin ? "current-password" : "new-password"}
        showRules={!isLogin}
      />
      {error && <p className="error" role="alert">{error}</p>}
      <button className="btn" disabled={busy}>{busy ? "…" : isLogin ? "Log in" : "Sign up"}</button>
      <p className="muted">
        {isLogin ? (
          <>
            No account? <Link to="/register">Sign up</Link> · <Link to="/forgot">Forgot password?</Link>
          </>
        ) : (
          <>Have an account? <Link to="/login">Log in</Link></>
        )}
      </p>
    </form>
  );
}
