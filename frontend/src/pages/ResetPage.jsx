import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api";
import PasswordInput, { passwordProblems } from "./PasswordInput";

export default function ResetPage() {
  const [params] = useSearchParams();
  const token = params.get("token") || "";
  const [pw, setPw] = useState("");
  const [done, setDone] = useState(false);
  const [error, setError] = useState("");

  const submit = async (e) => {
    e.preventDefault();
    setError("");
    if (passwordProblems(pw).length) return setError("Password needs 8+ characters, a letter and a number");
    try {
      await api.reset({ token, new_password: pw });
      setDone(true);
    } catch (err) { setError(err.message); }
  };

  if (!token) return <p className="center error">Missing reset token. <Link to="/forgot">Request a new link</Link></p>;
  return (
    <form className="card auth" onSubmit={submit}>
      <h2>Choose a new password</h2>
      {done ? (
        <p className="success">Password updated. <Link to="/login">Log in</Link></p>
      ) : (
        <>
          <PasswordInput label="New password" value={pw} onChange={(e) => setPw(e.target.value)}
            autoComplete="new-password" showRules />
          {error && <p className="error" role="alert">{error}</p>}
          <button className="btn">Reset password</button>
        </>
      )}
    </form>
  );
}
