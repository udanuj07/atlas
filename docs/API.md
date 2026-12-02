# Atlas REST API

Base path: `/api`. JSON in/out. Protected routes need `Authorization: Bearer <access_token>`.
Errors: `{"error": "message"}` with a 4xx/5xx status.

## Auth
| Method | Path | Body | Success |
|---|---|---|---|
| POST | `/auth/register` | `{email, name, password}` | 201 `{access_token, user}` + refresh cookie |
| POST | `/auth/login` | `{email, password}` | 200 `{access_token, user}` + refresh cookie; 401 bad credentials; 429 locked |
| POST | `/auth/refresh` | - (cookie) | 200 new `{access_token, user}` and a rotated cookie; 401 if missing/expired/revoked |
| POST | `/auth/logout` | - (cookie) | revokes this session's refresh token, clears the cookie |
| POST | `/auth/logout-all` | - | revokes every session of the user |
| POST | `/auth/forgot` | `{email}` | always 200 with the same message (no account enumeration) |
| POST | `/auth/reset` | `{token, new_password}` | 200; 400 if the token is invalid, expired or already used |
| GET | `/auth/me` | - | 200 `{user}` |
| PUT | `/auth/me` | `{name}` | 200 `{user}` |
| POST | `/auth/password` | `{current_password, new_password}` | 200 + fresh session (other devices are signed out); 403 if current is wrong |

**Password policy:** 8-128 characters, at least one letter and one number, not equal to the email.
Access tokens last 15 minutes (`JWT_EXPIRES_MINUTES`). The refresh token is an opaque random value in an
`httpOnly; SameSite=Strict; Path=/api/auth` cookie, valid 7 days (`REFRESH_TOKEN_DAYS`), and is single-use (rotated on every refresh).

## Projects (owner-scoped; other users' ids return 404)
| Method | Path | Notes |
|---|---|---|
| GET | `/projects` | list with `task_count`, `done_count` |
| POST | `/projects` | `{name, description?}` → 201 |
| GET | `/projects/:id` | includes `tasks` |
| PUT | `/projects/:id` | `{name?, description?}` |
| DELETE | `/projects/:id` | 204, cascades to tasks |

## Tasks
| Method | Path | Notes |
|---|---|---|
| POST | `/projects/:id/tasks` | `{title, description?, status?, priority?, due_date?}` → 201 |
| PUT | `/tasks/:id` | any subset of the fields above |
| DELETE | `/tasks/:id` | 204 |

`status`: `todo` \| `in_progress` \| `done`. `priority`: `low` \| `medium` \| `high`. `due_date`: `YYYY-MM-DD`.
Responses include a computed `overdue` boolean.

## Tags, comments, activity, export
- Tasks accept `tags` (list or comma string): lowercased, de-duplicated, max 5 of 20 chars each.
- `GET /tasks/:id/comments`, `POST /tasks/:id/comments {body (<=2000)}`, `DELETE /comments/:id` (author only).
- `GET /projects/:id/activity` → latest 30 events, newest first (task added/edited/moved/deleted, comments).
- `GET /projects/:id/export?format=csv|json` → file download. CSV cells starting with `= + - @` are prefixed with `'` to block spreadsheet formula injection.

## Time tracking
| Method | Path | Notes |
|---|---|---|
| POST | `/tasks/:id/timer/start` | starts a timer; **one running timer per user**, so starting another stops the previous. 409 if already running on this task |
| POST | `/tasks/:id/timer/stop` | stops it and logs the time; 409 if not running |
| GET | `/timer` | the user's running timer (with task title and project id) or `{timer: null}` |
| GET | `/tasks/:id/time` | all time entries, newest first |
| POST | `/tasks/:id/time` | manual entry `{minutes (1-1440), note?}` |
| DELETE | `/time/:id` | remove an entry |

Tasks also expose `estimate_minutes` (settable, 0-100000 or null), `tracked_seconds` (finished + running), `time_done_seconds`,
`timer_started_at` and `completed_at` (set when status becomes `done`, cleared if reopened).

## Task history
`GET /tasks/:id/history` → newest-first list of `{user, field, old, new, created_at}`. Every change to title, description, status,
priority, due date, tags or estimate is recorded (no-op saves are not). The first event has `field: "created"`.

## Analytics
`GET /projects/:id/analytics` →
- `summary`: `total, done, overdue, velocity_7d` (tasks completed per day over the last 7 days), `on_time_rate` (done on/before due date, or null),
  `estimate_minutes`, `tracked_seconds`
- `per_day` (last 14 days, UTC): `created, completed, remaining` (burndown: open tasks at end of day), `tracked_seconds`
- `by_status`, `by_priority`, and `by_task` (top 10 by time tracked)

## Real-time updates
`GET /projects/:id/stream` - Server-Sent Events (`text/event-stream`), auth via the normal `Authorization` header (so use `fetch`, not `EventSource`).
The server sends `data: {"type":"changed","project_id":N}` after any committed change to that project's tasks, time entries or activity, and a
`: keepalive` comment every 15 s. The event carries no task data; clients simply refetch. Typical latency is about 100 ms.

## Dashboard
`GET /stats` → `{projects, tasks, todo, in_progress, done, overdue}`

## AI
| Method | Path | Body | Response |
|---|---|---|---|
| POST | `/projects/:id/ai/breakdown` | `{apply: bool}` | preview: `{source, suggestions[]}`; apply: 201 `{source, tasks[]}` |
| POST | `/projects/:id/ai/summary` | - | `{source, summary}` |

`source` is `"ai"` (Anthropic Messages API) or `"fallback"` (offline planner, used when no API key is set,
the call fails, or the model output can't be parsed).

`POST /projects/:id/ai/ask {question (<=500)}` → `{source, answer}` - ask a free-form question about the project's tasks.

## Health
`GET /health` → `{status, database}` (503 if the DB is unreachable).
