# Handoff seq 2 — Spec-gap implementation: closed audit #19 (tests green), ~90% through #14 EnrollCode

**Date:** 2026-10-27
**Status:** IN PROGRESS (#14 written, NOT yet verified green)
**Bead(s):** none (beads/bd not installed on this machine — do not plan around it)
**Epic:** none
**Chain:** `cs10008-spec-compliance` seq `2`
**Parent:** `HANDOFF_spec-compliance-audit_2026-10-27.md` (seq 1)
**Prior chain:** `HANDOFF_spec-compliance-audit_2026-10-27.md` > this

---

## Stale References

The parent handoff (seq 1) flagged these identifiers as "open gaps". This session
removed or relocated most of them — re-check against the current code before
citing them, don't trust the parent's line numbers:

- `DEMO2024` — **removed** from `server/routers/devices.py` (was line 145). Grep
  returns 0 hits in code/docs now (only `plans/handoffs/*` mention it historically).
- `int(device_code)` numeric-child fallback — **removed** from `enroll_device`.
- `LocalCache(cache_dir=…)` — was a test-side bug; the kwarg is `db_path`
  (`agent/local_cache.py:36`). Fixed in the test.
- `TrayApp._show_startup_notification` — parent said this method lived on
  `InfoWindow` (broken, referenced a `self.icon` it didn't own). It has now been
  **moved to `TrayApp`** (`agent/tray_ui.py`), where `self.icon` exists.

These reflect deliberate changes made this session; they are not accidental drift.

## Related Handoffs

- `HANDOFF_cs10008_parental-features-v2_2025-01-19.md` — seq 1, chain
  `cs10008-parental-features-v2`, separate work stream.
- `HANDOFF_cs10008_parental-features-v2_audit-fixes_2026-10-18.md` — seq 2 of that
  chain; its open items #13/#14/#15/#16/#19 are the source of this session's work.
  **#19 closed here; #14 closed (pending test-green); #15/#16/#13 still open.**
- `HANDOFF_cs10008_parental-features-v2_login-500-dashboard-bug_2026-10-18.md` —
  the TemplateResponse 500 bug, fixed in the seq-2 session and committed here as
  part of `ae572b0`.

## Since Last Handoff

Parent seq 1 was check-only and ended with a triage plan; this session executed
the first two steps of it:

- Parent suggested: `#19 (2 test bugs, cheap, green suite) → #14 EnrollCode →
  spec BẮT BUỘC in risk order → commit the dirty tree first`.
- What actually happened: committed the dirty tree **first** (`ae572b0`), then
  fixed #19 (`8d11ba0`), then started #14. Trajectory is on the parent's path.
- Open question "fail-open vs fail-closed after N offline days" — **still
  unanswered.** It deliberately blocks part of #14/§2.3 (the
  `Device.expires_at` + offline-mode plumbing). I added that column mid-session
  and **reverted it** to keep #14 scoped to the enroll-code table only. Do not
  re-add it until the user answers that decision.
- Open question "resume this chain vs features-v2" — I stayed in
  `cs10008-spec-compliance` (seq 2). If #15/#16/#13 get implemented, they belong
  here too; keep one chain.
- Two spec-mandated product decisions (fail-open/closed; #13 extra-time grant
  semantics) remain with the user — I did not assume either.

## The Goal

A 3-person, 7-week coursework deliverable (Windows agent + FastAPI server + parent
dashboard) that satisfies every **BẮT BUỘC** requirement in the spec
(`MoTa_Doan_QLyViecSuDungPCCuaTre.md`, 153 lines, in the parent folder). Grading
is "sản phẩm + báo cáo + vấn đáp cá nhân". Immediate objective this session:
close the cheap audit carry-over bugs to get the suite green, then implement
spec §2.3 enrollment correctly (real 8-char, 10-minute, parent-created, single-use
`EnrollCode`) which simultaneously fixes security audit #14 (the `DEMO2024`
backdoor). End state at handoff: suite green at 60/60, #14 code complete but
needing one test-isolation fix to verify.

## Where We Are

- **Git:** branch `vibe-coding-branch`. This session added 2 commits on top of
  `74269fa Upload ver 2`:
  - `ae572b0` "Fix audit issues A-D + add verify scripts and plans" — committed
    the 15 files the previous session left dirty + untracked `plans/`,
    `run_verify.sh`, `verify.py`.
  - `8d11ba0` "Fix audit #19: 2 failing test bugs (kwarg + wrong class)" —
    moved `_show_startup_notification` to `TrayApp`, fixed `LocalCache` kwarg in
    the test. **Suite went 58/2 → 60/0.**
- **Uncommitted (13 files, #14 in progress):** `server/db/models.py`
  (+`EnrollCode` table), `server/routers/devices.py` (new
  `/enroll-codes` POST/GET + rewritten `enroll_device`), `server/db/init_db.py`
  (seed a random 8-char code), `server/tests/test_devices.py` (+5 new/updated
  tests), `server/tests/conftest.py` (+`_reset_rate_limiter` autouse fixture —
  **the piece that needs verification**), `server/templates/child_detail.html`
  (Tạo mã mới button), `server/templates/dashboard.html`, `agent/enroll.py`,
  `agent/main.py`, `scripts/run_agent_dev.bat`, `README.md`, `docs/api.md`,
  `docs/installation.md`.
- **Test status at handoff:** `python -m pytest -q server/tests agent/tests`
  → **4 failed, 60 passed.** All 4 failures are the new #14 enroll tests
  returning **429 Too Many Requests** — the `slowapi` `Limiter` uses a
  process-global `memory://` storage keyed by client IP `"testclient"`, so
  multiple `/enroll` calls across tests accumulate against the `3/hour` enroll
  limit. The `_reset_rate_limiter` autouse fixture (conftest.py:16-29) is written
  but **not yet confirmed to actually reset the counter** — verification was
  interrupted.
- **`DEMO2024` fully purged** from code, agent, scripts, and docs (grep: 0
  hits outside `plans/handoffs/`).
- `bd`/beads still not installed.
- Spec `.md` still lives in the parent folder (`E:\Tin\Mạng máy
  tính\Đồ án cuối kì\MoTa_Doan_QLyViecSuDungPCCuaTre.md`); repo `docs/` has no
  copy. Unresolved question from seq 1: commit a copy as `docs/spec.md`?

## What We Tried (Chronological)

1. **Onboard from the seq-1 handoff.** Read `HANDOFF_spec-compliance-audit` +
   spec `.md` + `PLAN_fix_audit_issues_2026-10-17.md`; confirmed `git status`
   matched the handoff's "15 dirty files". Ran baseline `pytest` → confirmed
   **58 passed / 2 failed** before touching anything.
2. **Commit the dirty tree first (`ae572b0`)** so new feature work had a clean
   base (a Risk in seq 1: 9 days uncommitted). Verified the diff content
   (TemplateResponse new-signature, navbar token, XSS escapes) before writing the
   commit message.
3. **Fixed #19 (`8d11ba0`).**
   - `agent/tray_ui.py`: deleted the broken
     `_show_startup_notification` from `InfoWindow` (it referenced
     `self.icon`, which `InfoWindow` does not own) and re-added the identical
     method on `TrayApp` (`self.icon` is set in `TrayApp.__init__`/`start`).
     No call sites broke.
   - `server/tests/test_new_features.py:141`: `LocalCache(cache_dir=tmp)` →
     `LocalCache(db_path=Path(tmp) / "test.db")` (added `from pathlib import
     Path` local import). The `hasattr(TrayApp, "_show_startup_notification")`
     assertion now passes because the method moved.
   - Re-ran the 2 tests (3 passed) then the full suite → **60/0 green.**
4. **Started #14 — EnrollCode table + enroll flow rewrite.**
   - Added `EnrollCode` model (`server/db/models.py`): 8-char `code` (unique),
     `parent_id`, `child_id`, `created_at`, `expires_at`, `used_at`; `is_consumed`
     / `is_expired` properties.
   - Rewrote `enroll_device` in `server/routers/devices.py`: look up
     `EnrollCode.code == device_code.upper()` where `used_at IS NULL` and
     `expires_at > now`; 404 otherwise; consume the code (`used_at = now`)
     before creating the device to prevent two parallel machines using one code.
     Removed the `DEMO2024` and `int(child_id)` backdoors.
   - Added two parent endpoints `POST /enroll-codes?child_id=N` and
     `GET /enroll-codes?child_id=N` with ownership check (admin bypass, else
     `child.parent_id == current_user.id`, else 403 — the IDOR defense the
     spec F5 asks for).
   - `_generate_enroll_code()`: 8 chars from `ABCDEFGHJKMNPQRSTUVWXYZ23456789`
     (excludes I/L/O/0/1 for readability), via `secrets.choice`.
5. **Added a `Device.expires_at` column mid-session, then reverted it.** It
   belongs to the fail-open/closed decision (still an open question), so leaving
   it in would ship un-decided behavior. Reverted to keep #14 scoped.
6. **Wrote #14 tests** in `server/tests/test_devices.py`:
   `test_enroll_with_valid_code`, `test_enroll_code_single_use`,
   `test_enroll_code_expired`, `test_enroll_invalid_code`
   (renamed from the demo-code test), `test_create_enroll_code_endpoint`,
   `test_create_enroll_code_forbidden_for_other_parent`. `_create_full_setup`
   now seeds an `EnrollCode(code="TESTCODE", …, expires_at=+10min)` and returns
   it as `info["enroll_code"]`.
7. **Ran the suite → 4 new tests failed with 429.** Diagnosed as the global
   `memory://` rate-limiter storage accumulating across tests (`RATE_LIMIT_ENROLL
   = "3/hour"`, keyed by `"testclient"`).
8. **Wrote `_reset_rate_limiter` autouse fixture in `server/tests/conftest.py`**
   that reassigns `limiter._storage = MemoryStorage()` before each test. This is
   the un-verified piece: I confirmed the live storage object's type is
   `limits.storage.memory.MemoryStorage` (a successful inspection), but the
   user rejected the follow-up `from limits.storage import MemoryStorage`
   import-path check and invoked /handoff. So whether that import path resolves
   at the package level is **unconfirmed**.

## Key Decisions

- **Commit the dirty tree before feature work.** Rejected alternative: pile #14
  changes onto the 15-file dirty tree. Rationale: seq 1 flagged the 9-day-uncommitted
  tree as a loss risk; a clean base makes #14's diff reviewable.
- **Keep #14 scoped to the enroll-code table; deferred `Device.expires_at`.**
  Rejected alternative: implement §2.3 "policy expiry after N days offline" in
  the same commit. Rationale: that requires the user's fail-open/closed decision,
  which is still open. Shipping a default would be an assumption the user has not
  made.
- **Fix #19 by moving the method to `TrayApp` (option 1 in the fix plan)**, not by
  changing the test to inspect `InfoWindow`. Rationale: `TrayApp` actually owns
  `self.icon`, so the method is semantically correct there; the test's intent
  ("TrayApp has a startup notification method") is preserved.
- **New tests assert the ownership/IDOR behavior** (403 for a second parent who
  does not own the child), matching spec F5 "ba vai trò + kiểm tra quyền sở hữu
  ở tầng truy vấn để chống IDOR".
- **Purge `DEMO2024` everywhere, including agent help text, `README`,
  `docs/api.md`, `docs/installation.md`, `scripts/run_agent_dev.bat`**, so no
  doc re-exposes the backdoor.
- **Rate-limit test isolation via an autouse conftest fixture**, not by removing
  the `@limiter.limit` decorators or by mutating shared constants. Rationale:
  keeps production rate-limiting intact and the fix localized to the test
  harness. (Import path for the reset still needs a one-line verification.)

## Evidence & Data

**Commits this session (newest first):**

| Hash | Summary | Effect on suite |
|---|---|---|
| `8d11ba0` | Fix audit #19 (move method to TrayApp; LocalCache kwarg) | 58/2 → **60/0** |
| `ae572b0` | Commit previous session's 15 dirty audit-fix files + `plans/`, `verify.py`, `run_verify.sh` | baseline 58/2 |

**Test trajectory:**

| Point | Command | Result |
|---|---|---|
| Pre-session baseline | `pytest server/tests agent/tests` | 58 passed, 2 failed |
| After #19 (`8d11ba0`) | same | **60 passed, 0 failed** |
| After #14 code+tests (uncommitted) | same | **4 failed, 60 passed** |

**The 4 currently-failing tests** (all `server/tests/test_devices.py`):
`test_enroll_code_expired`, `test_enroll_invalid_code`,
`test_create_enroll_code_endpoint`,
`test_create_enroll_code_forbidden_for_other_parent` — each asserts `404`/`200`
but gets **`429`**. Root cause is the limiter, not the #14 logic: the two
earlier tests in file order (`test_enroll_with_valid_code`,
`test_enroll_code_single_use`) consume the `3/hour` enroll budget, so the
later ones in the same process trip it.

**Rate limiter internals (confirmed by inspection this session):**
- `server/rate_limiter.py`: `limiter = Limiter(key_func=get_remote_address_key,
  default_limits=["100/minute"], storage_uri="memory://", …)`.
- `RATE_LIMIT_ENROLL = "3/hour"`; key is the client IP, which is `"testclient"`
  under FastAPI's `TestClient`.
- Live storage object type: `limits.storage.memory.MemoryStorage` (limits 5.8.0).
- `limiter._storage` is a private attribute; reassigning it is the intended
  reset hook.

**Gap-matrix deltas vs seq 1 (BẮT BUỘC only):**

| Spec ref | Was (seq 1) | Now |
|---|---|---|
| §2.3 enrollment (8-char, 10-min, parent-created) | ❌ `DEMO2024` | **✅ implemented** (test-green pending) |
| Security audit #19 (2 test bugs) | ⚠️ 2 failing | **✅ fixed** |
| Security audit #14 (enroll backdoor) | ⚠️ open | **✅ closed** by the EnrollCode table |
| §2.3 offline-policy expiry (fail-open/closed) | ❌ | still ❌ (needs product decision) |
| §2.3 idempotency key | ❌ | still ❌ (not started) |

**Uncommitted #14 diff stat** (from `git diff --stat`): 13 files, +390 / -41.
Largest: `server/routers/devices.py` (+138 net), `server/tests/test_devices.py`
(+135), `server/db/models.py` (+40), `server/templates/child_detail.html` (+25).

## Code Analysis

- `server/db/models.py` — `class EnrollCode(Base)`: `code` String(8) unique +
  index, `parent_id`/`child_id` FKs (CASCADE), `created_at`, `expires_at`,
  `used_at` (nullable). `is_consumed` = `used_at is not None`; `is_expired` =
  `utcnow() > expires_at`.
- `server/routers/devices.py` — `ENROLL_CODE_LENGTH = 8`,
  `ENROLL_CODE_TTL_MINUTES = 10`, `_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"`
  (24 chars, no I/L/O/0/1). `_generate_enroll_code()` = `"".join(secrets.choice
  for 8)`. `create_enroll_code` stamps `expires_at = now + 10min`;
  `enroll_device` filters `EnrollCode.code == device_code.upper()` AND
  `used_at.is_(None)` AND `expires_at > now`.
- `agent/tray_ui.py` — `TrayApp.icon: Optional[pystray.Icon]` set in
  `__init__` (None) and in `start()`; `_show_startup_notification` now on
  `TrayApp`, guards `if HAS_PYSTRAY and self.icon`.
- `agent/local_cache.py:36` — `LocalCache.__init__(self, db_path: Optional[Path]
  = None)`; default `DB_PATH = PROJECT_ROOT / AGENT_LOCAL_DB`.
- `server/tests/conftest.py` — `temp_db` yields `(TestingSession, engine)`;
  `client` overrides `get_db` and clears `dependency_overrides` after. New
  autouse `_reset_rate_limiter` runs before every test.
- **Limits 5.8 storage reset:** `limiter._storage` is the hook; the reset needs
  `from limits.storage import MemoryStorage` (package re-export) OR the
  confirmed `from limits.storage.memory import MemoryStorage`. One-line check
  pending.

## Files Changed

### Source code (uncommitted, #14)
- `server/db/models.py` — added `EnrollCode` model.
- `server/routers/devices.py` — import `EnrollCode` + `timedelta`; added
  `_generate_enroll_code`, `create_enroll_code`, `list_enroll_codes`; rewrote
  `enroll_device` to use the table; removed `DEMO2024`/`int()` backdoors.
- `server/db/init_db.py` — seed a random 8-char demo code instead of `DEMO2024`.
- `agent/enroll.py`, `agent/main.py`, `scripts/run_agent_dev.bat`, `README.md`,
  `docs/api.md`, `docs/installation.md` — removed `DEMO2024` references; updated
  enroll instructions to "create code on dashboard".

### Templates (uncommitted, #14)
- `server/templates/child_detail.html` — "Tạo mã mới" card + JS fetch to
  `/api/devices/enroll-codes?child_id=…` (reuses existing `token`/`childId`),
  prints code + local expiry time.
- `server/templates/dashboard.html` — empty-state text no longer hardcodes a
  demo code.

### Tests (uncommitted, #14)
- `server/tests/test_devices.py` — `_create_full_setup` seeds an
  `EnrollCode`; replaced `test_enroll_with_demo_code` →
  `test_enroll_with_valid_code`; added `test_enroll_code_single_use`,
  `test_enroll_code_expired`, `test_create_enroll_code_endpoint`,
  `test_create_enroll_code_forbidden_for_other_parent`.
- `server/tests/conftest.py` — **added `_reset_rate_limiter` autouse fixture
  (unverified).**

### Committed this session
- `agent/tray_ui.py` + `server/tests/test_new_features.py` (`8d11ba0`, #19).
- 15 prior-session audit files + `plans/`, `verify.py`, `run_verify.sh`
  (`ae572b0`).

## User Feedback & Preferences

- User communicates in **Vietnamese**; status lines and this handoff's user-facing
  report should stay in Vietnamese. (Handoff file itself stays in English per
  chain convention — parent seq 1 is English.)
- **"bắt đầu thực hiện"** (start executing) — when the user says go, execute the
  agreed sequence without re-asking each step; only stop for genuine
  product decisions.
- User **interrupted a Bash call** to run /handoff — that is a signal to
  preserve state and stop, not to retry the command. The rejected command was a
  non-destructive import-path check; it simply wasn't run yet.
- Carried from parent: check-only turns mean no edits; derived docs go outside
  the repo; verify-before-trust; keep periodic Vietnamese status lines.

## Where We're Going

1. **Verify the rate-limiter reset (the blocker).** Confirm the working import:
   `from limits.storage.memory import MemoryStorage` (confirmed type) vs
   `from limits.storage import MemoryStorage` (unconfirmed). Update
   `conftest.py` `_reset_rate_limiter` to the correct one; if neither resolves,
   fall back to `limiter._enabled = False` in the fixture or a per-test
   `monkeypatch` of `RATE_LIMIT_ENROLL`. Then re-run
   `pytest -q server/tests agent/tests` → expect **64 passed, 0 failed**.
2. **Commit #14** once green: `EnrollCode` table + enroll rewrite + tests + UI +
   docs (one commit, message noting it closes security audit #14 and satisfies
   spec §2.3).
3. **Ask the user the two blocking product decisions** before further §2.3 work:
   (a) fail-open vs fail-closed after N days offline, (b) audit #13 extra-time
   grant semantics (one-time-until-midnight vs permanent).
4. **Implement remaining security audit carry-overs** #15 (WS unauthenticated —
   add `?token=` + `get_device_by_token`) and #16 (`/api/audit` ignores
   `current_user`) — both in the seq-1 fix plan `Group B`.
5. **Spec BẮT BUỘC in risk order** (seq 1's list): clock-tamper (F1), SHA-256
   app verify (F2), policy HMAC/signature (F4), 90-day retention + purge (F3),
   `child-view` role (F5), cert pinning (F5). Draft `PRIVACY.md` (F3) and the
   ≥200-item / 6-group domain table (F2) as separate sittings.

## Risks & Blockers

- **#14 is not verified green.** 4 tests currently 429. Do not commit #14 until
  the conftest reset is confirmed and the suite is 64/0.
- **Rate-limit global state** is a latent flakiness trap for the whole suite, not
  just #14: any future test that calls a rate-limited endpoint repeatedly will
  hit the same accumulation. The autouse reset is the durable fix.
- **Two product decisions are open** and block §2.3 expiry + audit #13. Don't
  assume either.
- Windows-only agent components (service, tray, named pipe, netsh DNS) cannot
  be fully exercised on this dev box — keep verification to unit tests + manual
  DNS/HTTP checks.
- `DEMO2024`-based `test_devices.py` old assertions were replaced; ensure no
  other test still enrolls via the removed path (grep showed none, but re-verify
  after the reset fix).

## Open Questions

1. **fail-open vs fail-closed** after N days offline (spec-mandated; user to
   choose + defend in Q&A).
2. **Audit #13 grant semantics:** one-time-until-midnight vs permanent bump.
3. **`child-view` third role** — spec F5 requires three roles; should it be added
   in this chain or deferred?
4. **Should the spec be committed as `docs/spec.md`** so the repo is self-contained
   (seq 1 open question, still open)?
5. **Where does the ≥200-item / 6-group table live** — `shared/` data file vs
   docs deliverable (spec says "nộp kèm")?
6. **Limits 5.8 import path** for the storage reset — one-line confirmation
   pending (see Where We're Going #1).

## Quick Start for Next Session

```bash
cd "E:/Tin/Mạng máy tính/Đồ án cuối kì/project-folder/CS10008-Parental_Control_Software"

# 1. Verify the rate-limiter reset import (the blocker):
python -c "from limits.storage.memory import MemoryStorage; print('ok')"
#    If that fails, try: python -c "from limits.storage import MemoryStorage; print('ok2')"
#    Edit server/tests/conftest.py _reset_rate_limiter to the import that works;
#    if neither, set limiter._enabled = False in the fixture instead.

# 2. Re-run the suite (expect 64 passed, 0 failed once #14 tests stop 429-ing):
python -m pytest -q server/tests agent/tests

# 3. When green, commit #14:
git add -A
git commit -m "Add EnrollCode table + parent /enroll-codes endpoints; drop DEMO2024 backdoor (audit #14, spec §2.3)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"

# 4. Key files to read first:
#    server/db/models.py        (EnrollCode)
#    server/routers/devices.py  (enroll_device + /enroll-codes)
#    server/tests/test_devices.py + conftest.py  (#14 tests + reset fixture)

# 5. Parent handoff (spec + gap matrix + full §2.3/F5 details):
#    plans/handoffs/HANDOFF_spec-compliance-audit_2026-10-27.md
# 6. Prior audit fix plan (Group B = #14/#15/#16):
#    "E:/Tin/Mạng máy tính/Đồ án cuối kì/PLAN_fix_audit_issues_2026-10-17.md"

# Next action: confirm the limits import, get the suite to 64/0, commit #14,
# then ask the user the two blocking product decisions (fail-open/closed, #13).
```

## Session Closed
**Closed at:** 2026-10-27 (no commit — user chose "close without commit")
**Status at handoff:** IN PROGRESS — #14 code complete; 4 tests blocked on the
rate-limiter reset verification (suite expected 64/0 once unblocked, currently
4 failed / 60 passed). Two commits landed this session (`ae572b0`, `8d11ba0`);
13 #14 files remain **uncommitted**, plus this handoff file.
**Commit:** none — uncommitted tree carries the 13 #14 files.
**Session status:** Handed off to seq 3. Do NOT commit the unverified
`conftest.py` reset until the suite is green.
