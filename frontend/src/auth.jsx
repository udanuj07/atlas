import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api, refreshSession, setToken } from "./api";

const AuthContext = createContext(null);
export const useAuth = () => useContext(AuthContext);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);

  // On page load there is no in-memory token: try to restore the session from the refresh cookie.
  useEffect(() => {
    refreshSession()
      .then((d) => setUser(d.user))
      .catch(() => {})
      .finally(() => setLoading(false));
  }, []);

  const clear = useCallback(() => {
    setToken(null);
    setUser(null);
  }, []);

  useEffect(() => {
    window.addEventListener("atlas:logout", clear);
    return () => window.removeEventListener("atlas:logout", clear);
  }, [clear]);

  const authenticate = async (fn, body) => {
    const d = await fn(body);
    setToken(d.access_token);
    setUser(d.user);
    return d;
  };

  const value = {
    user,
    loading,
    setUser,
    login: (b) => authenticate(api.login, b),
    register: (b) => authenticate(api.register, b),
    changePassword: (b) => authenticate(api.changePassword, b), // server issues a fresh session
    logout: async () => { await api.logout().catch(() => {}); clear(); },
    logoutAll: async () => { await api.logoutAll().catch(() => {}); clear(); },
  };
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
