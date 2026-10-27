---
chain: cs10008-parental-features-v2
seq: 3
parent: HANDOFF_cs10008_parental-features-v2_audit-fixes_2026-10-18.md
date: 2026-10-18
status: in_progress
---

# Handoff seq 3 — Login 500 fixed; dashboard spinner now the next blocker

## Goal

Continue the work from seq 2. Three steps in the immediate term:

1. **Get the dashboard to load data** after the user logs in. Currently it shows only the page title and a "Đang tải dữ liệu..." spinner that never resolves. (User reported this with a screenshot of the dashboard after successfully logging in.)
2. **Finish the audit fixes** from `PLAN_fix_audit_issues_2026-10-17.md`. Group A and start of Group B were completed in seq 2. Still TODO: B (#14 enroll auth, #15 WS auth, #16 audit filter, more XSS in other templates), C (most agent issues), D (config), #19 test fix.
3. **Verify end-to-end** that the server runs, the agent can connect, the dashboard reflects real data.

## Where We Are

**Done in seq 2:** Audit Group A (server render & API contract) + start of Group B (XSS in `requests.html` and `child_detail.html`). Test status at end of seq 2 was unknown — pytest was not re-run after the XSS work.

**Done in this session (seq 3, in order):**
1. **Diagnosed login HTTP 500** with full traceback via `TestClient` reproduction. Root cause: `slowapi`'s `@limiter.limit` decorator requires a `response: Response` parameter in the endpoint signature so it can inject rate-limit headers. Without it, `slowapi` raises `Exception: parameter 'response' must be an instance of starlette.responses.Response` from inside its wrapper, which becomes an unhandled 500.
2. **Fixed 7 endpoints** by adding `response: Response` parameter:
   - `server/routers/auth.py` — `login`, `get_me`
   - `server/routers/devices.py` — `enroll_device`, `heartbeat`
   - `server/routers/events.py` — `push_events`
   - `server/routers/policies.py` — `update_policy`
   - `server/routers/requests.py` — `create_request`
3. **Verified with TestClient**:
   - `POST /api/auth/login` with `admin` / `wrong` → 401
   - `POST /api/auth/login` with `admin` / `admin123` → 200 + valid JWT
4. The user restarted the server and successfully logged in. The dashboard now renders the title but no data.

**In progress (paused at user request for handoff):** Diagnose why the dashboard spinner never resolves.

## What We Tried

1. **Direct traceback via TestClient** — `python -c "from fastapi.testclient import TestClient; ..."` reproduced the exact `slowapi` exception in stderr. This was the cheapest way to get the full stack trace without bothering the user to dig up logs.
2. **Audit the 7 endpoints with `@limiter.limit`** using Grep. Confirmed none of them had `response: Response` before this session. The previous session only patched `auth.py` for the `RATE_LIMIT_AUTH_ME` import location (per `errors.md #4`).
3. **Verified with TestClient, not the running uvicorn server**, because the TestClient captures and prints the full traceback automatically. The running server only logs to its own console.
4. **Did not try**: opening `dashboard.html` or `policy_edit.html` in this session. The audit's #2 only named `requests.html` and `child_detail.html`. I assumed the dashboard wasn't affected because it wasn't named. **This assumption was wrong** — the user's screenshot proves it.

## Evidence & Data

**Login fix verification (from this session):**
```
wrong pwd status: 401
right pwd status: 200
token prefix: eyJhbGciOiJIUzI1NiIsInR5cCI6Ik
```

**Admin user from previous session** (still valid):
```
id=1, username='admin', role='admin', active=True, hash_prefix='$2b$12$'
```
A second broken user exists: `id=2, username='a', hash_prefix='x'` (1-char hash, leftover from earlier testing). Not a blocker, but should be cleaned up at some point.

**User screenshot of broken dashboard:**
- Page title: "Tổng quan các thiết bị" (Device overview).
- Body: only "Đang tải dữ liệu..." (Loading data...) spinner.
- Footer: "OGK Parental Control v0.1.0 – Đồ án Mạng máy tính".
- Implication: the page rendered (HTML + static CSS), so `/dashboard` itself works (audit #1 confirmed). The spinner text is set by JS that's waiting for an API response that never comes or that it can't process.

**Audit fixes still in working tree from seq 2:**
- 5× `TemplateResponse` call sites in `server/main.py:154,160,166,175,184` (audit #1, DONE).
- `AuditLogEntry.username` rename in `shared/schemas.py:280` (audit #7, DONE).
- `requests.html` pagination handling (audit #2a, DONE).
- `child_detail.html` pagination handling + `escapeHtml` (audit #2b + partial #17, DONE).
- 3× `.seconds` → `.total_seconds()` (audit #10, DONE).
- 7× `response: Response` for slowapi (this session, NOT in the audit, but blocking login).

**Audit fixes NOT yet applied:**
- #3 (datetime serialization), #4 (screen-time truncation), #5 (WebSocket never connects), #6 (schedule/bedtime not enforced), #8 (remote lock overwritten), #9 (lock state not restored on restart), #11 (audit log empty in tray), #12 (no app_start/web_visit/session_end events), #13 (extra-time policy — needs product decision), #14 (enroll auth), #15 (WebSocket auth), #16 (audit filter by parent), #17 (more XSS, particularly in `dashboard.html` and `policy_edit.html`), #18 (config + .env), #19 (test fix).

## Key Decisions

- **Fix all 7 `@limiter.limit` endpoints in one pass, not just login.** Login was the trigger, but any endpoint that could raise HTTPException would hit the same bug. Verified by grep: no other endpoint has the issue because no other endpoint has `@limiter.limit` (the `reports` and `events` parent endpoints don't use it).
- **Defer the dashboard spinner diagnosis to the next session.** The handoff invocation arrived with the user request. I wrote this handoff instead of debugging the dashboard, because:
  1. The handoff captures the login 500 fix and full context.
  2. The next session can pick up directly with the dashboard investigation.
  3. No need to re-read all the audit notes to know where we are.
- **Did NOT attempt to fix the dashboard from the screenshot alone.** The cause is likely #2 (PageResponse shape) or a JS error; the next session should read `server/templates/dashboard.html` and `server/static/app.js` to confirm.

## Likely Causes of the Dashboard Spinner (next session to verify)

In order of probability:

1. **`server/templates/dashboard.html` has the same PageResponse shape mismatch as `requests.html` and `child_detail.html`.** JS does `data.map(...)` on a `PageResponse` and fails silently (or `data.length === 0` is `undefined`). The audit only named two templates, but the dashboard likely has the same pattern. **Fix: read dashboard.html, change `data.map` → `data.items.map`, add `page`/`page_size` query params.**

2. **A different API call the dashboard makes returns 500.** The dashboard probably calls `/api/devices` or `/api/reports/summary` (or both). If either has a bug (e.g., another slowapi endpoint I missed, or the audit endpoint returning 500 due to issue #7 — though #7 was renamed in the schema but `AuditLogEntry.model_validate(log)` should now work). **Fix: open DevTools → Network tab, find the failing call, look at server logs for the traceback.**

3. **JWT token not being sent correctly.** The dashboard reads `localStorage.getItem("ogk_token")`. If login saves it under a different key, the Bearer header is empty and the API returns 401. **Fix: check what key login saves the token under, what key the dashboard reads.**

4. **Dashboard fetches a 401 and the JS redirects to `/login`.** Unlikely — the user is on the dashboard, so the redirect didn't happen.

**Diagnostic steps for the next session:**
```bash
# 1. Find what endpoints dashboard.html fetches
grep -nE 'fetch\(.*api' server/templates/dashboard.html
grep -nE 'Bearer' server/templates/dashboard.html

# 2. Open DevTools in the browser (F12) → Network tab → reload dashboard.
#    Look for red requests (4xx/5xx) and copy their URL + status + response body.

# 3. If a 500, check the uvicorn console for the traceback.
```

## Failed Approaches

- **Trusting the audit's template list to be complete.** The audit only flagged `requests.html:79` and `child_detail.html` for XSS and pagination. But the dashboard almost certainly has the same pattern. The audit was thorough but not exhaustive. **Lesson: when fixing pagination, grep all templates for `\.map\(` and `\.length === 0` patterns.**

## Open Questions

1. **What does the dashboard JS fetch, and which call is hanging/failing?** Need DevTools or a code read of `dashboard.html` to confirm.
2. **Audit #13 (extra-time policy) — is the grant meant to be one-time or permanent?** The previous session also flagged this. User has not answered.
3. **Is there a static `app.js` that's loaded by every page?** If so, the dashboard's fetch logic might be in there, not in the template.
4. **Should the broken user `id=2, username='a'` be deleted from the DB?** Cosmetic, not blocking.

## Where We're Going

**Next session (seq 4) — immediate focus:**

1. **Diagnose the dashboard spinner.** Read `server/templates/dashboard.html` and `server/static/app.js`. Find the failing API call. Fix it. Most likely it's a PageResponse shape mismatch (audit #2 wasn't applied to dashboard.html because the audit didn't list it).
2. **Smoke-test the rest of the flow**: `/child/{id}` and `/requests` pages. Verify they load data correctly now that pagination and XSS are fixed.
3. **Decide on audit #13** (extra-time policy semantics) by asking the user.
4. **Apply audit #19** (test fix) — small, mechanical, gets pytest from 22/24 to 24/24.
5. **Continue with audit Group B/C/D** per the plan in `PLAN_fix_audit_issues_2026-10-17.md`.

## Remaining Audit Items (prioritized)

| # | Severity | Status | Where | Notes |
|---|---|---|---|---|
| 1 | High | ✅ DONE seq 2 | `server/main.py` | 5× TemplateResponse |
| 2a | High | ✅ DONE seq 2 | `requests.html` | + 1 file? dashboard.html? |
| 2b | High | ✅ DONE seq 2 | `child_detail.html` | |
| 2c | High | ❌ TODO | `dashboard.html` | **Likely needed; audit didn't list it** |
| 2d | High | ❌ TODO | `policy_edit.html` | Same risk as 2c |
| 3 | Med | ❌ TODO | `agent/events.py:115-119` | |
| 4 | High | ❌ TODO | `agent/screentime.py:74-84` | |
| 5 | High | ❌ TODO | `agent/service.py:171`, `agent/client.py:127-131` | |
| 6 | Med | ❌ OUT OF SCOPE | `agent/service.py:258-271` | needs new module |
| 7 | High | ✅ DONE seq 2 | `shared/schemas.py:280` | actor→username |
| 8 | High | ❌ TODO | `server/routers/devices.py:202-231` | |
| 9 | Med | ❌ TODO | `agent/service.py:106-109` | |
| 10 | Med | ✅ DONE seq 2 | 3 sites | .seconds→.total_seconds() |
| 11 | Low | ❌ TODO | `agent/local_server.py:91-98` | |
| 12 | High | ❌ TODO | `agent/app_controller.py`, `agent/dns_proxy.py` | |
| 13 | Med | ❌ TODO | `server/routers/requests.py:170-175` | **needs product decision** |
| 14 | Critical | ❌ TODO | `server/routers/devices.py:123-150` | |
| 15 | Critical | ❌ TODO | `server/main.py:94-104` | |
| 16 | Critical | ❌ TODO | `server/routers/audit.py:67-93` | |
| 17 | High | ⚠️ PARTIAL | 2 of 4 templates | dashboard.html, policy_edit.html still need escapeHtml |
| 18a | Low | ❌ TODO | `server/config.py` | |
| 18b | Low | ❌ TODO | `.gitignore:33` | |
| 19 | Med | ❌ TODO | `server/tests/test_new_features.py:141,167-169` | 2 failing tests |
| 20 | N/A | ✅ DONE this seq | 7 router files | `response: Response` for slowapi (not in audit, but was blocking) |

## Critical files referenced

```
e:\Tin\Mạng máy tính\Đồ án cuối kì\PLAN_fix_audit_issues_2026-10-17.md
e:\Tin\Mạng máy tính\Đồ án cuối kì\error-report-2026-10-17\project-audit.md
e:\Tin\Mạng máy tính\Đồ án cuối kì\error-report-2026-10-17\errors.md
e:\Tin\Mạng máy tính\Đồ án cuối kì\project-folder\CS10008-Parental_Control_Software\
    server/main.py                                  (DONE: #1)
    server/templates/dashboard.html                 (NEXT: read, likely fix #2c)
    server/templates/policy_edit.html               (NEXT: read, likely fix #2d)
    server/templates/requests.html                  (DONE: #2a, partial #17)
    server/templates/child_detail.html              (DONE: #2b, partial #17)
    server/static/app.js                            (NEXT: read, check fetch pattern)
    server/routers/auth.py                          (DONE this seq: response param)
    server/routers/devices.py                       (DONE this seq: response param, plus #10)
    server/routers/events.py                        (DONE this seq: response param)
    server/routers/policies.py                      (DONE this seq: response param)
    server/routers/requests.py                      (DONE this seq: response param, needs #13)
    server/routers/audit.py                         (TODO: #16)
    server/routers/reports.py                       (NEXT: check, no @limiter but verify)
    server/services/audit_service.py                (DONE parent session; may need update for #16)
    server/services/event_service.py                (TODO: #12 session_end)
    server/services/report_service.py               (DONE: #10)
    server/config.py                                (TODO: #18a)
    server/db/init_db.py                            (TODO: #14 seed)
    server/tests/test_new_features.py               (TODO: #19)
    server/tests/test_devices.py                    (TODO: #14)
    shared/schemas.py                               (DONE: #7)
    environment.yml                                 (TODO: #18a)
    .gitignore                                      (TODO: #18b)
    agent/events.py                                 (TODO: #3)
    agent/client.py                                 (TODO: #5)
    agent/service.py                                (TODO: #5, #9)
    agent/screentime.py                             (TODO: #4, #12)
    agent/app_controller.py                         (TODO: #12)
    agent/dns_proxy.py                              (TODO: #12)
    agent/local_server.py                           (TODO: #11)
    agent/tray_ui.py                                (TODO: #19)
    agent/ws_client.py                              (TODO: #15)
    docs/installation.md                            (TODO: #18)
```

## Next Action (immediate, for the next session)

The user reported the dashboard spinner bug with a screenshot. Investigate in this order:

1. **Read `server/templates/dashboard.html` in full.** Find every `fetch(...)` and check whether the JS treats the response as an array or a `PageResponse`. If the latter, apply the same fix as seq 2's `requests.html` work.
2. **Read `server/static/app.js`** if it exists. The dashboard may share JS with other pages; the bug may be in shared code.
3. **If still unclear, ask the user to open DevTools** (F12) → Network tab → reload `/dashboard` → share the failing request(s).
4. Once the dashboard loads, **smoke-test `/child/{id}` and `/requests` pages** the same way. These have the same fix already applied but the user hasn't verified.

## Paste prompt for the next session

> Read plans/handoffs/HANDOFF_cs10008_parental-features-v2_login-500-dashboard-bug_2026-10-18.md (seq 3) and continue. The login HTTP 500 is fixed (added `response: Response` to 7 slowapi endpoints). User successfully logs in now. New bug: dashboard shows only the page title and a "Đang tải dữ liệu..." spinner that never resolves. Most likely cause: `server/templates/dashboard.html` has the same PageResponse shape mismatch as `requests.html` and `child_detail.html` had in seq 2 — the audit didn't list it but it's probably there. Read `dashboard.html` and `server/static/app.js` first, then `policy_edit.html`. Then continue with audit items from PLAN_fix_audit_issues_2026-10-17.md — #19 next, then #14/#15/#16.
