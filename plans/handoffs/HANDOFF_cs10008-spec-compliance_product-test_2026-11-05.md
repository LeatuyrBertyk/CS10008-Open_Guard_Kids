# Handoff seq 5 — Plan items 1-6 all coded (F1–F5 + NT1–NT6 + docs + web UI), 144 tests green, real end-to-end product test 50/50; NOTHING committed (94 entries dirty)

**Date:** 2026-11-05
**Status:** IN PROGRESS — feature-complete vs spec and verified; remaining work = commit, manual-only checks (tray UI visuals, real Windows Service, admin scripts), report/defense artifacts
**Bead(s):** none (bd not installed on this machine — do not plan around it)
**Epic:** none
**Chain:** `cs10008-spec-compliance` seq `5`
**Parent:** `HANDOFF_cs10008-spec-compliance_spec-gap-impl_2026-10-29.md` (seq 4)
**Prior chain:** `HANDOFF_spec-compliance-audit_2026-10-27.md` (seq 1) > `HANDOFF_cs10008-spec-compliance_spec-gap-impl_2026-10-27.md` (seq 2) > `HANDOFF_cs10008-spec-compliance_spec-gap-impl_2026-10-28.md` (seq 3) > `HANDOFF_cs10008-spec-compliance_spec-gap-impl_2026-10-29.md` (seq 4) > this

---

## Stale References

Identifiers from seq 4 that no longer exist / changed meaning (grep-verified 2026-11-05):

- `child_router` (seq 4: "new `child_router` lives in `events.py`") — **gone**. Children endpoints moved to a dedicated `server/routers/children.py` (`router`, prefix `/api/children`), including `POST /api/children/{id}/delete-data`.
- `initEnrollCode` IIFE in `child_detail.html` — **gone**; `child_detail.html` was fully rewritten (cookie + CSRF via `OGK.json`, no Bearer/localStorage).
- `Event.received_at` — **gone**; `Event` now follows the spec F3 closed schema (`ts, device_id, child_id, type, subject, duration_sec, policy_id` + `client_event_id` idempotency key).
- `IDLE_THRESHOLD_SECONDS=120` — now **300** (spec "5 phút").
- `device_token` / `token_hash` / bcrypt device tokens — replaced by 15-min access JWT + rotating refresh token (`Device.refresh_token_hash`, `token_version`, `revoked_at`). The remaining `token_hash` hits in `server/auth.py`/`models.py`/`init_db.py` are `UserSession.token_hash` and legacy-schema detection — expected.
- `web_visit` still appears in `server/services/event_service.py`, `agent/events.py`, `agent/local_cache.py` — **intentional** legacy-alias mapping (`_LEGACY_TYPES` → `domain_query` etc.), not a stale bug.
- `JWT_SECRET` constant — removed from `server/config.py`; replaced by `get_jwt_secret()` (secrets store "jwt" / env `OGK_JWT_SECRET`). The hits are the env-var name strings.
- Seq-4 "hard rule: no new feature before F3 is committed" — **violated by necessity / overtaken**: the user's request this session ("fix các bug … tiếp tục làm tiếp những phần chưa làm") covered all remaining plan items; everything is still one uncommitted working tree on top of `b603aac`.
- **Environment fact correction:** the session summary and the Claude Code environment header both said "not a git repo". **WRONG** — `project-folder/CS10008-Parental_Control_Software/.git` exists, branch `vibe-coding-branch`, head `b603aac`. (The parent folder `Đồ án cuối kì/` is NOT a repo; the project folder IS.) I told the user "thư mục này không phải git repo nên tôi không commit gì" — that statement was incorrect; correct it with the user.

## Related Handoffs

- `HANDOFF_cs10008_parental-features-v2_*.md` (3 files) — earlier separate work stream (audit fixes / login-500 bug).
- `PLAN_fix_audit_issues_2026-10-17.md` (in `Đồ án cuối kì/`) — 19-item audit plan; all items now closed (incl. #6 schedule → 7×48).
- `.claude/plans/plan.md`, `outline.md`, `progress.md` (in `Đồ án cuối kì/.claude/plans/`) — the original 4-week plan from before this chain; `progress.md` claims "36/36 tests, bcrypt, pywin32" — **badly out of date**, do not trust it.

## Reference Documents

- `E:\Tin\Mạng máy tính\Đồ án cuối kì\MoTa_Doan_QLyViecSuDungPCCuaTre.md` — **spec of record** (153 lines; §1 NT1–NT6, §2.3 protocol, §3 F1–F5, test-dataset appendix, DANH MỤC CẤM).
- Repo `docs/`: `api.md`, `architecture.md`, `installation.md`, `security.md`, `usage.md` (all rewritten this session), `PRIVACY.md`, `LEGAL_USE.md`, `CLASSIFICATION.md` (new), `docs/testdata/f2_should_block.txt`, `docs/testdata/f2_education.txt` (new).
- No CLAUDE.md / project bible in this repo.

## Since Last Handoff

- Seq 4 planned: (1) finish F3's last 3 pieces + one commit, then (2) F1 sweep, (3) F3/F4 conformance, (4) F2 remaining, (5) F5 remaining, (6) §2.3 idempotency + report artifacts. **Reality: items 1–6 were all coded in this session** (user's request was the broad "đọc spec, đánh giá, fix bug, làm tiếp phần chưa làm"), but the F3 commit never happened — the whole thing is ONE dirty tree (62 modified files, +6145/−4931, plus 32 untracked).
- Seq-4 open question #1 "Event schema: migrate or document?" → **answered: migrate.** `Event` table rewritten to the spec schema; legacy agent type names mapped server-side; `init_db.migrate_or_reset()` backs up any legacy DB to `ogk.legacy-<ts>.db` and recreates.
- Open question #3 (classification table location) → **answered:** `shared/classification.py` (Python data, ≥200 entries, 6 groups) + generated `docs/CLASSIFICATION.md` (`python -m shared.classification --markdown`). Not JSON.
- Open question #4 "Argon2id vs scrypt" → **answered: scrypt** (`hashlib.scrypt`, spec allows it; argon2/pyotp are not installed).
- Open question #2 (`docs/spec.md` copy) → still unanswered / not done.
- Risk "Windows-only verification limits" partially retired: this session ran the **real agent (DNS proxy on 127.0.0.1:53, local API :9999, app controller, WS) against a real uvicorn server** on this Windows box — 50/50 checks pass. Still not exercised: tray UI visuals, Windows Service under SCM (pywin32 missing), admin scripts.
- Trajectory: still on spec; direction verdict at session start was "architecture on track, many demo-breaking bugs + missing BẮT BUỘC items" — all of those are now closed.

## The Goal

3-person, 7-week coursework deliverable (Windows agent + FastAPI server + parent web dashboard) for "Quản lý việc sử dụng PC của trẻ" that satisfies every **BẮT BUỘC** item of the spec (F1–F5, NT1–NT6, §2.3) without touching anything in DANH MỤC CẤM. Grading = product + report + individual oral defense; BẮT BUỘC items are preconditions. End state of this chain: all BẮT BUỘC closed with tests (✅ achieved this session), committed, plus report/defense material (demo script, design-decision paragraphs).

## Where We Are

- **Git:** repo at project folder, branch `vibe-coding-branch`, head `b603aac` (F4). **94 status entries uncommitted** (62 `M` + 32 `??`, incl. seq-3/seq-4 handoff files). User has NOT asked to commit.
- **Automated tests:** `python -m pytest -q -p no:cacheprovider` (from project dir) → **144 passed, 0 failed** (770 warnings, mostly deprecations: `datetime.utcnow`, `on_event`).
- **Real product test:** `scratchpad/product/run_product_test.py` → **50/50 PASS** on the final run (258 s).
- **F2 acceptance (`scripts/eval_f2.py`):** 48/50 = **96%** of should-block set blocked (≥95% required), **0/20** education false positives → ĐẠT.
- **Spec verdict presented to user (02:23):** F1 ✅, F2 ✅ (96%), F3 ✅, F4 ✅ (lock/unlock < 5 s measured), F5 ✅, NT1–NT6 ✅, DANH MỤC CẤM: no violations (inappropriate group uses only `.example` simulated domains).
- **Server (FastAPI):** cookie session `ogk_session` (HttpOnly, SameSite=Lax, Secure on HTTPS, 12 h, server-side `UserSession` row storing sha256) + CSRF double-submit (`ogk_csrf` cookie ↔ `X-CSRF-Token` header); Bearer also accepted (no CSRF). Roles parent/admin/child_view, centralized in `server/permissions.py` (IDOR checks at query level).
- **Passwords:** scrypt (`scrypt$N$r$p$salt$hash`), legacy bcrypt still verifies + rehashes on login; min length 10 only (docs corrected — no letters+digits rule); lockout 5 fails → 15 min (423).
- **Device auth:** enroll `{device_code, hostname, os_version, fingerprint}` → `{device_id, access_token, refresh_token, expires_in=900, policy_signing_key, child_name, policy}`; refresh rotates; revoke bumps `token_version`.
- **Policy integrity:** per-device HMAC key `HMAC(master, "ogk-policy-device:<id>")`, master from env `OGK_POLICY_SIGNING_KEY` or secrets store; no hardcoded keys anywhere.
- **At-rest encryption:** AES-GCM `EncryptedString`/`EncryptedJSON` (`enc:v1:` prefix) on child name/notes, user full_name, device hostname, request reason/response/context.
- **Secrets store:** env → `.secrets/<name>.key` (DPAPI-wrapped via `shared/dpapi.py`, else B64) → generate. `OGK_SECRETS_DIR` overrides.
- **Schema auto-migration:** `server/main.py` startup calls `init_db.ensure_schema()`; legacy DB (e.g. the user's real `server/ogk.db`, which has the OLD schema → "no such column: events.ts") gets WAL-checkpointed, backed up to `ogk.legacy-<ts>.db`, recreated. **User's real DB was never touched by tests**; it will be reset on the next real server start (user was warned: must re-register + re-enroll).
- **Agent:** `AgentCore` (`agent/service.py`) wires screentime, app_controller, dns_proxy, heartbeat, events, ws_client, local_server; dev mode `python -m agent.main --dev` runs core + tray in-process; service mode needs pywin32.
- **Lock model:** `agent/lock_state.py` reasons `quota|schedule|remote|fail_closed`; locked iff any reason; while locked, app_controller kills every non-allowlisted user process.
- **Web UI:** dashboard, child_detail (daily/weekly charts, top-10 apps/domains, per-device lock/unlock/+15/remove, enroll code, child-view account, delete-all-data), policy_edit (7×48 drag grid, weekday/weekend quota, categories, SafeSearch, hashes `tên=sha256`, apply-to-all-devices, post-save old→new diff), requests, audit (old→new diffs), child_view (`/me`), register. Verified in headless Chrome: no JS errors.
- **Docs/scripts:** PRIVACY.md, LEGAL_USE.md, CLASSIFICATION.md new; README + 5 docs rewritten; `gen_cert.py`/`.bat`, `install_service.bat` (ACL via icacls), `uninstall_service.bat`, `set_dns.bat`, `run_agent_dev.bat` rewritten.
- **3 product bugs found by the real product test and fixed this session (late):** unlock-override scope, triple quota warning, revoked-agent leftover events (details in What We Tried #13–#16).
- **Not verified:** tray icon / popups / LockOverlay visuals; Windows Service under real SCM; `install_service.bat`, `set_dns.bat` (need admin); HTTPS + cert pinning only tested via `gen_cert` happy/sad path, not in the product test.

## What We Tried (Chronological)

1. **Onboard (01:07–01:10):** read spec, seq-4 handoff, entire server/agent/templates. State matched seq 4 (113/113 green, F3 uncommitted). Verdict: architecture on track; many demo-breaking bugs + missing BẮT BUỘC items (weekend quota, 7×48, idle 5 min, event schema, charts, child screen, audit old/new, SafeSearch/DoH/6-group table, F5 security set, anti-abuse halves, PRIVACY/legal docs).
2. **Server rewrite, phases 1–6 (01:12–01:27):** spec event vocabulary in `shared/constants.py`; new `shared/schedule.py`, `shared/domains.py`, `shared/classification.py`, `shared/secrets_store.py`; rewrote `policy_integrity`, `auth.py`, `policy_service`, `event_service`, `report_service`, `audit_service`, routers (devices/events/children/auth/audit/reports/requests/policies), `models.py`, `init_db.py`, `config.py` (custom `.env` loader — python-dotenv not installed). Bug caught: `Child.parent` ↔ `User.child_id` ambiguous FK → explicit `foreign_keys=`.
3. **Test migration (01:27–01:56):** regex-removed bcrypt `token_hash` blocks from test helpers, added `_dev_token(device)` = `create_device_access_token(device)`; root `conftest.py` autouse `_isolated_secrets` (OGK_SECRETS_DIR + OGK_AGENT_DATA_DIR → tmp, clears key env vars, `secrets_store.clear_cache()`, `crypto_fields.reset_cipher()`). Fixes: dedup test expects `duplicates==1, rejected==0`; `test_new_features` was hitting the real DB → `usefixtures("temp_db")`; FastAPI `app.routes` hides included-router paths → use `app.openapi()["paths"]`; lockout test hit login rate limit 429 → monkeypatch limiter off.
4. **Agent rewrite (01:27–01:56):** config (credentials.bin DPAPI), client (refresh/401 retry, `PinnedAdapter` cert pinning), local_cache schema, events (UTC ISO ts, dedupe), new `lock_state`, `activity` (GetLastInputInfo idle, OpenInputDesktop session lock), screentime, app_controller (protects own PID tree + python agent/tray), new `notifications` (JSONL), dns_proxy (categories, SafeSearch CNAMEs, DoH block + canary NXDOMAIN, AAAA `::`), heartbeat, ws_client, local_server, service, tray_ui (5-tab InfoWindow, LockOverlay, popups), main, enroll. Tray race bug (queue drain ate `_result` messages) → per-dialog result dict in `_send_async`. Result: **134 passed**.
5. **Templates (01:56–02:20):** app.js (`OGK.csrf/fetch/json/barChart/...`), CSS, base/login/register, then dashboard, child_detail, policy_edit, requests, audit, child_view. Charts follow the dataviz skill (single series, #2a78d6 light / #3987e5 dark, hover tooltip, "Xem dạng bảng" toggle, max-value label).
6. **Template-test bugs:** enroll used wrong key → `device_code`; hash list rejected by `dict()` → server `_clean_hashes` (list or dict; drops non-64-hex; lowercases) + form format `tên=sha256`.
7. **Headless Chrome UI pass (02:20–02:22, 3 screenshots):** favicon 404 → SVG emoji favicon in base.html; audit diff rendered hashes as "(lịch tuần)" → shared `OGK.fmtPolicyValue(field, v)` + `FIELD_VI/CAT_VI/DAY_VI/blockedRanges`; chart text scaling, decimal minutes, "CT" label, dark-mode link contrast (#6ea8ff), `ul` padding → fixed. barChart now `W = max(280, round(el.clientWidth||640))`, redraws on resize.
8. **Hardening found while finishing:** legacy real DB crash (`no such column: events.ts`) → `ensure_schema()` at startup; WS token in URL query leaked to access logs → `Authorization: Bearer` header first (`?token=` fallback); enroll had no consent step → `CONSENT_TEXT` + `y` confirmation (or `--yes`); Windows service class nested in a function (pythonservice can't import) → module-level `OGKAgentService`; `run_agent_dev.bat` `%code%` expansion bug → goto-based rewrite; docs overclaimed password rule → corrected. Result: **140 passed**; reported to user at 02:23.
9. **User: "Hãy thử test sản phẩm" (06:02).** Built a real product-test harness in scratchpad (`agent_runner.py` + `run_product_test.py`), see Evidence. Safety: monkeypatched `AppController._is_user_process` so only exes under the sandbox dir can be killed (lock kills every non-allowlisted app!).
10. **Product run 1 (aborted, 28/35):** FAILs were mostly harness bugs: NT4 check read `rule_owner` but field is `who`; DNS checks compared numeric rtype (`'1'`) vs `'A'` → use `QTYPE[r.rtype]`; `/api/events?child_id=` → API takes `device_id` (and docs/api.md was wrong too); `KeyError('items')` from that 422.
11. **Real bug #1 surfaced in run 1:** "quota exhausted → lock" FAILED (`used=3 limit=1`, no lock, no "Hết hạn mức" log). Root cause: earlier remote **unlock** set `override_date` unconditionally → quota/schedule suppressed for the rest of the day.
12. **Also noticed in run 1:** setting quota to 1 minute logged warnings for thresholds 10, 5, 1 at the same second (13:06:17) → child gets 3 popups at once.
13. **Fix #1 (`agent/service.py` `handle_command` unlock):** capture `active = lock_state.reasons(cache)` before removing; set override + clear `grace_started_at` ONLY if `QUOTA` or `SCHEDULE` in `active`; different notify text ("tới hết hôm nay" vs plain). Docs updated in `lock_state.py` docstring + `docs/architecture.md`.
14. **Fix #2 (`agent/screentime.py` `_fire_warnings`):** compute `crossed = [th for th in THRESHOLDS if remaining <= th and th not in fired]`; mark all fired; warn once with `min(crossed)` only if `remaining > 0`.
15. **Product run 2: 49/50.** Remaining FAIL "Bộ đệm sự kiện trên máy đã xóa": delete-data purge DID run (13:15:26 "Đã xóa 1 sự kiện"), but agent generated new events afterwards, then got revoked at 13:16:25 → those events stranded on the child's PC forever (can't upload).
16. **Fix #3 (`agent/service.py`):** first attempt purged in a thread after `stop()` — rejected because `stop()` sets `stopped` and the main thread (service/agent_runner) exits → daemon thread killed before purge. Final: `_on_revoked` sets `self._purge_on_stop = True`; `stop()` calls `_purge_after_revoke()` (purge_all + notifications.clear) **before** `self.stopped.set()`.
17. **Product run 3: 50/50.** Full suite **144 passed**. Reported to user at 06:23 (Vietnamese) incl. "not tested" list and the lock-closes-all-apps behavior note.

## Key Decisions

- **Event schema: migrate (not document a mapping).** Rewrote `Event` to the spec's closed fields; kept `client_event_id` as the §2.3 idempotency key (unique per device). Legacy type names mapped server-side. Rejected: keep old table + mapping doc (spec says the schema is BẮT BUỘC and closed).
- **scrypt over Argon2id** — argon2 not installed, spec permits scrypt; avoids new dependency.
- **Server-side session + CSRF double-submit instead of JWT-in-localStorage** — XSS can't steal HttpOnly cookie; Bearer kept for API clients/tests.
- **DNS upstream = the system's own resolver** (registry) → env `OGK_DNS_UPSTREAM` → config `dns_upstream` → fallback 8.8.8.8 (documented). Rationale: DANH MỤC CẤM #3 "không gửi dữ liệu tới bên thứ ba" — we don't introduce a new third party.
- **Inappropriate category = only `.example` simulated domains** (spec: "Tuyệt đối không sử dụng … tên miền có nội dung người lớn").
- **F5 anti-abuse = tray watchdog self-stop:** service mode requires a tray report within `TRAY_GRACE_SECONDS=180` while explorer.exe runs; otherwise alert `tray_unavailable`, unlock, stop. Dev mode: tray failure → exit code 2.
- **Unlock override scope (changed this session):** only when the unlock lifted an automatic quota/schedule lock. Rejected: old behavior (always override the whole day — a 5-minute "punishment" lock wiped bedtime); per-reason override until window end (more complex, no spec need).
- **delete_local_data keeps enforcement state** (`current_policy`, `lock_reasons`, `lock_details`, `is_locked`, `usage_today`, `override_date`, `last_heartbeat_success_at`, `fail_closed_cause`, `done_commands`) — otherwise "delete my data" would reset the child's quota. Revoke, in contrast, purges everything (no parent left to enforce for).
- **Lock closes all non-allowlisted apps immediately, no save grace** — consistent with spec "khóa trong 5 giây"; flagged to user as a behavior to state in the report.
- **Product test runs on the user's real machine with a kill sandbox**, scratch DB/secrets/data dir, port 8800 — never the real `server/ogk.db`.

## Evidence & Data

**Test-count trajectory (whole chain):**

| Point | Tests |
|---|---|
| `b603aac` (F4, last commit) | 98 |
| seq 4 end (F3 WIP) | 113 |
| this session after server+agent rewrite | 134 |
| + web pages, schema migration, WS-bearer, real-WS e2e | 140 |
| + `test_sudden_low_quota_warns_once`, 2 unlock tests | 143 |
| + `test_revoked_agent_purges_unsent_events_on_stop` | **144** |

**Product-test run history:**

| Run | Result | FAIL causes |
|---|---|---|
| 1 | 28/35 (crashed at events step) | 5 harness bugs (1 NT4 check read wrong field — it is `who`; 4 DNS checks compared numeric rtype), 1 harness KeyError (`/api/events` needs `device_id`), **1 real bug** (quota never locks after a remote unlock) |
| 2 | 49/50 | **1 real bug**: unsent events left on PC after revoke |
| 3 | **50/50** | — (runtime 258 s) |

**Product run 3 — all 50 checks (timestamps = seconds since start):**

| t (s) | Check | Detail |
|---|---|---|
| 2.1 | Server health | uvicorn :8800 |
| 2.2 | Parent register | `me.lan`, role parent |
| 2.3 | Enroll code 8 chars | `YTBUFTJ5` |
| 2.8 | CLI `agent.enroll --yes` | prints next step `python -m agent.main --dev` |
| 2.8 | Consent text shown | `CONSENT_TEXT` |
| 2.9 | Token not in config.json; credentials.bin `DPAPI:` | |
| 2.9 | Age default policy (9 y) | `['social','inappropriate']` + SafeSearch |
| 4.0 / 4.1 | Agent up; local API 401 without token | |
| 6.4 | Signed policy applied | v=2 |
| 6.4 | Dashboard sees device online | heartbeat |
| 10.1 | Block by NAME | killed in 0.5 s |
| 10.1 | NT4 notification has reason + who | "Ứng dụng 'ogk_test_game' nằm trong danh sách bố mẹ chặn" / "Luật do phụ huynh 'me.lan' đặt (cập nhật 2026-11-05 06:12 UTC)" |
| 17.2 | Block by SHA-256 (renamed copy) | |
| 24.3 | Unblocked app keeps running | |
| 24.5 | Remote lock via WS | realtime_sent=True, **0.11 s** |
| 25.5 | Lock closes non-allowlisted apps | |
| 25.5 | Lock screen lists 111/113/114/115 (NT6) | |
| 25.6 | Remote unlock | **0.07 s** |
| 30.6 | App runs after unlock | |
| 30.7 | DNS parent-blocked domain → 0.0.0.0 | example.org |
| 30.7 | DNS social subdomain → 0.0.0.0 | tiktok.com |
| 30.7 | AAAA blocked → `::` | |
| 30.8 | Education resolves via system DNS | vi.wikipedia.org → CNAME dyna.wikimedia.org + 103.102.166.224 |
| 30.8 | SafeSearch Google | CNAME forcesafesearch.google.com → 216.239.38.120 |
| 30.8 | DoH canary `use-application-dns.net` | rcode=3 NXDOMAIN |
| 30.8 | DoH endpoint dns.google blocked | 0.0.0.0 |
| 30.8 | Child "Con nghĩ bị chặn nhầm" | |
| 30.8 | Parent sees request with domain context | |
| 31.5 | Approve → allowed_domains; www.tiktok.com resolves | |
| 31.6 | Quota warning before lock | single warning, remaining=1 |
| 128.0 | Quota exhausted + 60 s grace → lock reason `quota` | used=2 limit=1 text "Đã dùng hết 1 phút của hôm nay" |
| 128.0 | Child "Xin thêm giờ" while locked | |
| 128.2 | Approve +15 → auto unlock | limit_today=16 remaining=14 |
| 160.2 | Server events cover all types | app_start, blocked_app, blocked_domain, domain_query, locked, override_granted, quota_warning, unlock_request |
| 160.2 | Only eTLD+1 subjects | example.org, google.com, tiktok.com, wikipedia.org |
| 160.2 | Closed event schema (no content fields) | keys: child_id, device_id, duration_sec, id, policy_id, subject, ts, type |
| 160.2 | Parent report | today=1′, blocked=6, top_blocked bai_tap×2, doi_ten_roi×1, ogk_test_game×1 |
| 160.3 | Audit: old→new + IP per policy change | 6 rows |
| 160.3 | Child tab "Hôm nay em đã dùng gì" | usage 2, apps bai_tap 2′, domains wikipedia.org |
| 160.3 | Child tab "Bố mẹ đã thay đổi gì" hides IP | 5 rows |
| 163.4 | Tampered local policy (9999 min) rejected | lock=['fail_closed'] |
| 171.4 | Server got `policy_tampered` | |
| 171.4 | Valid server policy → fail_closed cleared | |
| 192.8 | No tray (REQUIRE_TRAY=1, grace 15 s) → agent self-stops | |
| 193.8 | Parent got `tray_unavailable` | |
| 197.7 | Delete all child data (server) | events 25, requests 2, audit 17, devices 1, ws_pushed 1 |
| 257.8 | Agent receives delete + revoked → stops | revoke noticed at next heartbeat (~60 s) |
| 257.8 | Local event buffer empty | after fix #3 |
| 257.8 | Server no longer has the child | 403/404 |

**Agent log evidence for the bugs:**

```
# run 1 (before fix #2): three warnings same second
13:06:17 [INFO] ogk.agent.screentime: Cảnh báo quota: còn 1 phút (ngưỡng 10)
13:06:17 [INFO] ogk.agent.screentime: Cảnh báo quota: còn 1 phút (ngưỡng 5)
13:06:17 [INFO] ogk.agent.screentime: Cảnh báo quota: còn 1 phút (ngưỡng 1)
# run 3: grep -c "Cảnh báo quota" agent.out → 1
# run 2 (before fix #3): purge ran, then revoke left new events
13:15:26 [WARNING] ogk.agent.core: Đã xóa 1 sự kiện + dữ liệu hoạt động cục bộ (Xóa toàn bộ dữ liệu của con tôi)
13:16:25 [ERROR] ogk.agent.heartbeat: Thiết bị đã bị phụ huynh gỡ — dừng agent
13:16:25 [WARNING] ogk.agent.events: Không flush được events (sẽ thử lại): Chưa ghép đôi
# run 3: 13:21:46 [INFO] ogk.agent.core: Đã xóa 1 sự kiện chưa gửi + dữ liệu hoạt động cục bộ
```

**Latency measurements:** block-by-name 0.5 s (APP_SCAN_INTERVAL=2); WS lock 0.08 s (run 1) / 0.11 s (run 3); WS unlock 0.06 / 0.07 s; real-WS e2e unit test asserts unlock < 5 s; quota lock fired ~96 s after warning (1 min usage + 60 s grace, 5 s tick).

**F2 evaluation:** `scripts/eval_f2.py` → 48/50 blocked (96%), 0/20 education false positives. The 2 misses are deliberately-included social domains not in the table (`mastodon.social`, `www.kik.com`) — honest result.

**Classification table sizes (`shared/classification.py`):** education ~63, entertainment 35, social 30, games 35, inappropriate 35 (`.example`), unclassified 10; APP_CATEGORIES ~45; DOH_ENDPOINTS 12.

**Diff size:** `git diff --stat` → 62 files changed, 6145 insertions(+), 4931 deletions(−); 32 untracked entries.

**Data files:**
- Product harness: `C:\Users\Admin\AppData\Local\Temp\claude\E--Tin-M-ng-m-y-t-nh-----n-cu-i-k-\605018ff-cad3-40b6-9e29-be4cac8e8432\scratchpad\product\run_product_test.py`, `agent_runner.py`
- Results: `…\scratchpad\product\result.txt` (run 3), work dir `…\scratchpad\product\work\` (agent.out, server.log, ogk.db, agentdata, sandbox, secrets)
- (Scratchpad is session-temp — copy the harness into the repo if it should survive.)

**Bugs fixed in the 02:23 report (phase 1, before the product test):**

| # | Bug | Fix |
|---|---|---|
| 1 | Server on legacy DB → `no such column: events.ts` | `ensure_schema()` on startup: backup `ogk.legacy-<ts>.db` + recreate |
| 2 | WS device token in URL query → written to access logs | `Authorization: Bearer` header (`agent/ws_client.py` `additional_headers`), server reads header first |
| 3 | Windows service class nested in a function → pythonservice can't import | module-level `OGKAgentService`, `_HAS_PYWIN32` guard |
| 4 | `run_agent_dev.bat` always read an empty enroll code (`%code%` expansion inside block) | goto-based rewrite, checks `credentials.bin` |
| 5 | No consent step at enroll on the child PC | `CONSENT_TEXT` + `y` (or `--yes`) in `agent/enroll.py` |
| 6 | Hash form sent a list; server `dict()` rejected | `_clean_hashes` in `policy_service.py` + `tên=sha256` form format |
| + | UI: favicon 404, hash diff shown as "(lịch tuần)", chart scaling/decimals/"CT" label, dark link contrast, `ul` padding | see What We Tried #7 |

**Product harness design (`run_product_test.py`):**
- Setup: uvicorn `server.main:app` on **port 8800**; env `OGK_DB_PATH`, `OGK_SECRETS_DIR`, `OGK_AGENT_DATA_DIR` → `product\work\…`; sandbox dir `work\sandbox` with copies of `C:\Windows\System32\PING.EXE` renamed (`ogk_test_game.exe`, `bai_tap.exe`, `doi_ten_roi.exe`) run as `-n 900 127.0.0.1` long-lived processes (helper `dummy(name)`).
- Agent launched via `agent_runner.py` (env `OGK_ROOT`, `OGK_TEST_SANDBOX`, optional `REQUIRE_TRAY=1`, `TRAY_GRACE=15` → sets `service.TRAY_GRACE_SECONDS` and `TRAY_CHECK_SECONDS=3`); prints `AGENT_STOPPED` on exit.
- Parent side = `requests` with Bearer session token from `/api/auth/login`; child side = local API with `local_token.txt` from the agent data dir; an `activity_loop` thread posts `/activity {idle_seconds: 0, session_locked: false, foreground_pid: <dummy pid>}` so screen time counts.
- DNS queries with `dnslib` `DNSRecord.question(name, qtype).send("127.0.0.1", 53)`; answers rendered as `(QTYPE[r.rtype], str(r.rdata))`.
- Safe policy first (no bedtime, all-allowed schedule, quota 600) so the real clock never locks the test mid-way; quota step sets `max_minutes_per_day=1, weekend_max_minutes_per_day=1`.
- Tamper step: stop agent, edit `current_policy` in `LocalCache()` (max 9999, blocked_apps []), restart → expect rejection + `fail_closed` + `policy_tampered` audit, then recovery.

**Env vars (complete list used by the product):** `OGK_DB_PATH` (new), `OGK_SECRETS_DIR`, `OGK_AGENT_DATA_DIR`, `OGK_DNS_UPSTREAM` (new), `OGK_SERVER_HOST`, `OGK_USE_HTTPS`, `OGK_POLICY_SIGNING_KEY`, `OGK_DATA_KEY`, `OGK_JWT_SECRET`, `OGK_ADMIN_PASSWORD`, `OGK_DEMO_PASSWORD`, `OGK_CORS_ORIGINS`, `OGK_TRUST_PROXY`. Project `.env` is loaded by a custom loader in `server/config.py`.

**Raw wire contracts (copy, don't re-derive):**

```
WS server→agent: {"type":"command","action":"lock_now|unlock|add_time|policy_update|delete_local_data",
                  "command_id":N,"by":"<parent>","reason":"...","minutes":15,"policy":{...}}
Heartbeat req:   {usage_minutes_today, usage_date, is_locked, pending_events_count, policy_version, policy_signature}
Heartbeat resp:  {ack, server_time, policy_version, policy_updated, new_policy, commands:[{id, action, ...}], force_lock}
Event batch:     POST /api/events {"events":[{ts(UTC ISO), type, subject, duration_sec, client_event_id}]}
                 → {"accepted","duplicates","rejected"}
Alerts:          POST /api/events/alerts {type ∈ clock_tamper|policy_tampered|offline_fail_closed|local_data_deleted|tray_unavailable, details, ts}
PUT /api/policies/{device_id} editable: max_minutes_per_day, weekend_max_minutes_per_day ("" clears), blocked_apps,
                 blocked_app_hashes {name: sha256}, blocked_domains, allowed_domains, schedule {mon..sun: 48×'1'/'0', 1=allowed},
                 bedtime_start, bedtime_end, blocked_categories ⊆ {education,entertainment,social,games,inappropriate,unclassified}, safesearch_enabled
Device actions:  POST /api/devices/{id}/lock | /unlock | /add-time ; DELETE /api/devices/{id}
Requests:        GET /api/requests?status=pending|all ; POST /api/requests/{id}/respond {approved, response_message, grant_minutes 0..240}
Delete data:     POST /api/children/{id}/delete-data → {ok, child_id, events_deleted, requests_deleted, audit_logs_deleted, devices_deleted, viewer_accounts_deleted, ws_pushed}
```

## Code Analysis

- `agent/service.py` `AgentCore.handle_command(cmd)` — dedupes by `command_id` in state `done_commands` (last 100); actions `lock_now` (add REMOTE + `events.locked("remote")`), `unlock` (fix #1 logic), `add_time` (notify + `heartbeat.trigger_now()` to fetch new `granted_minutes_today`), `policy_update` (`_apply_policy`); always `_sync_lock()` at end. Unit-testable on a `SimpleNamespace(cache, _notify, _sync_lock)` (see `_unlock` helper in `agent/tests/test_enforcement.py`).
- `AgentCore.stop()` order: `_ws_stop.set()` → stop app_controller, screentime, heartbeat → `events.flush_now()` → `events.stop()` → `dns_proxy.stop()` → `local_server.stop()` → `if _purge_on_stop: _purge_after_revoke()` → `stopped.set()`. Anything that must happen before process exit must go before `stopped.set()`.
- `agent/screentime.py` `ScreenTimeCounter.check_quota(used, now_dt)` → `_fire_warnings` → `_check_schedule` (if policy) → `_enforce_grace_and_lock(used, remaining, now_dt, override)`: `remaining>0 or override` clears grace + QUOTA; else start `grace_started_at` (logs "Hết hạn mức (x/y) - ân hạn 60s"), lock when `≥ QUOTA_GRACE_SECONDS`. Usage counted only when active (idle < 300 s, session not locked) AND not locked; elapsed capped at 2 ticks.
- `agent/lock_state.py`: `add(cache, reason, detail)` / `remove(cache, *reasons)` return "changed" bool; `set_override_today` / `override_active` use local date string `override_date`.
- `agent/app_controller.py` `AppController._is_user_process` (staticmethod) is the single kill-eligibility gate → the product harness monkeypatches it for the sandbox.
- `agent/dns_proxy.py` `FilteringResolver.decide(qname)` order: canary → allowlist → policy allowed → DoH → locked → blocked list → category → safesearch. `resolve_upstream_host` order: config `dns_upstream` → env `OGK_DNS_UPSTREAM` → registry → fallback.
- `server/routers/events.py` `list_events(device_id: Query(...), page, page_size, days≤90)` — **device_id is required**; `/api/audit?child_id=` (optional) is the child-scoped one. Don't mix them up again.
- `server/db/init_db.py`: `_db_path()` honors `OGK_DB_PATH`; `migrate_or_reset() -> bool`, `ensure_schema() -> bool`, `add_missing_columns` iterates `Base.metadata.tables.values()` (avoids SAWarning on FK cycle).
- Key constants (`shared/constants.py`): APP_SCAN_INTERVAL=2, SCREENTIME_CHECK_INTERVAL=5, IDLE_THRESHOLD_SECONDS=300, QUOTA_GRACE_SECONDS=60, QUOTA_WARNING_THRESHOLDS=[10,5,1], EVENT_FLUSH_INTERVAL_SECONDS=30, heartbeat 60 s (server limit 2/min), LOCAL_IPC_PORT=9999, DNS 127.0.0.1:53, TRAY_GRACE_SECONDS=180, DOMAIN_QUERY_DEDUP_SECONDS=600, DATA_RETENTION_DAYS=90, ONLINE_THRESHOLD_SECONDS=150 (report_service).
- Local agent API (token in `local_token.txt`): GET `/state`, `/ping`, `/today`, `/usage-stats`, `/audit-log`, `/notifications`; POST `/activity {idle_seconds, session_locked, foreground_pid, username}`, `/tray-status`, `/notifications/read`, `/request-extra-time {extra_minutes, reason}`, `/report-false-block {kind, subject, block_reason, reason}`.
- Notifications JSONL record fields: id, type, subject, title, reason, **who**, locked, timestamp, read (30 s dedupe).

## Files Changed

### This session's late fixes (after the 02:23 report)
- `agent/service.py` — unlock override scope (fix #1); `_purge_on_stop` flag + `_purge_after_revoke()` called inside `stop()` (fix #3)
- `agent/screentime.py` — `_fire_warnings` single warning for crossed thresholds (fix #2)
- `agent/lock_state.py` — module docstring on override semantics
- `docs/architecture.md` — unlock semantics paragraph; `docs/api.md` — `/api/events?device_id=&days=7`
- `agent/tests/test_enforcement.py` — `_unlock` helper, `test_unlocking_remote_lock_keeps_daily_quota`, `test_unlocking_quota_lock_overrides_rest_of_day`, `test_revoked_agent_purges_unsent_events_on_stop`
- `agent/tests/test_screentime_f1.py` — `test_sudden_low_quota_warns_once`

### Whole-session source (summary; full list = `git status -s`)
- `shared/`: constants, schemas, policy_integrity (rewritten); NEW classification, domains, dpapi, schedule, secrets_store
- `server/`: auth, config, main, db/models, db/init_db, all routers, services (audit, event, policy, report, ws_manager); NEW crypto_fields, permissions, routers/children, services/retention_service
- `server/templates/` + `static/`: all rewritten; NEW audit.html, child_view.html, register.html
- `agent/`: all modules rewritten; NEW activity.py, lock_state.py, notifications.py
- `scripts/`: gen_cert.bat, install_service.bat, run_agent_dev.bat, uninstall_service.bat modified; NEW eval_f2.py, gen_cert.py, set_dns.bat
- `docs/`: 5 rewritten; NEW PRIVACY.md, LEGAL_USE.md, CLASSIFICATION.md, testdata/
- Root: NEW `conftest.py`; `.gitignore` (+ `.secrets/`, `.env`, `agent/credentials.bin`, `agent/config.json`, `local_token.txt`, `*.db`); README

### Tests (new files)
- `server/tests/test_e2e_agent.py` (live uvicorn + real WS), `test_f5_security.py`, `test_web_pages.py` (3), `test_schema_migration.py` (2), `test_f3_retention.py`; `agent/tests/test_enforcement.py` (16), `test_purge_all.py`

## User Feedback & Preferences (REQUIRED — never omit)

- Communicates in **Vietnamese**; all user-facing text in Vietnamese; code comments Vietnamese; handoff files English (chain convention).
- Original request (01:07): "Bạn hãy đọc lại file MoTa_Doan_QLy.... là file chứa yêu cầu của đồ án này. Sau đó đọc toàn bộ nội dung có trong project-folder … xác định project có đang đi đúng với yêu cầu của đề hay không. Sau đó bắt đầu thực hiện các công việc fix các bug có trong đồ án, tiếp tục làm tiếp những phần chưa làm của đồ án..." — broad mandate: execute without per-step confirmation, stop only at genuine product decisions (carried from seq 3/4).
- Second request (06:02): **"Hãy thử test sản phẩm"** — user wants evidence the product actually works, not just unit tests. The format that worked: per-feature pass table + "real bugs fixed" list + "behavior to know" + "not tested" list.
- User did not comment on either report beyond issuing the next request → treat the 02:23 verdict and the 06:23 test report as accepted.
- **Commit only when asked** — no commit requested yet. (User also may believe there is no git repo because I said so — correct this.)
- Spec rules the user's project must keep (verbatim, spec): DANH MỤC CẤM 1–4; NT2 "[Không lưu URL đầy đủ, tiêu đề cửa sổ, nội dung gõ phím, ảnh chụp màn hình.]"; "Tuyệt đối không sử dụng, truy cập hay đính kèm tên miền có nội dung người lớn để 'thử nghiệm'."; F5 "Sản phẩm không được có chế độ ẩn. Nếu không thể hiển thị biểu tượng, agent phải tự dừng."
- Implicit safety preference honored: testing on the user's own machine must not close their real apps or touch their real DB.
- Offers left open to the user: (a) write a step-by-step demo script for the defense; (b) copy the product-test harness into the repo `tests/` as testing evidence.

## Where We're Going

1. **Tell the user the repo IS a git repo** (branch `vibe-coding-branch`, head `b603aac`, 94 dirty entries) and ask whether to commit. If yes: suggested split — (a) F3 retention/purge (seq-4 unit), (b) F1/F2/F4/F5 server+agent rewrite, (c) web UI, (d) docs/scripts, (e) product-test fixes — or one big commit if the user prefers. Run full suite before committing.
2. **Small hygiene before commit:** add `agent/block_notifications.jsonl` (and check `agent/agent.log`, `agent/local_cache.db`) to `.gitignore` — `git check-ignore` returned nothing for `block_notifications.jsonl`. Verify `git status` shows no secrets/DBs.
3. **Optionally move the product harness into the repo** (e.g. `tests/product/run_product_test.py` + `agent_runner.py`, parametrize ROOT/paths, keep the sandbox kill guard) — scratchpad is temporary.
4. **Manual checks the user must do** (can't be automated here): tray icon + popups + LockOverlay visuals in `--dev`; Windows Service with pywin32 installed (`pip install pywin32` + `pywin32_postinstall -install`) via `install_service.bat` on a VM/test account; `set_dns.bat` as admin; HTTPS with `gen_cert.py` + `--pin`.
5. **Report/defense artifacts:** demo script (register → enroll → block → lock/unlock → quota → requests → audit → delete data); Q&A paragraphs: fail-closed (NT6), one-time grant (NT3), DNS upstream = system resolver (no third party), tray self-stop (F5), unlock-override scope, lock closes apps without save grace, delete_local_data keeps enforcement counters.
6. Optional cleanups: deprecation warnings (`datetime.utcnow`, `@app.on_event`) — cosmetic, 770 warnings; `docs/spec.md` copy (open since seq 1).

## Risks & Blockers

- **94 uncommitted entries** — a single accidental `git checkout .`/clean would lose the whole session. Commit soon (with permission).
- **User's real `server/ogk.db` has the legacy schema** → first real server start backs it up and recreates (user must re-register + re-enroll). Warned at 02:23.
- **pywin32 not installed** → Windows Service path untested; code was restructured to pywin32's requirements (module-level class) but never run under SCM.
- Product harness relies on DNS port 53 and :9999 being free and on `dnslib`; it must run with the sandbox kill guard — **never run the real agent's lock on this machine without it** (lock kills every non-allowlisted user process).
- Revocation is detected only at the next heartbeat (~60 s); WS `delete_local_data` is immediate. Acceptable, but don't promise "instant stop" in the report.

## Open Questions

1. Commit strategy (one commit vs. split) — user's call.
2. Should the product-test harness become part of the submission (`tests/`)?
3. Does the user want the demo script / defense Q&A write-up?
4. `docs/spec.md` copy of the spec — still wanted? (open since seq 1)

## Quick Start for Next Session

```bash
cd "E:/Tin/Mạng máy tính/Đồ án cuối kì/project-folder/CS10008-Parental_Control_Software"
git branch --show-current          # vibe-coding-branch
git log --oneline -1               # b603aac F4 ...
git status -s | wc -l              # 94 (62 M + 32 ??) unless committed since

# Python (conda NOT on PATH):
PY=/c/Users/Admin/miniconda3/envs/computer_network/python.exe
$PY -m pytest -q -p no:cacheprovider          # expect 144 passed

# Key files to read first
#   agent/service.py        (AgentCore: handle_command, stop, _on_revoked, _on_delete_local_data)
#   agent/screentime.py     (quota/schedule/grace/warnings)
#   agent/lock_state.py     (lock reasons + override semantics)
#   server/routers/devices.py, server/routers/children.py
#   docs/architecture.md, docs/PRIVACY.md

# Evidence
#   scratchpad\product\result.txt (50/50) — session-temp; re-run harness if gone:
#   PYTHONIOENCODING=utf-8 $PY "<scratchpad>/product/run_product_test.py" "$(pwd -W)" > "<scratchpad>/product/result.txt"
$PY scripts/eval_f2.py             # expect 96% blocked, 0 education FP

# Next action
#   Tell the user (in Vietnamese) that the project folder IS a git repo with 94 uncommitted
#   entries on vibe-coding-branch, fix .gitignore for agent/block_notifications.jsonl,
#   and ask whether to commit (and how to split).
```

## Session Closed
**Closed at:** 2026-11-05 (user chose "close without commit")
**Commit:** none — working tree intentionally dirty (94 entries on `vibe-coding-branch`, head `b603aac`; this handoff is untracked too)
**Session status:** Handed off to seq 6. Next session: tell the user the folder IS a git repo, fix `.gitignore` (`agent/block_notifications.jsonl`), run the full suite (expect 144), then ask about committing. Do NOT lose the uncommitted work.
