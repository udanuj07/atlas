import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";

export default function ForgotPage() {
  const [email, setEmail] = useState("");
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");

  const submit = async (e) => {
    e.preventDefault();
    setError("");
    try { setResult(await api.forgot(email)); } catch (err) { setError(err.message); }
  };

  return (
    <form className="card auth" onSubmit={submit}>
      <h2>Reset your password</h2>
      {result ? (
        <>
          <p>{result.message}</p>
          {result.dev_reset_token && (
            <p className="muted small-text">
              Dev mode: <Link to={`/reset?token=${result.dev_reset_token}`}>open reset link</Link>
            </p>
          )}
        </>
      ) : (
        <>
          <p className="muted">Enter your email and we'll send you a reset link.</p>
          <label>Email<input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required /></label>
          {error && <p className="error" role="alert">{error}</p>}
          <button className="btn">Send reset link</button>
        </>
      )}
      <p className="muted"><Link to="/login">Back to log in</Link></p>
    </form>
  );
}
