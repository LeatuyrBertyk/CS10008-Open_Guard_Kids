# Handoff seq 1 — Requirements-doc .md conversion (done) + spec-compliance audit of OGK project

**Date:** 2026-10-27
**Status:** COMPLETED (audit) / ready for next session to act on
**Bead(s):** none (beads/bd not installed on this machine)
**Epic:** none
**Chain:** `cs10008-spec-compliance` seq `1`
**Parent:** `none — first in chain`
**Prior chain:** none — new chain (sibling handoffs on the repo list under Related Handoffs)

---

## Related Handoffs

- `HANDOFF_cs10008_parental-features-v2_2025-01-19.md` — seq 1, chain `cs10008-parental-features-v2`, separate work stream
- `HANDOFF_cs10008_parental-features-v2_audit-fixes_2026-10-18.md` — seq 2 of that chain: 19-item `project-audit.md` fixes + "make the server runnable" pivot. **Most relevant sibling** — its open items (#13, #14, #19) are still live in this repo.
- `HANDOFF_cs10008_parental-features-v2_login-500-dashboard-bug_2026-10-18.md` — the TemplateResponse 500 bug, fixed in the seq-2 session.

## The Goal

Two tasks, both done:

1. Convert the course-project requirements document `MoTa_Doan_QLyViecSuDungPCCuaTre.docx` (the spec for the "OGK" parental-control system, CS10008) into a Markdown file placed **next to it in the parent folder** (`E:\Tin\Mạng máy tính\Đồ án cuối kì\`) so future sessions can read the spec cheaply. ✅ Done, verified.
2. **Check-only** (user explicitly said: "Ở lượt này chỉ cần kiểm tra thôi"): read the spec and audit `project-folder/CS10008-Parental_Control_Software/` to see what is implemented vs what the spec demands. No code changes were made this session.

The end state for the project: a 3-person, 7-week coursework deliverable (Windows agent + FastAPI server + parent dashboard) that satisfies every **BẮT BUỘC** (mandatory) requirement in the spec, because the grade is "sản phẩm + báo cáo + vấn đáp cá nhân" on system/network programming.

## Where We Are

**Task 1 — .md conversion (DONE):**
- `E:\Tin\Mạng máy tính\Đồ án cuối kì\MoTa_Doan_QLyViecSuDungPCCuaTre.md` created (153 lines).
- Verified complete: extracted all 197 paragraphs from the docx (`word/document.xml` via Python zipfile+ElementTree), normalized both (strip diacritics, lowercase, drop punctuation/whitespace) → **0 paragraphs missing from the .md**. The 20 "false alarms" from a naive compare were pure formatting diffs (em-dashes, bold markers, ASCII-art lines).
- Docx text extraction must write to a UTF-8 file first — direct `print()` crashes on this machine (console codepage cp1252, `UnicodeEncodeError`). Use `PYTHONIOENCODING=utf-8` or write-to-file.
- Known source glitches **in the docx itself** (kept verbatim in the .md, worth cleaning before the report): ASCII diagram lines `| lenh gap |`, `+---------------^---------------+`, and unaccented labels `Dong ho con lai`, `Nut 'Xin them gio'`, `Cau hinh tu xa, moi thiet bi`.

**Task 2 — compliance audit (DONE, results below):**
- Full grep-based sweep of agent/, server/, shared/ against every spec requirement (§1 NT1–NT6, §2.3 protocol, §3 F1–F5, F5 security table, appendix test dataset).
- Baseline tests: `pytest server/tests agent/tests` → **58 passed, 2 failed** (the two known test-bug failures from audit item #19, listed in Evidence).
- Git: branch `vibe-coding-branch`, last commit `74269fa Upload ver 2`; working tree still dirty from the previous session (15 modified files + untracked `plans/`, `run_verify.sh`, `verify.py`). Nothing committed since.
- `bd` (beads) is not installed; do not plan around it.

## What We Tried (Chronological)

1. **docx → .md conversion.** No python-docx available; used `zipfile` + `ElementTree` on `word/document.xml`, iterating `<w:p>` and joining `<w:t>` text. First attempt crashed printing Vietnamese chars (cp1252 console) → write extraction to a UTF-8 file instead of stdout. Converted tables in the docx to proper Markdown tables (the docx stores table cells as separate paragraphs, so the extraction is paragraph-stream, not table-aware — tables had to be hand-reconstructed from the stream).
2. **Verification pass (user asked "double check lại nội dung được chuyển").** Programmatic paragraph-containment check with two normalizations:
   - Naïve (strip whitespace only, case-sensitive): 20 "missing" → all explained by em-dash/bold/ASCII diffs, nothing real.
   - Aggressive (NFD-strip diacritics, lowercase, punctuation removed, whitespace collapsed): **0 missing**. This is the method to reuse for future docx↔md drift checks.
3. **Compliance audit (check-only).** Grep sweeps per requirement group: enrollment (`DEMO2024` hardcode found at `server/routers/devices.py:145`), heartbeat (`HEARTBEAT_INTERVAL_SECONDS` = 60 ✓), websocket (`ws_manager` + `ws_client` ✓ but no auth, audit #15 still open), idempotency (0 hits ✗), fail-open/closed (0 hits ✗), SHA-256 app hash (0 hits ✗), weekly 7×48 schedule (schema-only, agent never enforces ✗), clock-tamper (0 hits ✗), SafeSearch (0 hits ✗), 6-group/200-item classifier (absent — `shared/allowlist.py` is a ~31-entry allowlist, 159 lines ✗), retention 90d/purge (0 hits ✗), PRIVACY.md (absent ✗), HMAC/policy signature (0 hits ✗), refresh token (0 hits ✗), AES-GCM/DPAPI (0 hits ✗), Argon2/scrypt (bcrypt used instead ✗), TOTP (0 hits, optional bonus), cert pinning (0 hits ✗), roles (only `parent`/`admin`, missing `child-view` ✗), DoH handling (0 hits ✗).
   - Positive confirmations: 1-parent:n-child:m-device model ✓, NT5 child-visibility endpoints ✓ (`client.py:225,241`), urgent-WS lock/unlock/`+15min` ✓, local SQLite event cache for offline ✓, TLS 1.2 enforcement on server ✓ (`main.py:245`), rate limiter ✓, Jinja2 dashboard with mobile-friendly constraint ✓, audit log table ✓.
4. **Ran the test suite** to anchor the "current state" number: 58/60 passing, same 2 failures as the seq-2 handoff predicted (both in `server/tests/test_new_features.py`, both test-side bugs per audit #19: `LocalCache(cache_dir=…)` wrong kwarg, and `TrayApp._show_startup_notification` asserted on the wrong class).

## Key Decisions

- **New chain `cs10008-spec-compliance` instead of extending `cs10008-parental-features-v2`.** Rationale: seq-2's work stream was "fix the 19-item internal audit + get the server running"; this session's work stream is "map the external course spec to the codebase and grade the gaps". Related but distinct — cross-listed as siblings, not parent. If the next session starts implementing spec items, it may be cleaner to resume the features-v2 chain (or a third "spec-gap-implementation" chain) — either way, read both.
- **Check-only was honored.** User explicitly scoped this turn to inspection; no code edits, no commits. The working tree is exactly what the previous session left it.
- **`.md` placed in the PARENT folder** (next to the docx, outside the git repo), per the user's instruction "file .md mới đặt ở ngoài". The repo has no copy of the spec — recommend committing a copy into `docs/` as the spec of record (open question below).
- **Severity framing for the gap list:** spec marks BẮT BUỘC / NÊN CÓ / CÓ THÌ TỐT. Every BẮT BUỘC item in the table below is a grading condition ("điều kiện cần để được chấm"), so the next session should triage on that axis, not on effort.

## Evidence & Data

**Gap matrix vs spec (BẮT BUỘC items only, from `MoTa_Doan_QLyViecSuDungPCCuaTre.md`):**

| Spec ref | Requirement | Status | Location / proof |
|---|---|---|---|
| §2.3 | Enrollment: 8-char code, 10-min expiry, parent-created | ❌ | hardcode `DEMO2024` at `server/routers/devices.py:145` (also audit #14 backdoor) |
| §2.3 | Idempotency key on offline event sync | ❌ | 0 grep hits for `idempotency` |
| §2.3 | fail-open/fail-closed after N days offline | ❌ | 0 hits; **spec requires the group to pick + defend it in Q&A** |
| F1 | Warnings at 10/5/1 min + 60 s grace | ❌ | `agent/screentime.py` only logs "vượt giới hạn" |
| F1 | Anti clock-tampering (roll back 3h → no gain) | ❌ | 0 hits for `clock/tamper/monotonic` |
| F1 | Weekly schedule 30-min resolution, 7×48 | ⚠️ | schema `schedule: dict` only (`shared/schemas.py:181`, `models.py:145`); agent never enforces (audit #6: no schedule branch in `service.py _apply_policy`) |
| F2 | App control via SHA-256 of executable | ❌ | no `hashlib` in agent/ at all |
| F2 | DNS proxy 127.0.0.1:53, domain + subdomain blocking | ✅ | `agent/dns_proxy.py` (dnslib, ≥95% target not yet measured) |
| F2 | 6-group classifier, default 6–11 policy, table ≥200 items | ❌ | `shared/allowlist.py` = small allowlist only |
| F2 | SafeSearch forced via DNS (forcesafesearch) | ❌ | 0 hits |
| F3 | `PRIVACY.md` field↔purpose↔retention↔who table | ❌ | docs/ has api/architecture/installation/security/usage only |
| F3 | 90-day retention + auto-purge + "delete all my data" button | ❌ | 0 hits |
| F3 | Child-facing "Hôm nay em đã dùng gì" screen | ⚠️ | NT5 endpoints exist (`client.py:225,241`, `local_server.py`) but no child UI rendering them |
| F4 | Policy versioning + HMAC/signature, agent rejects tampered policy | ❌ | 0 hits for `hmac/sign` (only app version strings) |
| F4 | 60 s policy propagation / 5 s urgent command SLA | ⚠️ | WS path exists (`ws_manager.send_lock_now`); no SLA measurement |
| F5 | Argon2id/scrypt (spec) — code uses bcrypt | ⚠️ | `server/auth.py` bcrypt rounds 12; spec names Argon2id or scrypt |
| F5 | Access 15 min + refresh token, device revocation list | ❌ | single 24h JWT (`server/config.py:44`), no refresh/revocation |
| F5 | AES-GCM field encryption, key from env/DPAPI | ❌ | 0 hits |
| F5 | 3 roles parent/child-view/admin | ❌ | `models.py:37` only `parent`/`admin` |
| F5 | Agent cert pinning | ❌ | `agent/client.py` plain requests, no verify/pin |
| F5 | Lock 15 min after 5 failed logins; min 10-char password | ⚠️ | rate_limiter exists; specifics not confirmed |
| Appendix | DoH endpoint detection (5 test endpoints) | ❌ | 0 hits for `DoH/dns-over-https` |
| §1 | Danh mục cấm (no keylogging, no rootkit, no 3rd-party upload) | ✅ | no violations found |
| — | Tests | ⚠️ | 58/60; 2 failures = audit #19 test bugs (`test_local_server_has_block_notifications_endpoint`, `test_tray_app_has_startup_method`) |

**Raw: what the 2 failing tests actually do** (from `server/tests/test_new_features.py:133-146` + seq-2 notes):
- Test constructs `LocalCache(cache_dir=tmp)` — but `LocalCache.__init__` takes `db_path` (`agent/local_cache.py:36-42`). Constructor kwarg mismatch → test errors, not assertion failure.
- `assert hasattr(TrayApp, "_show_startup_notification")` — method actually lives on `InfoWindow` (`agent/tray_ui.py:341-352`) and references `self.icon` which `InfoWindow` doesn't own. Both sides broken.
- Separate drift: `LocalStateProvider.__init__` gained an `on_report_false_block` kwarg (`agent/local_server.py:232`) after the tests were written; test line 142 passes only `cache` + `get_status_func` — works today only because the new kwarg is optional; the error comes from the `LocalCache` kwarg above.
- To fix: correct the `LocalCache` kwarg in the test (and add `cache_dir` alias or constructor overload in `local_cache.py`), move/rename the startup method to `TrayApp` (or fix the test to check `InfoWindow` with a valid `icon` reference).

**Raw: .md structure mapping (docx section → md section; for future drift checks):**
- docx §1 (NT1–NT6 table, 6 rows) → md `## 1.` same table; docx "DANH MỤC CẤM" paragraph → md blockquote list of 4 items.
- docx §2.1 ASCII diagram (~18 lines) → md fenced code block verbatim (keeps docx glitches: `lenh gap`, `+----^----` misalignment).
- docx §2.2 (5-row component table) → md table; §2.3 (5 protocol paragraphs) → md bullet list.
- docx §3 F1/F2 are level/requirement/criterion tables → md tables; F3/F4 are "BẮT BUỘC —" paragraphs → md bullets; F5 is a 2-column table → md table.
- docx appendix (6-group test-dataset table, 6 rows) → md table; final "— Hết —" preserved as a bold line.
- Normalization method that proved 0-missing: `unicodedata.normalize('NFD')` strip-Mn → lowercase → remove non-alphanumeric → collapse whitespace; apply to both the docx paragraph stream and the md full text.

**Raw: git state detail:**
- Branch `vibe-coding-branch`, HEAD `74269fa Upload ver 2`.
- 15 modified files (previous session's audit fixes, uncommitted since ~2026-10-18): `agent/app_controller.py, agent/service.py, server/main.py, server/routers/{auth,devices,events,policies,requests}.py, server/services/{audit_service,report_service}.py, server/static/app.js, server/templates/{base,child_detail,requests}.html, shared/schemas.py`.
- Untracked: `plans/`, `run_verify.sh`, `verify.py`.
- No new commits since `74269fa`; the 15 files remain dirty as of this handoff.

**Carry-over open items from seq-2 handoff (still live):** audit #13 (extra-time grant: permanent vs one-time — needs product decision), #14 (enroll backdoor — needs real `EnrollCode` table, which also satisfies spec §2.3), #15 (WS unauthenticated), #16 (audit router ignores `current_user`), #19 (the 2 test bugs above). Full fix plan: `E:\Tin\Mạng máy tính\Đồ án cuối kì\PLAN_fix_audit_issues_2026-10-17.md`.

## Code Analysis

- `server/db/models.py` — User(role) 1→n Child 1→n Device 1→1 Policy, plus Event, Request, AuditLog. Spec model "1 phụ huynh : n trẻ : m thiết bị" ✓, but `role` column lacks `child-view` (spec F5).
- `agent/service.py` `_apply_policy` — 3 branches only (max_minutes, blocked_apps, blocked_domains); no schedule/bedtime branch (audit #6).
- `agent/local_cache.py` — SQLite in ProgramData; `set_state/get_state` at lines ~193–220, `add_usage_minutes`/`get_usage_today` ~225–242; eviction at cap (~line 177). No idempotency key column.
- `agent/dns_proxy.py` — dnslib UDP server on 127.0.0.1:53; upstream-failure path logs warning (line 187). No DoH detection, no forcesafesearch mapping.
- `server/main.py:245` — `ssl_minimum_version=TLSv1_2` ✓; `ws_manager.connect` accepts any device_id from URL (audit #15).
- `server/routers/devices.py:145` — `if device_code.upper() == "DEMO2024"` backdoor + `int(device_code)` fallback (audit #14; also breaks spec §2.3 enrollment).
- `shared/schemas.py:223` — Pydantic v2 deprecation warning on `help=` kwarg (cosmetic).
- Temp-file gotcha (this machine): Python stdout is cp1252 — always write non-ASCII to UTF-8 files or set `PYTHONIOENCODING=utf-8`.

## Files Changed

### New (outside the repo, in `E:\Tin\Mạng máy tính\Đồ án cuối kì\`)
- `MoTa_Doan_QLyViecSuDungPCCuaTre.md` — full Markdown mirror of the requirements docx; verified lossless against the source.

### Repo (`project-folder/CS10008-Parental_Control_Software/`)
- **Nothing changed this session** (check-only turn). Working tree retains the previous session's 15 modified files (see `git status` above) on `vibe-coding-branch`.

## User Feedback & Preferences

- User communicates in **Vietnamese**; reports/summaries to the user should be in Vietnamese.
- "Ở lượt này chỉ cần kiểm tra thôi" — when the user scopes a turn to check-only, **do not edit or commit** anything; deliver findings and ask what to prioritize.
- Derived docs go **outside the repo** ("file .md mới đặt ở ngoài") — repo hygiene is kept clean; the spec .md deliberately lives at the parent level.
- User wants **verification before trust** ("double check lại file") — re-check work that a previous turn produced; programmatic diff-beats-eyeball.
- User asks for recap/status when work takes a while ("nói ngắn bạn đang làm gì") — keep periodic status lines in Vietnamese.

## Status Matrix (spec requirement → implementation)

Quick-reference tally for the next session (details in Evidence & Data):

| Area | BẮT BUỘC met | BẮT BUỘC open | NÊN CÓ / bonus |
|---|---:|---:|---|
| §2.3 protocol (enroll/heartbeat/WS/offline/expiry) | 1 (heartbeat 60 s) | 4 (code expiry, idempotency, fail-open/closed, 5 s SLA measured) | — |
| F1 screen-time | 3 (daily quota, 30-min-res schedule schema, idle-5-min rule) | 3 (10/5/1 warnings + grace, clock tamper, weekend split not verified) | group budgets (NÊN CÓ) |
| F2 filtering | 1 (DNS proxy 127.0.0.1:53) | 4 (SHA-256, 6-group ≥200 table, SafeSearch, 95% block rate unmeasured) | — |
| F3 transparency | 1 (event schema 7 fields) | 4 (90-day purge, PRIVACY.md, child screen UI, delete-all button) | — |
| F4 agent+remote config | 3 (1:n:m model, versioned policy field, audit log) | 2 (HMAC/integrity, 60 s/5 s SLA measured) | — |
| F5 security | 1 (TLS 1.2 server-side) | 7 (Argon2→bcrypt gap, refresh token, AES-GCM, 3rd role, cert pinning, lockout specifics, device revocation) | TOTP (bonus) |
| §1 principles | all 6 ✓ (NT1–NT6 present; danh mục cấm honored) | 0 | — |

Totals: **10 BẮT BUỘC met, ~25 BẮT BUỘC open** (counting sub-requirements; the gap matrix above lists them individually).

## Existing Test Coverage Map

| Suite | Scope | Notes |
|---|---|---|
| `server/tests/test_new_features.py` | NT5 endpoints, block-notifications, local server | 2 failing tests (audit #19) |
| `server/tests/test_devices.py` | enroll/heartbeat happy path | uses `DEMO2024` code — must be updated when `EnrollCode` table lands (#14) |
| `agent/tests/test_allowlist.py` | allowlist matching | covers `shared/allowlist.py`, not the (missing) 6-group classifier |
| `agent/tests/test_dns_proxy.py` | DNS proxy query handling | dnslib-based; no DoH or forcesafesearch cases yet |
| `agent/tests/test_local_cache.py` | cache eviction/state | kwarg is `db_path`, not `cache_dir` (source of one test failure) |

No test exists for: clock-tamper, app SHA-256, policy HMAC verification, retention purge, cert pinning, 7×48 schedule enforcement. These are the spec's BẮT BUỘC acceptance criteria — tests should be written alongside each implementation.

## Where We're Going

1. **Decide triage order** with the user: (a) close the carry-over audit items #13–#16/#19, or (b) start spec-gap implementation, or (c) both. Suggested sequence: #19 (2 test bugs, cheap, makes suite green) → #14 EnrollCode table (satisfies both audit #14 and spec §2.3) → spec BẮT BUỘC items in risk order: clock-tamper, SHA-256 app verify, HMAC policy signing, 90-day retention + purge, `child-view` role, cert pinning → NÊN CÓ items.
2. **Answer the two spec-mandated product decisions** so they can be defended in the Q&A: fail-open vs fail-closed after N offline days; extra-time grant semantics (audit #13).
3. **Draft `PRIVACY.md`** (spec F3 requires the field↔purpose↔retention↔who table) — one sitting.
4. **Build the ≥200-item, 6-group domain classification table** with the spec's test-dataset rules (public-safe domains only; adult content strictly forbidden, else point deduction).
5. Commit the pending working-tree changes (15 files, uncommitted for 9 days) to get a clean base before new feature work.

## Risks & Blockers

- **No commit for 9 days** on top of `Upload ver 2` — the working tree mixes previous-session fixes; a bad `git status` could lose them. Commit (or stash-label) before more edits.
- Spec grading = "điều kiện cần để được chấm" for BẮT BUỘC items; currently ~15 BẮT BUỘC items are unmet. Deadline-driven priority, not polish-driven.
- Windows-only components (service, tray, named pipe, netsh DNS) cannot be fully verified from this dev box without a child/parent machine pair; keep verification to unit tests + manual DNS/HTTP checks.

## Open Questions

1. Implement in this chain or resume `cs10008-parental-features-v2`? (Suggestion: one chain "spec-gap-implementation" that references both.)
2. Should the spec be committed into the repo as `docs/spec.md` so the repo is self-contained?
3. Product decisions needed from the user: fail-open vs fail-closed (spec-mandated), audit #13 grant semantics, min-login-lock specifics.
4. Where does the ≥200-item classification table live: `shared/` data file vs docs? Spec says "nộp kèm" (submit alongside) — likely a docs deliverable + runtime copy.

## Quick Start for Next Session

```bash
cd "E:/Tin/Mạng máy tính/Đồ án cuối kì"
# Spec of record:
#   MoTa_Doan_QLyViecSuDungPCCuaTre.md          (read first — 153 lines, all requirements)
# Fix plan from previous audit:
#   PLAN_fix_audit_issues_2026-10-17.md
# Repo:
cd project-folder/CS10008-Parental_Control_Software
git status -s            # expect the 15 modified files + untracked plans/ run_verify.sh verify.py
git log --oneline -3     # expect 74269fa "Upload ver 2"

# Verify test baseline (expect 58 passed, 2 failed — the known #19 test bugs):
conda activate computer_network
python -m pytest -q server/tests agent/tests

# Re-verify .md ↔ .docx drift (aggressive normalization; expect MISSING COUNT: 0):
PYTHONIOENCODING=utf-8 python - <<'EOF'
# (same zipfile/ElementTree extraction as this session; compare NFD-stripped
#  lowercased, punctuation-stripped paragraph stream of the docx against the md)
EOF

# Next action: ask user for triage order (audit carry-overs vs spec gaps),
# then commit the dirty tree so new work has a clean base.
```

## Session Closed
**Closed at:** 2026-10-27 (no commit — user chose "close without commit")
**Commit:** none — working tree still carries the 15 uncommitted files from the previous session plus this session's handoff file
**Session status:** Handed off to next session
