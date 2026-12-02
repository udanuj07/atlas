// The access token lives in memory only (not localStorage), so XSS can't read it from storage.
// The long-lived refresh token is an httpOnly cookie that JS never sees.
let accessToken = null;
export const getToken = () => accessToken;
export const setToken = (t) => { accessToken = t; };

// Auth endpoints that must never trigger a refresh-and-retry.
const NO_REFRESH = ["/auth/login", "/auth/register", "/auth/refresh", "/auth/forgot", "/auth/reset"];

let refreshing = null; // single-flight: concurrent 401s share one refresh call
export function refreshSession() {
  if (!refreshing) {
    refreshing = fetch("/api/auth/refresh", { method: "POST" })
      .then(async (res) => {
        if (!res.ok) throw new Error("Session expired");
        const data = await res.json();
        accessToken = data.access_token;
        return data;
      })
      .finally(() => { refreshing = null; });
  }
  return refreshing;
}

async function request(method, path, body, retry = true) {
  const headers = { "Content-Type": "application/json" };
  if (accessToken) headers.Authorization = `Bearer ${accessToken}`;

  const res = await fetch(`/api${path}`, {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });

  if (res.status === 401 && retry && !NO_REFRESH.includes(path)) {
    try {
      await refreshSession();
      return request(method, path, body, false);
    } catch {
      accessToken = null;
      window.dispatchEvent(new Event("atlas:logout"));
      throw new Error("Your session expired. Please log in again.");
    }
  }

  if (res.status === 204) return null;
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `Request failed (${res.status})`);
  return data;
}

export const api = {
  register: (b) => request("POST", "/auth/register", b),
  login: (b) => request("POST", "/auth/login", b),
  logout: () => request("POST", "/auth/logout"),
  logoutAll: () => request("POST", "/auth/logout-all"),
  forgot: (email) => request("POST", "/auth/forgot", { email }),
  reset: (b) => request("POST", "/auth/reset", b),
  me: () => request("GET", "/auth/me"),
  updateMe: (b) => request("PUT", "/auth/me", b),
  changePassword: (b) => request("POST", "/auth/password", b),
  stats: () => request("GET", "/stats"),
  projects: () => request("GET", "/projects"),
  project: (id) => request("GET", `/projects/${id}`),
  createProject: (b) => request("POST", "/projects", b),
  updateProject: (id, b) => request("PUT", `/projects/${id}`, b),
  deleteProject: (id) => request("DELETE", `/projects/${id}`),
  createTask: (pid, b) => request("POST", `/projects/${pid}/tasks`, b),
  updateTask: (id, b) => request("PUT", `/tasks/${id}`, b),
  deleteTask: (id) => request("DELETE", `/tasks/${id}`),
  comments: (tid) => request("GET", `/tasks/${tid}/comments`),
  addComment: (tid, body) => request("POST", `/tasks/${tid}/comments`, { body }),
  deleteComment: (id) => request("DELETE", `/comments/${id}`),
  activity: (pid) => request("GET", `/projects/${pid}/activity`),
  startTimer: (tid) => request("POST", `/tasks/${tid}/timer/start`),
  stopTimer: (tid) => request("POST", `/tasks/${tid}/timer/stop`),
  currentTimer: () => request("GET", "/timer"),
  taskTime: (tid) => request("GET", `/tasks/${tid}/time`),
  logTime: (tid, b) => request("POST", `/tasks/${tid}/time`, b),
  deleteTime: (id) => request("DELETE", `/time/${id}`),
  taskHistory: (tid) => request("GET", `/tasks/${tid}/history`),
  analytics: (pid) => request("GET", `/projects/${pid}/analytics`),
  aiAsk: (pid, question) => request("POST", `/projects/${pid}/ai/ask`, { question }),
  aiBreakdown: (pid, apply = false) => request("POST", `/projects/${pid}/ai/breakdown`, { apply }),
  aiSummary: (pid) => request("POST", `/projects/${pid}/ai/summary`),
};

// Download an export through fetch so the Authorization header is sent.
export async function downloadExport(pid, format) {
  const get = () =>
    fetch(`/api/projects/${pid}/export?format=${format}`, {
      headers: { Authorization: `Bearer ${accessToken}` },
    });
  let res = await get();
  if (res.status === 401) {
    await refreshSession();
    res = await get();
  }
  if (!res.ok) throw new Error("Export failed");
  const blob = await res.blob();
  const name = /filename="([^"]+)"/.exec(res.headers.get("Content-Disposition") || "")?.[1] || `export.${format}`;
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = name;
  a.click();
  URL.revokeObjectURL(a.href);
}
