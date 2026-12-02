import { useState } from "react";

export function passwordProblems(pw) {
  const p = [];
  if (pw.length < 8) p.push("8+ characters");
  if (!/[A-Za-z]/.test(pw)) p.push("a letter");
  if (!/\d/.test(pw)) p.push("a number");
  return p;
}

// Password field with show/hide and an optional live requirements hint.
export default function PasswordInput({ label, value, onChange, autoComplete, showRules = false }) {
  const [show, setShow] = useState(false);
  const missing = passwordProblems(value);
  return (
    <label>
      {label}
      <span className="pw">
        <input
          type={show ? "text" : "password"}
          value={value}
          onChange={onChange}
          autoComplete={autoComplete}
          required
        />
        <button type="button" className="btn ghost small" onClick={() => setShow(!show)} aria-label="Show or hide password">
          {show ? "Hide" : "Show"}
        </button>
      </span>
      {showRules && value && (
        <small className={missing.length ? "muted" : "success"}>
          {missing.length ? `Needs ${missing.join(", ")}` : "Looks good"}
        </small>
      )}
    </label>
  );
}
