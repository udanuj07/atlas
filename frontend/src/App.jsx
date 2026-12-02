import { useEffect, useState } from "react";
import { Link, Navigate, Route, Routes } from "react-router-dom";
import { useAuth } from "./auth";
import AuthPage from "./pages/AuthPage";
import Dashboard from "./pages/Dashboard";
import ForgotPage from "./pages/ForgotPage";
import ProfilePage from "./pages/ProfilePage";
import ResetPage from "./pages/ResetPage";
import RunningTimer from "./RunningTimer";
import ProjectPage from "./pages/ProjectPage";

function Protected({ children }) {
  const { user, loading } = useAuth();
  if (loading) return <p className="center muted">Loading…</p>;
  return user ? children : <Navigate to="/login" replace />;
}

export default function App() {
  const { user, logout } = useAuth();
  const [theme, setTheme] = useState(() => {
    try { return localStorage.getItem("atlas_theme") || "light"; } catch { return "light"; }
  });
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try { localStorage.setItem("atlas_theme", theme); } catch { /* storage unavailable */ }
  }, [theme]);
  return (
    <>
      <header className="topbar">
        <Link to="/" className="brand">◎ Atlas</Link>
        <div className="row">
          <button className="btn ghost small" aria-label="Toggle dark mode"
            onClick={() => setTheme(theme === "dark" ? "light" : "dark")}>
            {theme === "dark" ? "☀ Light" : "🌙 Dark"}
          </button>
          {user && <RunningTimer />}
          {user && (
            <>
              <Link to="/profile" className="muted">{user.name}</Link>
              <button className="btn ghost" onClick={logout}>Log out</button>
            </>
          )}
        </div>
      </header>
      <main className="container">
        <Routes>
          <Route path="/login" element={user ? <Navigate to="/" /> : <AuthPage mode="login" />} />
          <Route path="/forgot" element={<ForgotPage />} />
          <Route path="/reset" element={<ResetPage />} />
          <Route path="/register" element={user ? <Navigate to="/" /> : <AuthPage mode="register" />} />
          <Route path="/" element={<Protected><Dashboard /></Protected>} />
          <Route path="/profile" element={<Protected><ProfilePage /></Protected>} />
          <Route path="/projects/:id" element={<Protected><ProjectPage /></Protected>} />
          <Route path="*" element={<Navigate to="/" />} />
        </Routes>
      </main>
    </>
  );
}
