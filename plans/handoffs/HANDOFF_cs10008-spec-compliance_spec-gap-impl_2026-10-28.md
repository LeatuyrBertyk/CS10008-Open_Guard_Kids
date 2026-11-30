# Handoff seq 3 — Spec-gap implementation: #14 closed+committed, both product decisions made & implemented, #15/#16 closed, F1/F2/F4 done, F3 in progress

**Date:** 2026-10-28
**Status:** IN PROGRESS (F3 retention: constants + service written, endpoints not yet added; PRIVACY.md not started)
**Bead(s):** none (beads/bd not installed on this machine — do not plan around it)
**Epic:** none
**Chain:** `cs10008-spec-compliance` seq `3`
**Parent:** `HANDOFF_cs10008-spec-compliance_spec-gap-impl_2026-10-27.md` (seq 2)
**Prior chain:** `HANDOFF_spec-compliance-audit_2026-10-27.md` (seq 1) > `HANDOFF_cs10008-spec-compliance_spec-gap-impl_2026-10-27.md` (seq 2) > this

---

## Stale References

- Seq-1's gap matrix row "§2.3 enrollment ❌ hardcode `DEMO2024` at `server/routers/devices.py:145`" — **DEMO2024 is gone** from all code/docs; enroll now validates `EnrollCode` rows. Do not grep for it.
- Seq-1/seq-2's "`LocalCache(cache_dir=…)` was the test bug" — old; the kwarg is `db_path` and the test is fixed (committed `8d11ba0`).
- Parent seq-2's "4 failing tests" — **gone**; suite green at 98/0. Only the 3 uncommitted F3 files explain current `git status`.
- `policy_to_dict(policy)` single-arg call sites — now `policy_to_dict(policy, extra_minutes)`; heartbeat/devices already pass granted minutes. `report_service.py:57` still calls `policy_to_dict(device.policy)` with NO grants — cosmetically fine but under-reports the effective limit in reports; note it if touching F3.
- `agent/service.py _apply_policy` — now rejects UNSIGNED policies too (F4): any code path or test that feeds a hand-built policy dict to the agent must `sign_policy()` it first or it will be logged as `policy_tampered`.
- `AppController.update_policy(blocked_apps)` single-arg is still supported (hashes default None) but new callers should pass `blocked_app_hashes`.
- Seq-1 "baseline 58/60" — historical only; every number in this file is post-`22665fc`.

## Related Handoffs

- `HANDOFF_cs10008_parental-features-v2_*.md` (3 files) — separate work stream; its audit #13/#14/#15/#16/#19 are the ones closed/implemented in this chain.
- `PLAN_fix_audit_issues_2026-10-17.md` (parent folder) — the 19-item fix plan; Groups A/B/D done, #13 done via read-time semantics (plan suggested `Request.granted_minutes` + day-boundary apply — implemented as `today_granted_minutes()` instead), #6 (schedule) intentionally deferred (it's the F1 7×48 item, Where-We're-Going #2).

## Reference Documents

- `E:\Tin\Mạng máy tính\Đồ án cuối kì\MoTa_Doan_QLyViecSuDungPCCuaTre.md` — **spec of record** (153 lines; §1 NT1–NT6 + danh mục cấm, §2.3 protocol, §3 F1–F5 + appendix test dataset). Read first.
- `E:\Tin\Mạng máy tính\Đồ án cuối kì\PLAN_fix_audit_issues_2026-10-17.md` — 19-item audit fix plan (Groups A–D; per-item file:line + fix recipe + verification order). #13/#14/#15/#16/#19 done; #6 deferred (now F1-7×48, item 2 in Where-We're-Going).
- `plans/handoffs/HANDOFF_spec-compliance-audit_2026-10-27.md` (seq 1) — full gap matrix + docx↔md normalization method + git-state detail.
- `plans/handoffs/HANDOFF_cs10008-spec-compliance_spec-gap-impl_2026-10-27.md` (seq 2, parent) — where this session started.
- Repo `docs/` — api.md, architecture.md, installation.md, security.md, usage.md (PRIVACY.md is the missing one, F3).
- No CLAUDE.md / project bible exists for this repo.

## Since Last Handoff

- Parent's step 1 (rate-limiter reset verification) **done and the real root cause found**: the old `limiter._storage = MemoryStorage()` reassign ORPHANS the storage — slowapi's `FixedWindowRateLimiter` captured the original storage object at construction (`self._limiter = STRATEGIES[strategy](self._storage)`, slowapi Limiter `__init__` ~line 160). Fix: in-place `limiter.reset()` (calls `self._storage.reset()` on the live object).
- Parent's step 2 (commit #14) **done** (`22665fc`), with one extra test-side bug fixed en route: `test_create_enroll_code_forbidden_for_other_parent` had a `NameError: Session` (missing `Session = sessionmaker(bind=temp_db[1])` line) — a bug seq-2 left untested.
- Both spec-mandated product decisions **answered by the user and IMPLEMENTED** (seq-2 item 3): **fail-closed** after `OFFLINE_FAIL_CLOSED_DAYS=7` days offline; **one-time** extra-time grant (expires at UTC day boundary). Both are now coded + tested + committed (`d3f1856`) — they no longer block §2.3 expiry work.
- Parent's step 4 (#15 WS auth, #16 audit isolation) **done** (`32e0af0`).
- Spec BẮT BUỘC risk list (seq-1) partially done: **F1 clock-tamper + 10/5/1 warnings + grace** (`b871302`), **F2 SHA-256 app verify** (`42931ed`), **F4 HMAC policy signing + versioning** (`b603aac`).
- Trajectory: on the parent's path, ahead of schedule. F3 (retention 90d + purge + "delete all data" + PRIVACY.md) is the current in-progress item; remaining BẮT BUỘC after F3: 7×48 schedule enforcement (audit #6), SafeSearch, 6-group ≥200 table, F5 gaps (Argon2id, refresh token, AES-GCM, `child-view` role, cert pinning, lockout specifics), §2.3 idempotency key, child-facing UI (F3 screen + NT5 rendering).

## The Goal

A 3-person, 7-week coursework deliverable (Windows agent + FastAPI server + parent dashboard) satisfying every **BẮT BUỘC** requirement in the spec (`E:\Tin\Mạng máy tính\Đồ án cuối kì\MoTa_Doan_QLyViecSuDungPCCuaTre.md`, 153 lines). Grading = "sản phẩm + báo cáo + vấn đáp cá nhân"; BẮT BUỘC items are grading preconditions ("điều kiện cần để được chấm"). This session: close the cheap carry-over audit items, land the two user product decisions, then work the spec BẮT BUỘC list in risk order. End state: all ~15 open BẮT BUỘC items closed with tests, or explicitly deferred to NÊN CÓ.

## Where We Are

**Git:** branch `vibe-coding-branch`, 5 commits this session on top of `8d11ba0`:

| Hash | Content |
|---|---|
| `22665fc` | #14 EnrollCode + /enroll-codes endpoints + tests + conftest reset fix + `test_grant_one_time.py` helper fix (NameError) |
| `d3f1856` | fail-closed (§2.3) + one-time grant (#13) — agent `heartbeat.py`/`service.py`, server `policy_service`/`requests.py`/`devices.py` |
| `32e0af0` | #15 WS `?token=` auth (close 1008) + #16 `/api/audit` per-parent isolation |
| `b871302` | F1: 10/5/1 warnings + 60s grace + clock-rollback watermark (cache layer) |
| `42931ed` | F2: SHA-256 executable blocking (model/schema/agent/UI/migration) |
| `b603aac` | F4: HMAC-SHA256 policy signing + `policy.version` bump + agent reject-on-tamper |

**Uncommitted (F3 WIP, 3 files):**
- `shared/constants.py` — `DATA_RETENTION_DAYS = 90`, `RETENTION_PURGE_INTERVAL_SECONDS = 86400`
- `server/services/retention_service.py` (NEW) — `purge_expired_data(db)` + `delete_child_data(db, child)` (verified logic: policy ids captured BEFORE policy delete)
- `server/routers/events.py` — imports added (`retention_service`, `ws_manager`, `DATA_RETENTION_DAYS`); **endpoints NOT yet written** (was interrupted here)

**Test status:** `pytest -q server/tests agent/tests` → **98 passed, 0 failed** (baseline at session start was 4 failed/60 passed; pre-session committed baseline 60/60; +9 F1, +8 F2, +5 F4, +5 ws/audit tests).

**Exact F3 state at handoff (the 3 uncommitted files):**
- `shared/constants.py` — `DATA_RETENTION_DAYS = 90`, `RETENTION_PURGE_INTERVAL_SECONDS = 86400` (both added; compiles).
- `server/services/retention_service.py` — NEW. `purge_expired_data(db, retention_days=DATA_RETENTION_DAYS)` and `delete_child_data(db, child)` both written + logic-reviewed (policy ids captured BEFORE delete). **Not imported anywhere yet.**
- `server/routers/events.py` — import lines added (`retention_service`, `ws_manager`, `DATA_RETENTION_DAYS`); **zero new routes.** These imports are currently unused → will trip a linter/`F401` if you run one, but `py_compile` + pytest pass because nothing references them yet.

**Hard rule for the next session:** do NOT start any new feature (schedule/SafeSearch/F5) until F3 is committed green. The 3 WIP files are already a coherent unit; piling more on them makes the diff un-reviewable and the F3 commit ambiguous.

**What's NOT done yet (F3):** parent endpoints in `events.py` (`POST /api/events/purge` admin-or-scheduled, `POST /api/children/{child_id}/delete-data` with ownership check + WS `delete_local_data` push to agent), agent handler for that WS command, scheduled purge task on server startup, `PRIVACY.md` (spec F3: field↔purpose↔retention↔who table, lives where? seq-1 said docs/ has api/architecture/installation/security/usage only — PRIVACY.md is the one missing table-format doc), "Xóa toàn bộ dữ liệu của con tôi" button in `child_detail.html`.

## What We Tried (Chronological)

1. **Onboard from seq-1/seq-2 handoffs; verify state.** `git status` matched seq-2 (13 dirty files + seq-2 handoff untracked), `git log` matched (`8d11ba0` head). Ran suite → **4 failed / 60 passed**, all 4 in `test_devices.py` enroll tests with 429 (seq-2's exact prediction).
2. **Diagnosed the 429 root cause (20+ lines of probing).** Both import paths resolve (`from limits.storage import MemoryStorage` AND `from limits.storage.memory import MemoryStorage` are valid in limits 5.8.0) — so the import was a red herring. Inspected slowapi: `Limiter.__init__` line ~160 `self._limiter = STRATEGIES[strategy](self._storage)` — the strategy (`FixedWindowRateLimiter`) holds the storage INSTANCE. `limiter._storage = MemoryStorage()` (seq-2's fixture) reassigns the outer attribute; the strategy keeps the old instance → counter never cleared. Confirmed `limiter._limiter._storage is limiter._storage` (before the buggy fixture ran) and that `limiter.reset()` (`self._storage.reset()`) works in place. **Fix:** conftest fixture now calls `limiter.reset()`. 429s gone.
3. **Fixed a second, pre-existing test bug:** `test_create_enroll_code_forbidden_for_other_parent` referenced `Session` without constructing it (`db = Session()` → `NameError`). Sibling tests in the same file all do `Session = sessionmaker(bind=temp_db[1])` first. One-line fix. Suite → **64/0**, committed #14.
4. **Asked the user the two blocking product decisions** (seq-2 item 3) via structured question. User chose: **fail-closed** (with 7-day threshold as my suggested N) and **one-time grant, revert at day boundary**.
5. **Implemented fail-closed (§2.3 + N-day).** Agent: `heartbeat.py` tracks `last_heartbeat_success_at` in cache; on network error runs `_check_offline_fail_closed()` → fires `on_offline_fail_closed` when offline ≥ 7 days OR never-contacted (safe default). `service.py` `_on_offline_fail_closed()`: re-applies cached policy + locks machine + records `offline_fail_closed` event. Rationale recorded for Q&A defense: fail-open would let a child defeat all controls by unplugging for N days — violates NT6 "an toàn có ưu tiên tuyệt đối".
6. **Implemented one-time grant (#13).** `policy_service.today_granted_minutes()` sums `Request.grant_minutes` of APPROVED `extra_time` requests with `responded_at` in today's UTC day. `policy_to_dict(policy, extra_minutes)` reports effective limit + `granted_minutes_today` without mutating `max_minutes_per_day` (old code did `policy.max_minutes_per_day += grant` — permanent, the exact bug #13 described). `requests.py` respond endpoint now pushes recomputed policy via WS. Heartbeat + `/api/devices/{id}/policy` both return the effective limit.
7. **Implemented #15 (WS auth).** `main.py` WS endpoint: read `?token=`, `get_device_by_token` (bcrypt compare), require `device.id == device_id` in path else `close(code=1008)`. Used `db = next(get_db()); try/finally: db.close()` (get_db is a generator with its own cleanup). Agent `ws_client.py` appends `?token=<device_token>` from config. Tests assert exact close code 1008 (tightened from "any exception").
8. **Implemented #16 (audit isolation).** New `get_logs_for_parent(db, parent, page, page_size)` in `audit_service.py`: admin bypass → all rows; parent → target filters `device:{id}`/`policy:{id}` derived from that parent's children's devices (mirrors `get_logs_for_child`). `/api/audit` now uses it. IDOR test: parent A never sees parent B's rows.
9. **F1 (screen time).** Rewrote `screentime.py`: pure testable `check_quota(used, now_dt)`; warnings fire at 10/5/1 remaining (once/day each, state in cache `quota_warn_state`); 60s grace (cache `grace_started_at`) before lock; clock-tamper via wall-vs-monotonic deltas (`_check_clock_tamper`, 30s NTP tolerance, 5min cooldown, records `clock_tamper` event). Also fixed **audit #4**: sub-minute accumulation (`_active_seconds` leftover; `int(elapsed//60)` was always 0 at 30s ticks). Cache-layer defense in `local_cache.py`: `usage_today` date watermark is **monotonic** — rolling the wall clock BACK to an earlier day keeps the counter (verified: rollback 01-05 after 01-06 keeps 40 min; forward to 01-07 resets to 0).
10. **F2 (SHA-256 app block).** New `agent/app_hashes.py` (chunked SHA-256 + `ExecutableHashCache` keyed (mtime,size)). `AppController._should_block(name, pid, exe)` now matches name OR exe hash. New `Policy.blocked_app_hashes` JSON column + light `ALTER TABLE` migration in `init_db.py` (existing DBs lack it; `create_all` doesn't add columns) + `policy_edit.html` UI (`app:64hex` lines, regex-validated). Tests include the spec's exact criterion: renamed binary (same hash) still blocked; different binary not blocked.
11. **F4 (policy integrity).** New `shared/policy_integrity.py`: `sign_policy`/`verify_policy` (HMAC-SHA256 over canonical JSON; key from `OGK_POLICY_SIGNING_KEY` env, dev default for lab — spec F5 "khóa từ env, không hardcode"). `Policy.version` column + bump-on-content-change (fingerprint compare) + migration; `policy_to_dict` signs + stamps `policy_version`. Agent `_apply_policy` verifies FIRST; tampered → reject, keep old, record `policy_tampered`, set `policy_rejected` state.
12. **F3 (in progress).** Constants + `retention_service.py` written (purge by `timestamp < now-90d` on Event/AuditLog/Request; `delete_child_data` cascades child→devices→policy→events/requests/audit-targets). One bug caught by review: policy-id query originally ran AFTER policy delete → reordered. Endpoints + agent side + PRIVACY.md + UI button not yet written.

## Key Decisions

- **In-place `limiter.reset()` over reassigning `_storage`.** Root-cause-level fix, keeps production rate limiting intact, local to test harness. Rejected: `limiter._enabled=False` (kills rate limiting in tests, hides real 429 bugs) and per-test monkeypatch of constants (leaky).
- **fail-closed at N=7 days, never-contacted → locked.** Rejected fail-open: a child (or anyone with LAN access) could bypass all controls by cutting the cable. Chosen defense for Q&A: NT6 priority-of-safety; agent still applies cached policy while offline (counting, blocking, queueing events). The 7-day threshold is the one knob; constant `OFFLINE_FAIL_CLOSED_DAYS` in `shared/constants.py`.
- **One-time grant reverts at UTC midnight via READ-TIME computation** (`today_granted_minutes()`), not a scheduled job. Rejected: permanent bump (old behavior — what #13 says is wrong) and a midnight scheduler (cron on server is a moving part; day-boundary read is stateless and testable). Note: `LocalCache` "today" is wall-clock UTC-naive day on the AGENT; server grant window is UTC day — document this asymmetry in the report if asked.
- **Audit isolation by target strings, not FK.** `AuditLog` has `user_id` (the actor), not the child — so parent-scoped logs are derived from `target='device:N'/'policy:N'` of that parent's devices. Same pattern as existing `get_logs_for_child`; no schema change.
- **HMAC key via env with dev default** (spec explicitly allows self-signed CA in lab; F5 demands non-hardcoded key in production). Dev default is named `ogk-dev-policy-signing-key` so reports can flag it.
- **ALTER TABLE migrations inline in `init_db.py`**, not Alembic (not in project). Two columns added so far: `policies.blocked_app_hashes`, `policies.version`. Guarded by `PRAGMA table_info` checks.
- **Spec §1 "DANH MỤC CẤM" respected throughout**: no keylogging, no third-party upload, no URL capture — all new events are metadata-only (`clock_tamper`, `policy_tampered`, `offline_fail_closed` carry no content fields).
- **Tests: tightened WS rejection from "any exception" to exact `WebSocketDisconnect.code == 1008`.**

## Evidence & Data

**Per-commit diff stats (from `git show --stat`, this session):**

| Commit | Files | +/- | Test delta |
|---|---|---|---|
| `22665fc` | 14 | +796/−41 | 60→64 |
| `d3f1856` | 8 | +468/−18 | 64→73 |
| `32e0af0` | 5 | +305/−14 | 73→78 |
| `b871302` | 5 | +413/−33 | 78→85 |
| `42931ed` | 11 | +406/−13 | 85→93 |
| `b603aac` | 7 | +297/−5 | 93→98 |
| **F3 WIP** | 3 | +~90 (uncommitted) | 98 → (expect ~106 after F3 tests) |

**Existing test coverage map (current, 98 tests):**

| Suite | Scope | Notes |
|---|---|---|
| `server/tests/test_new_features.py` (24) | NT5 endpoints, local server, TLS config | all green since `8d11ba0` |
| `server/tests/test_devices.py` (~14) | enroll (EnrollCode), heartbeat, lock/unlock | 5 enroll-code tests incl. IDOR 403 |
| `server/tests/test_grant_one_time.py` (5) | #13 read-time grant: base never mutated, today sum, day-boundary revert, rejected=0 | `temp_db` engine seams |
| `server/tests/test_ws_audit_security.py` (5) | #15 WS 1008 (missing/mismatched token), valid-token hello, #16 parent isolation + admin bypass | |
| `server/tests/test_f2_app_hashes.py` (2) | round-trip hash via PUT/GET + heartbeat delivery | |
| `server/tests/test_f4_policy_integrity.py` (5) | signed+versioned dict, version bump on change, tamper reject, missing-sig reject, env key A/B | |
| `agent/tests/test_screentime_f1.py` (7) | warnings once/day, grace 30s/90s, grace reset, rollback watermark, forward-day reset, sub-minute accumulation | monkeypatches `LocalCache._today_str` |
| `agent/tests/test_offline_fail_closed.py` (4) | ≥7d fire, within-threshold no-fire, never-contacted fire, success resets counter | stub offline/online clients |
| `agent/tests/test_app_hashes.py` (6) | sha256 correctness, cache reuse/recompute, renamed-binary blocked, different-binary not, lock override | |
| `agent/tests/test_local_cache.py`, `test_allowlist.py`, `test_dns_proxy.py` | pre-existing | green |

**No test yet exists for:** retention/purge, 7×48 schedule enforcement, SafeSearch, DoH detection, refresh tokens, AES-GCM, `child-view` role, cert pinning, agent-side `delete_local_data`, PRIVACY.md conformance.

**Commit + test trajectory:**

| Point | Command | Result |
|---|---|---|
| Session start (committed `8d11ba0` + dirty tree) | `pytest -q server/tests agent/tests` | 4 failed, 60 passed |
| After conftest reset + NameError fix (`22665fc`) | same | **64 passed** |
| After F1 + decisions (`b871302`, `d3f1856`) | same | **73 passed** |
| After #15/#16 (`32e0af0`) | same | **78 passed** |
| After F1 (`b871302`) | same | 85 passed |
| After F2 (`42931ed`) | same | 93 passed |
| After F4 (`b603aac`) | same | **98 passed, 0 failed** |

**The 4 failing tests at session start** (all `server/tests/test_devices.py`, all 429): `test_enroll_code_expired`, `test_enroll_invalid_code`, `test_create_enroll_code_endpoint`, `test_create_enroll_code_forbidden_for_other_parent`. Two distinct causes: rate-limiter accumulation (3 of them) + `NameError: Session` (the 4th, revealed after limiter fix).

**Raw: test seams used in this session (re-derive is expensive):**
- Agent-side F1: monkeypatch `LocalCache._today_str` (staticmethod on the class) to fake wall-clock days; `ScreenTimeCounter.check_quota(used, now_dt)` is pure — no threads, no real time.
- Agent-side offline: `_mk_thread` in `test_offline_fail_closed.py` builds a real `LocalCache(tmp_path)` + stub `_OfflineClient`/`_OnlineClient`; call `hb._send_once()` directly (synchronous path, no thread start).
- WS auth tests: `TestClient(app).websocket_connect(url)` + `from starlette.websockets import WebSocketDisconnect`; assert `e.code == 1008` on rejection, `receive_json()["type"] == "hello"` on acceptance. Create parent+device per test via `_mk_parent_and_device(engine, ...)`.
- Grant tests: `_approve_extra_time(engine, info, grant_minutes, days_ago)` seeds `RequestModel(status='approved', responded_at=now-days_ago, grant_minutes=...)` directly — bypassing the HTTP respond endpoint (which also works but needs JWT).
- F4 key rotation: `sign_policy(policy, key="key-A")` + `verify_policy(signed, key="key-B")` → `(False, "chữ ký không khớp…")`.
- Enroll tests: `_create_full_setup` seeds `EnrollCode(code="TESTCODE", expires_at=+10min)` and returns `info["enroll_code"]`.

**Session timeline (2026-10-28):** onboard from seq-2 → fix rate-limiter + NameError → commit #14 (`22665fc`) → user decisions (fail-closed / one-time grant) → commit decisions (`d3f1856`) → #15/#16 (`32e0af0`) → F1 (`b871302`) → F2 (`42931ed`) → F4 (`b603aac`) → F3 start (uncommitted WIP at handoff). Each feature was committed only after its tests were green; no commit ever contained a red suite.

**Raw: spec acceptance criterion → implementation mapping (defend these in Q&A):**
- F1 "Đặt quota 3 phút, hệ thống khóa đúng hạn" → `check_quota` + 60s grace → `is_locked=True` → `AppController.set_locked(True)` blocks non-allowlist processes.
- F1 "Cảnh báo 10/5/1 + ân hạn 60s — quan sát được trong demo D1" → Tray reads cache key `quota_warning` (message pre-filled in Vietnamese) and `is_locked`.
- F1 "Lùi đồng hồ 3 giờ: quota không tăng, sự kiện bị ghi nhận" → two independent layers: (a) `_check_clock_tamper` wall-vs-monotonic → `clock_tamper` event + `on_clock_tamper` callback; (b) `LocalCache` monotonic day watermark → counter provably not reset. Rollback 3h crosses no midnight, so both layers independently hold.
- F2 "Đổi tên notepad.exe thành game.exe vẫn nhận diện" → `ExecutableHashCache` + `blocked_app_hashes` values match. Demo: add `steam:<sha256 of steam.exe>` on dashboard, copy steam.exe to another name, start it → blocked + `app_blocked` event.
- F4 "Chính sách có đánh số phiên bản và ký hiệu toàn vẹn; agent từ chối" → `policy.version` + `policy_signature`; agent `_apply_policy` verifies, tamper → reject + `policy_tampered` event + `policy_rejected` state (child-visible via NT4).
- §2.3 "8 ký tự, 10 phút, do phụ huynh tạo" → `ENROLL_CODE_LENGTH=8`, `ENROLL_CODE_TTL_MINUTES=10`, alphabet excludes I/L/O/0/1 (24 chars, `secrets.choice`).

**F3 completion checklist (what remains, exact work items):**
1. `server/routers/events.py`: `POST /api/events/purge` (admin-only; calls `retention_service.purge_expired_data`; optional `?dry_run=` later) + `POST /api/children/{child_id}/delete-data` (parent-owner-or-admin, mirror `_check_permission` pattern from `server/routers/policies.py:23-31`; calls `delete_child_data` + pushes `delete_local_data` to that child's devices via `ws_manager`).
2. `server/services/ws_manager.py`: `send_delete_local_data(device_id)` (pattern: `send_policy_update`, line ~117).
3. `agent/ws_client.py` `_handle_message`: `elif action == "delete_local_data":` → new `LocalCache.purge_all()` (drop pending_events + app_state except `device_id`/`device_token`-essential keys — decide: wiping `current_policy` is CORRECT per spec "xóa đồng thời trong bộ đệm"; wiping enroll identity is NOT).
4. `server/main.py` startup: `@app.on_event("startup")` (or lifespan) → run `purge_expired_data` once immediately + background thread every `RETENTION_PURGE_INTERVAL_SECONDS` (single worker, fresh session per run, catch+log).
5. `server/templates/child_detail.html`: "Xóa toàn bộ dữ liệu của con tôi" button (confirm dialog) → POST delete-data → show `events_deleted` counts in response.
6. `docs/PRIVACY.md` (repo) — the 4-column field table (spec F3). Draft rows from models: users (username/password_hash/full_name/role: auth+authorization, indefinite, admin), children (name/birth_year: quota+filtering, 90d, parent+child-view), devices (hostname/mac/token_hash: identity, 90d+live-token, parent), policies (all fields: control rules, 90d, parent+child), events (type/subject/duration: usage report, 90d auto-purge, parent+child per NT5), requests (NT3 flow, 90d, parent), audit_log (NT5 "ai đổi luật khi nào", 90d, parent+child). Drop/unjustifiable fields: check `Event` — no URL field (NT2 compliant, keep).
7. Tests: purge boundary (event at cutoff−1h kept, cutoff−1d purged; AuditLog+Request same), `delete_child_data` empties rows for that child only (sibling child's rows survive), endpoint 403 for non-owner parent, agent `purge_all` keeps identity keys, startup task runs without crashing the app import.

**Gap-matrix deltas vs seq-1 (BẮT BUỘC only):**

| Spec ref | Was (seq 1) | Now |
|---|---|---|
| §2.3 enrollment | ❌ | ✅ committed `22665fc` |
| §2.3 offline fail-open/closed decision | ❌ (open question) | ✅ fail-closed, 7d, coded+tested |
| §2.3 idempotency key | ❌ | ❌ not started |
| F1 warnings 10/5/1 + grace 60s | ❌ | ✅ committed |
| F1 clock-tamper | ❌ | ✅ committed (watermark + event) |
| F2 SHA-256 app verify | ❌ | ✅ committed |
| F2 6-group ≥200 table | ❌ | ❌ not started |
| F2 SafeSearch | ❌ | ❌ not started |
| F3 retention 90d + purge | ❌ | ⚠️ service written, endpoints/purge-scheduler/PRIVACY.md/button pending |
| F4 policy HMAC + versioning | ❌ | ✅ committed |
| F5 WS unauth (#15) | ❌ | ✅ committed |
| F5 audit leak (#16) | ❌ | ✅ committed |
| Audit #13 grant semantics | open | ✅ one-time, coded |
| F1 schedule 7×48 enforce | ⚠️ schema-only | ⚠️ still schema-only (audit #6) |
| F3 child screen / F5 rest (Argon2id, refresh token, AES-GCM, child-view, cert pinning, lockout) | ❌ | ❌ not started |

**Raw: slowapi/limits internals (confirmed in conda env `computer_network`, limits 5.8.0, slowapi current):**
- `from slowapi import Limiter`; `Limiter.__init__` sets `self._storage = storage_from_string(uri)` (~line 153) then `self._limiter = STRATEGIES[strategy](self._storage)` (~line 160).
- `Limiter.reset()` → `self._storage.reset()` (catches `NotImplementedError`).
- `MemoryStorage.reset()` = `clear()`-family; in place; keeps object identity (`id` unchanged) — verified by test poking `limiter._storage` hit counts.
- `limits.storage` package re-exports `MemoryStorage` from `limits.storage.memory` — both import forms valid.
- Enroll limit `RATE_LIMIT_ENROLL = "3/hour"`, keyed by client IP → `"testclient"` under FastAPI `TestClient`.

**Raw: F1 constants (new, `shared/constants.py`):** `QUOTA_WARNING_THRESHOLDS = [10, 5, 1]`, `QUOTA_GRACE_SECONDS = 60`, `CLOCK_BACKWARD_TOLERANCE_SECONDS = 30`, `CLOCK_TAMPER_COOLDOWN_SECONDS = 300`, `OFFLINE_FAIL_CLOSED_DAYS = 7`, `DATA_RETENTION_DAYS = 90`.

**Raw: retention service contract:** `purge_expired_data(db, retention_days=90) -> {"cutoff", "events_deleted", "audit_logs_deleted", "requests_deleted", ...}`; `delete_child_data(db, child) -> {"child_id", "child_name", "events_deleted", "requests_deleted", "audit_logs_deleted", "devices_deleted"}`. Both need a session with commit (they call `db.commit()`); `delete_child_data` also deletes the Child row.

**Known pre-existing cosmetic issue (do not fix in this chain unless asked):** `shared/schemas.py:223` Pydantic v2 deprecation (`help=` on `Field`) — shows up in every test run's warnings (now 203).

## Code Analysis

- `server/services/policy_service.py` — `today_granted_minutes(db, device_id, now=None)` (SUM of approved extra_time `grant_minutes` where `responded_at` in UTC day); `effective_max_minutes_per_day(...)`; `policy_to_dict(policy, extra_minutes=0)` now returns `max_minutes_per_day + extra_minutes` + `granted_minutes_today` + `policy_version` + `policy_signature` (via `sign_policy`); `update_policy` bumps `version` when content fingerprint changes.
- `agent/local_cache.py` — `get_usage_today()` / `add_usage_minutes()` use monotonic-day watermark: date stored >= today string keeps minutes; today > stored resets. `_today_str()` patched in tests via `monkeypatch.setattr(LC, "_today_str", ...)` — that's the test seam.
- `agent/heartbeat.py` — `HeartbeatThread(client, cache, on_policy_update, on_force_lock, on_offline_fail_closed)`; success path stamps `last_heartbeat_success_at`; failure path calls `_check_offline_fail_closed()` (fires if never-contacted OR ≥7d).
- `agent/service.py` — `AgentCore._apply_policy` verifies signature first (reject → `policy_rejected` state + `policy_tampered` event, no module updates); `_on_offline_fail_closed` re-applies cached policy + locks; `_on_quota_warning` writes `quota_warning` state for Tray; new F1 callbacks wired into `ScreenTimeCounter(...)` ctor.
- `agent/app_controller.py` — `_should_block(name, pid=None, exe=None)`: allowlist first; locked → block all non-allowlist; else name-in-list OR `ExecutableHashCache.get_or_compute(exe)` in `blocked_app_hashes.values()`.
- `server/main.py` WS — `token = websocket.query_params.get("token")`; `db = next(get_db())` + try/finally close; `get_device_by_token(db, token)`; reject if `device is None or device.id != device_id` (close 1008, reason "Unauthorized device token").
- `server/routers/events.py` — **WIP**: imports `retention_service`, `ws_manager`, `DATA_RETENTION_DAYS`; no new routes yet. Plan: `POST /api/events/purge` (admin; dry-run flag optional), `POST /api/children/{child_id}/delete-data` (parent-owner or admin; calls `retention_service.delete_child_data` + `ws_manager` push `{"action":"delete_local_data"}` so agent purges its SQLite; log via `log_action`), plus a startup periodic task calling `purge_expired_data` every `RETENTION_PURGE_INTERVAL_SECONDS`.
- `server/services/ws_manager.py` — add `send_delete_local_data(device_id)` helper mirroring `send_policy_update` (line ~117 pattern). Agent `ws_client._handle_message` needs an `elif action == "delete_local_data":` branch calling `cache` purge (`LocalCache.delete_sent_events` + new `purge_all()` for the "xóa đồng thời trong bộ đệm agent" spec line).
- `PRIVACY.md` target content (spec F3): one table row per stored field (users, children, devices, policies, events, requests, audit_log) with 4 columns: field ↔ purpose ↔ retention (90d / indefinite per spec intent) ↔ who-can-view (parent / child-view / admin / system). Fields that can't be justified must be dropped from schemas (spec: "Trường nào không giải thích được mục đích thì phải loại khỏi lược đồ").

- `server/config.py` — `JWT_EXPIRES_HOURS = 24` (spec F5 wants 12h session + refresh token; the F5 session row is unaddressed). `BCRYPT_ROUNDS = 12` (spec F5 wants Argon2id or scrypt — `auth.py` + every `hash_password`/`verify_password` call site would change; the enroll tests hardcode `BCRYPT_ROUNDS` imports, so a passlib swap touches `test_devices.py` + `test_grant_one_time.py` + `test_ws_audit_security.py` setup helpers — budget for it).
- `server/routers/devices.py:46-57` — `get_device_by_token` does a FULL TABLE bcrypt scan on every heartbeat and WS connect. With the refresh-token work (F5), plan to store a token prefix column for O(1) lookup; do it in the same commit as refresh tokens to avoid two migrations.
- `agent/local_server.py` — `LocalStateProvider` serves the child-facing "Hôm nay em đã dùng gì" data (`get_usage_stats` pattern, cached `usage_stats_7d`); the F3 "child screen" BẮT BUỘC item is a UI rendering of this + `audit_log_cache` (NT5). The data path exists; only the view is missing.
- `shared/constants.py` now carries: `EVENT_POLICY_TAMPERED`, `EVENT_OFFLINE_FAIL_CLOSED`, `DATA_RETENTION_DAYS=90`, `RETENTION_PURGE_INTERVAL_SECONDS=86400`, `OFFLINE_FAIL_CLOSED_DAYS=7`, the F1 warning/grace/tamper constants. One place to read all new magic numbers.
- `init_db.py` `create_all_tables()` — migration block uses `sqlite3.connect(str(DB_PATH))` + `PRAGMA table_info(policies)`; idempotent (guarded by column existence). The two `ALTER TABLE` adds so far: `blocked_app_hashes JSON`, `version INTEGER NOT NULL DEFAULT 1`.
- `shared/schemas.py:223` — pre-existing Pydantic v2 `Field(help=…)` deprecation, surfaces as 203 warnings in every run; leave it (see Risks).

## Files Changed

### Committed this session
- `22665fc`: `server/db/models.py` (EnrollCode), `server/routers/devices.py` (enroll rewrite + /enroll-codes + effective-limit on heartbeat/policy), `server/db/init_db.py` (seed random 8-char code + migration hook), `server/tests/test_devices.py` (+5 tests, fixed `Session` NameError), `server/tests/conftest.py` (`_reset_rate_limiter` → `limiter.reset()`), `agent/enroll.py`, `agent/main.py`, `scripts/run_agent_dev.bat`, `README.md`, `docs/api.md`, `docs/installation.md` (DEMO2024 purged), templates, seq-2 handoff.
- `d3f1856`: `shared/constants.py`, `agent/heartbeat.py`, `agent/service.py`, `server/services/policy_service.py`, `server/routers/requests.py`, `server/routers/devices.py` (effective limit), tests `agent/tests/test_offline_fail_closed.py` (new, 4), `server/tests/test_grant_one_time.py` (new, 5).
- `32e0af0`: `server/main.py` (WS auth), `agent/ws_client.py` (token in URL), `server/routers/audit.py`, `server/services/audit_service.py` (`get_logs_for_parent`), test `server/tests/test_ws_audit_security.py` (new, 5).
- `b871302`: `agent/screentime.py` (rewritten), `agent/local_cache.py` (monotonic day), `agent/service.py` (callbacks), `shared/constants.py`, test `agent/tests/test_screentime_f1.py` (new, 7).
- `42931ed`: `agent/app_hashes.py` (new), `agent/app_controller.py` (hash match), `server/db/models.py` (`blocked_app_hashes`), `shared/schemas.py`, `server/services/policy_service.py`, `server/routers/policies.py`, `server/templates/policy_edit.html` (hash UI), `server/db/init_db.py` (migration), tests `agent/tests/test_app_hashes.py` (6) + `server/tests/test_f2_app_hashes.py` (2).
- `b603aac`: `shared/policy_integrity.py` (new), `server/db/models.py` (`version`), `server/services/policy_service.py` (sign + bump), `server/db/init_db.py` (version migration), `agent/service.py` (verify+reject), `shared/constants.py` (`EVENT_POLICY_TAMPERED`), test `server/tests/test_f4_policy_integrity.py` (5).

### Uncommitted (F3 WIP)
- `shared/constants.py` — `DATA_RETENTION_DAYS`, `RETENTION_PURGE_INTERVAL_SECONDS`
- `server/services/retention_service.py` (NEW) — purge + delete-child services
- `server/routers/events.py` — imports only; endpoints pending

## User Feedback & Preferences

- User communicates in **Vietnamese**; status lines and user-facing summaries in Vietnamese (handoff files stay English per chain convention).
- **"được, hãy bắt đầu đi"** then **"Hãy bắt đầu từ những việc bạn cho là quan trọng nhất"** — once given a go-ahead, execute the sequenced plan without re-asking per step; only stop for genuine product decisions. I asked the two seq-2 blocking decisions up-front (fail-open/closed; #13 grant semantics) in one structured question; user answered both, picking my recommendations (fail-closed; one-time-until-midnight).
- User answered product decisions **with rationale expectations**: both chosen options carry "defend in Q&A" framing from the spec — the next session should also draft the one-paragraph defense text for each (fail-closed: NT6 absolute safety; one-time grant: NT3 "xin thêm giờ" semantics, no permanent privilege creep).
- Carried from earlier sessions: check-only turns = no edits; derived docs outside the repo (spec .md at parent level; repo `docs/` got `docs/spec.md`? still an open question — F3's PRIVACY.md is a REPO deliverable, so it should live in `server/` or repo `docs/` — decide and record).
- Verify-before-trust: every test count above was actually run this session; suite is green at each commit point.

## Where We're Going (REVISED 2026-10-28, seq 4 — after re-reading spec line by line)

Re-check found 4 missing BẮT BUỘC items the old plan under-counted (weekend quota, F3 event
schema/vocab, dashboard charts + child screen + audit old-values, F5 "chống lạm dụng" two
halves). Revised order:

1. **Finish F3 (in-progress, uncommitted):** (a) `POST /api/events/purge` (admin) +
   `POST /api/children/{child_id}/delete-data` (owner/admin, `_check_permission` pattern) in
   `events.py`; (b) `send_delete_local_data` in `ws_manager.py` + agent WS handler +
   `LocalCache.purge_all()`; (c) scheduled purge task in `server/main.py` (run once at boot,
   then every `RETENTION_PURGE_INTERVAL_SECONDS` in one background thread, fresh session);
   (d) `docs/PRIVACY.md` table (decision: repo `docs/PRIVACY.md` — it's a "nộp kèm"
   deliverable; copy into report bundle later); (e) "Xóa toàn bộ dữ liệu của con tôi" button
   in `child_detail.html`; (f) tests (purge boundary, delete_child_data sibling-isolation,
   403 non-owner, agent purge_all, app-import-with-startup-task); commit as one
   "F3: 90-day retention + purge + delete-all + PRIVACY.md" commit. Hard rule: no new
   feature before this is green.
2. **F1 sweep:** 7×48 weekly schedule enforcement (audit #6, 30-min resolution)
   + **weekday/weekend quota split** (spec F1 row 1 BẮT BUỘC — `Policy` has only
   `max_minutes_per_day` today; add `weekend_max_minutes_per_day` column + migration +
   agent weekday selection + dashboard UI) + verify the idle-5-min rule
   (`IDLE_THRESHOLD_SECONDS=120` vs spec 5 min — check `screentime.py`).
3. **F3/F4 conformance sweep (NEW):** (a) F3 event schema — spec's closed vocabulary
   `{ts, device_id, child_id, type, subject, duration_sec, policy_id}` with types
   `{app_start, app_stop, domain_query, blocked_app, blocked_domain, quota_warning, locked,
   unlock_request, override_granted}` vs current `Event` table (no `child_id`/`policy_id`,
   different vocab, extra `received_at`/`client_event_id`); decide: rename/mapping + add 2
   columns, or document mapping in report+PRIVACY.md; justify `client_event_id`
   (§2.3 idempotency key — the spec itself needs it) in PRIVACY.md. (b) Dashboard BẮT BUỘC:
   daily + weekly duration charts + top-10 lists (currently only 7-day totals, zero charts).
   (c) Child screen "Hôm nay em đã dùng gì" (data path exists via `LocalStateProvider`,
   only the view is missing) + NT5 audit view for child. (d) F4 audit "giá trị cũ và mới":
   `policies.py` logs `details=payload` (new only) — capture old values at all `log_action`
   call sites.
4. **F2 remaining:** SafeSearch DNS records + ≥200-item 6-group classification table
   (shared/data/classification.json + docs table).
5. **F5 remaining (risk order):** Argon2id, refresh token + revocation, AES-GCM,
   `child-view` role, cert pinning, 5-fail→15-min lockout, 12h session + CSRF,
   + **NEW two halves of spec F5 "Chống lạm dụng":** agent auto-stops if it cannot show
   the tray icon (no hidden mode) + docs section "phạm vi sử dụng hợp pháp".
6. **§2.3 idempotency key** on offline event sync + **report artifacts:** two Q&A
   defense paragraphs (fail-closed; one-time grant), §2.3 protocol description,
   docx↔md drift re-verify.

(Original pre-revision wording kept below for traceability.)

## Where We're Going (original, pre-revision)

1. **Finish F3 (in-progress, uncommitted):** (a) add `POST /api/events/purge` (admin) + `POST /api/children/{child_id}/delete-data` (owner/admin; ownership check like `_check_permission` in `policies.py`) to `server/routers/events.py`; (b) `send_delete_local_data` in `ws_manager.py` + agent handler + `LocalCache.purge_all()`; (c) scheduled purge: FastAPI `@app.on_event("startup")` background task loop (every `RETENTION_PURGE_INTERVAL_SECONDS`, run once immediately at boot); (d) `PRIVACY.md` table (repo, e.g. `docs/PRIVACY.md` or repo root — check seq-1 open question #2 on committing spec too); (e) "Xóa toàn bộ dữ liệu của con tôi" button in `child_detail.html`; (f) tests (purge boundary: events < cutoff gone, ≥ cutoff kept; delete_child_data empties child's rows; endpoint 403 for non-owner); commit as one "F3: 90-day retention + purge + delete-all + PRIVACY.md" commit.
2. **F1 remaining BẮT BUỘC: 7×48 weekly schedule enforcement (audit #6)** — agent currently has no schedule branch in `_apply_policy` / tick; add time-window check (30-min resolution per spec acceptance: "ngoài khung giờ cho phép, máy bị khóa trong 5 giây").
3. **F2 remaining: SafeSearch forcing** (`dns_proxy.py` must map search-engine domains to `forcesafesearch` variants per spec; 0 hits today) and **the ≥200-item 6-group classification table** (spec appendix rules: public-safe domains only, 0 adult-content, groups = giáo dục 20 / giải trí 10 / MXH 8 / game 7 / DoH 5 / mô-phỏng-chặn 10 — "nộp kèm" deliverable; decide `shared/data/` runtime copy + docs table).
4. **F5 remaining (risk order):** Argon2id (replace bcrypt; keep bcrypt as fallback env-flag), refresh token + device revocation list, AES-GCM field encryption w/ DPAPI/env key, `child-view` third role (spec F5 "Ba vai trò" — roles currently `parent`/`admin` only, `models.py:37`), cert pinning in `agent/client.py`, 5-fail→15-min lock specifics, 12h session + CSRF (spec F5 session row — verify against `server/auth.py` current state; JWT 24h today, `config.py:44`).
5. **§2.3 idempotency key** on offline event sync — `Event.client_event_id` column already exists (server dedupes by it in `event_service.insert_events`? verify) + agent `client_event_id` generation in `events.py:68` (`ts-ms-uuid8`). Test the duplicate-batch case.
6. **Report artifacts:** two Q&A defense paragraphs (fail-closed; one-time grant), spec-mandated §2.3 protocol description ("bắt buộc đặc tả trong báo cáo"), and re-verify docx↔md drift (normalization method in seq-1 Evidence).

## Risks & Blockers

- **F3 WIP is mid-feature and uncommitted** — next session should finish + commit it before starting item 2 (schedule), or the F3 diff gets muddled with schedule work.
- **Scheduled background task** (purge loop) on a SQLite WAL DB: keep it single-threaded / one worker; don't add asyncio tasks that hold sessions across iterations.
- **F5 refresh-token + revocation** will change `enroll_device`/`heartbeat` auth paths (`get_device_by_token` is a full-table bcrypt scan, `devices.py:46-57`) — that scan is also O(devices) per heartbeat; consider indexing by token prefix when touching it.
- **Windows-only verification limits** (carried from seq-1): service/tray/netsh-DNS can't be exercised on this box; keep agent-side verification to unit tests + manual DNS/HTTP.
- **203 warnings** are dominated by `datetime.utcnow()` deprecations (Python 3.12+ in the env) — pre-existing, out of scope; do NOT bulk-replace (churns 20+ files, would pollute this chain's diffs).
- `PRIVACY.md` + 6-group table are **submitted deliverables** ("nộp kèm") — they belong in the repo/report bundle, not just `plans/`.

## Open Questions

1. Where exactly does `PRIVACY.md` live (repo `docs/` vs project root next to report)? Spec says "nộp kèm" — likely repo `docs/` + copy into report folder.
2. Is `docs/spec.md` (committed copy of the requirements) still wanted (seq-1 open question #2)? One `git add` away: `cp "E:/Tin/Mạng máy tính/Đồ án cuối kì/MoTa_Doan_QLyViecSuDungPCCuaTre.md" docs/spec.md`.
3. 6-group ≥200 table: `shared/data/classification.json` (agent runtime) vs `docs/` only — spec wants both "nộp kèm" (docs deliverable) and implied runtime enforcement; my recommendation: JSON in `shared/` + a `docs/` rendered table.
4. Argon2id vs scrypt: spec names both ("Argon2id hoặc scrypt (passlib)") — passlib has `argon2` extra (needs `argon2-cffi` in env); is adding a conda/pip dep acceptable, or use stdlib `scrypt` via `bcrypt`? No — scrypt isn't in bcrypt. Decide before starting.

## Quick Start for Next Session

```bash
cd "E:/Tin/Mạng máy tính/Đồ án cuối kì/project-folder/CS10008-Parental_Control_Software"
git status -s      # expect: M server/routers/events.py, M shared/constants.py, ?? server/services/retention_service.py
git log --oneline -3   # expect: b603aac F4 / 42931ed F2 / b871302 F1
conda activate computer_network
python -m pytest -q server/tests agent/tests    # expect: 98 passed, 0 failed

# Key files to read first:
#   server/services/retention_service.py   (F3 WIP — what's done, what's left)
#   server/routers/events.py              (F3 endpoints go here; imports already added)
#   server/services/ws_manager.py         (add send_delete_local_data here)
#   agent/local_cache.py                  (add purge_all() for agent-side wipe)
#   MoTa_Doan_QLyViecSuDungPCCuaTre.md (parent folder, 153 lines) — F3 bullet: retention + PRIVACY.md

# Verify current state: run the pytest line above AFTER finishing F3 endpoints;
# expect ~103+ tests.

# Next action: finish F3 — add the two purge/delete endpoints to events.py,
# WS push + agent purge_all, startup purge loop, PRIVACY.md, child_detail
# button, tests; commit as one F3 commit. Then start audit #6 (7x48 schedule).
```

## Session Closed
**Closed at:** 2026-10-28 (user chose "close without commit")
**Commit:** none — 3 F3 WIP files uncommitted (`shared/constants.py`, `server/services/retention_service.py`, `server/routers/events.py`) + this handoff file; last committed state is `b603aac`
**Session status:** Handed off to seq 4. Working tree intentionally left dirty; next session must NOT lose the 3 F3 files.
