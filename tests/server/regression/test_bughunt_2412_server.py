"""Hồi quy đợt dò lỗi lần 3 (Z1–Z17, sửa 24/12/2026), phần server."""

from datetime import datetime, timedelta

import pytest

from tests.server.regression.test_bugfix_regressions import _login
from tests.server.test_f5_security import _mk_user

PASSWORD = "matkhau-dai-123"


class Family:
    """Bố mẹ 'pa', một con, một máy đã ghép."""

    def __init__(self, client, session):
        self.client, self.session = client, session
        _mk_user(session, "pa")
        self.h = _login(client, "pa")
        self.child = client.post(
            "/api/children", json={"name": "Bin", "birth_year": 2017}, headers=self.h
        ).json()["id"]
        self.device, self.dh = self.pair("a")

    def pair(self, fingerprint):
        code = self.client.post(f"/api/devices/enroll-codes?child_id={self.child}", headers=self.h).json()[
            "code"
        ]
        body = {"device_code": code, "hostname": "PC", "os_version": "W", "fingerprint": fingerprint * 64}
        d = self.client.post("/api/devices/enroll", json=body).json()
        return d["device_id"], {"Authorization": "Bearer " + d["access_token"]}

    def put(self, **body):
        return self.client.put(f"/api/policies/{self.device}", json=body, headers=self.h)

    def policy(self):
        return self.client.get(f"/api/devices/{self.device}/policy", headers=self.h).json()

    def beat(self, **body):
        return self.client.post("/api/devices/heartbeat", json=body, headers=self.dh).json()

    def ask(self, kind, context=None, **kw):
        body = {"request_type": kind, "reason": "con xin", "context": context, **kw}
        return self.client.post("/api/requests", json=body, headers=self.dh).json()["id"]

    def answer(self, rid, approved=True, **kw):
        body = {"approved": approved, "response_message": "ok", **kw}
        return self.client.post(f"/api/requests/{rid}/respond", json=body, headers=self.h)


@pytest.fixture
def fam(client, temp_db):
    return Family(client, temp_db[0])


# ---------- Z1 ----------
def test_z1_future_day_is_not_recorded(fam):
    from server.db.models import DailyUsage

    today = datetime.now().date()
    for days, minutes in ((400, 55), (2, 44), (0, 33)):
        fam.beat(usage_minutes_today=minutes, usage_date=(today + timedelta(days=days)).isoformat())
    s = fam.session()
    assert [(r.date, r.minutes) for r in s.query(DailyUsage).all()] == [(today.isoformat(), 33)]
    s.close()


# ---------- Z3 ----------
def test_z3_approved_minutes_reach_the_agent_as_a_command(fam):
    rid = fam.ask("extra_time", extra_minutes=30)
    assert fam.answer(rid, grant_minutes=30).status_code == 200
    r = fam.beat()
    cmds = [(c["action"], c["minutes"], c["via_request"]) for c in r["commands"]]
    assert cmds == [("add_time", 30, rid)]
    assert fam.policy()["granted_minutes_today"] == 30  # không cộng hai lần


def test_z3_no_command_when_only_one_app_or_rejected(fam):
    fam.answer(fam.ask("extra_time", {"app": "steam"}, extra_minutes=30), grant_minutes=30)
    fam.answer(fam.ask("extra_time", extra_minutes=30), approved=False)
    assert fam.beat()["commands"] == []


# ---------- Z4 ----------
def test_z4_app_named_like_a_website_survives_saving_twice(fam):
    from agent.app_controller import _norm

    p = fam.put(blocked_apps=["Battle.net.exe", "Steam.exe"], app_budgets={"paint.net.exe": 30}).json()
    assert p["blocked_apps"] == ["battle.net.exe", "steam"] and p["app_budgets"] == {"paint.net.exe": 30}
    assert _norm(p["blocked_apps"][0]) == _norm("Battle.net.exe")  # agent vẫn khớp tiến trình
    again = fam.put(blocked_apps=p["blocked_apps"], app_budgets=p["app_budgets"], bedtime_start="20:00")
    assert again.status_code == 200 and again.json()["blocked_apps"] == p["blocked_apps"]
    assert fam.put(blocked_apps=["youtube.com"]).status_code == 400  # gõ nhầm tên miền vẫn được nhắc


def test_z4_rules_saved_by_the_old_version_can_be_saved_again(fam):
    from server.db.models import Policy

    s = fam.session()
    pol = s.query(Policy).filter(Policy.device_id == fam.device).one()
    pol.blocked_apps, pol.app_budgets = ["battle.net"], {"paint.net": 30}
    s.commit()
    s.close()
    p = fam.policy()
    r = fam.put(blocked_apps=p["blocked_apps"], app_budgets=p["app_budgets"])
    assert r.status_code == 200 and r.json()["blocked_apps"] == ["battle.net.exe"]


def test_z4_false_block_report_can_be_approved(fam):
    fam.put(blocked_apps=["battle.net.exe"])
    r = fam.answer(fam.ask("report_false_block", {"app": "battle.net", "reason": "trong danh sách"}))
    assert r.status_code == 200
    assert fam.policy()["blocked_apps"] == [] and "battle.net.exe" in fam.policy()["allowed_apps"]


# ---------- Z7 ----------
HASHED = "Ứng dụng 'baitap' bị chặn (nhận diện theo mã băm tệp, dù đã đổi tên)"


def test_z7_renamed_app_blocked_by_hash_warns_the_parent(fam):
    fam.put(blocked_app_hashes={"game cua Bin": "b" * 64})
    r = fam.answer(fam.ask("report_false_block", {"app": "baitap", "reason": HASHED})).json()
    assert "mã băm" in r["warning"] and "game cua Bin" in r["warning"]
    assert "đã cho phép" not in r["message"]
    assert fam.policy()["blocked_app_hashes"] and fam.policy()["allowed_apps"] == []


def test_z7_same_name_is_still_opened(fam):
    fam.put(blocked_app_hashes={"baitap": "b" * 64})
    r = fam.answer(fam.ask("report_false_block", {"app": "baitap", "reason": HASHED})).json()
    assert "warning" not in r and fam.policy()["blocked_app_hashes"] == {}


# ---------- Z8 ----------
def _requests(fam, status):
    return fam.client.get(f"/api/requests?status={status}", headers=fam.h).json()["items"]


def test_z8_removing_a_device_closes_its_waiting_requests(fam):
    rid = fam.ask("extra_time", extra_minutes=15)
    fam.client.delete(f"/api/devices/{fam.device}", headers=fam.h).raise_for_status()
    assert _requests(fam, "pending") == []
    (old,) = _requests(fam, "expired")  # NT3: yêu cầu vẫn được giữ, có câu trả lời
    assert old["id"] == rid and "Máy đã gỡ" in old["parent_response"]
    r = fam.answer(rid, grant_minutes=15)
    assert r.status_code == 400 and "đã được gỡ" in r.json()["detail"]


def test_z8_task_waiting_for_approval_goes_back_to_open(fam):
    t = fam.client.post(
        f"/api/children/{fam.child}/tasks", json={"title": "Dọn phòng", "reward_minutes": 20}, headers=fam.h
    ).json()
    fam.ask("task_done", {"task_id": t["id"]})
    other, other_h = fam.pair("c")
    fam.client.delete(f"/api/devices/{fam.device}", headers=fam.h).raise_for_status()
    tasks = fam.client.post("/api/devices/heartbeat", json={}, headers=other_h).json()["tasks"]
    assert [(x["id"], x["status"]) for x in tasks] == [(t["id"], "open")]


def test_z8_other_devices_keep_their_requests(fam):
    fam.pair("c")
    other, _ = fam.pair("d")
    rid = fam.ask("extra_time", extra_minutes=15)
    fam.client.delete(f"/api/devices/{other}", headers=fam.h).raise_for_status()
    assert [r["id"] for r in _requests(fam, "pending")] == [rid]


# ---------- Z9 ----------
def _try(client, name, password=PASSWORD):
    return client.post("/api/auth/login", data={"username": name, "password": password}).status_code


def test_z9_spaces_around_the_name_are_ignored(client, temp_db):
    _mk_user(temp_db[0], "bome")
    assert [_try(client, n) for n in ("bome", "bome ", " bome")] == [200] * 3
    assert _try(client, "Bome") == 401  # vẫn phân biệt hoa thường


def test_z9_spaces_do_not_dodge_the_lockout(client, temp_db):
    """F5: sai 5 lần thì khóa, dù mỗi lần gõ thêm số dấu cách khác nhau."""
    from server.db.models import User

    _mk_user(temp_db[0], "bome")
    for i in range(5):
        assert _try(client, "bome" + " " * i, "sai") == 401
    s = temp_db[0]()
    assert s.query(User).filter(User.username == "bome").one().locked_until > datetime.utcnow()
    s.close()


def test_z9_phone_keyboard_does_not_capitalise_the_name(client, temp_db):
    for page in ("/login", "/register"):
        assert 'autocapitalize="none"' in client.get(page).text


# ---------- Z10 ----------
@pytest.mark.parametrize(
    "typed",
    [r"C:\Games\Roblox\RobloxPlayerBeta.exe", r'"C:\Games\Roblox\RobloxPlayerBeta.exe"', "robloxplayerbeta"],
)
def test_z10_only_the_file_name_of_a_path_is_kept(fam, typed):
    p = fam.put(blocked_apps=[typed], app_budgets={typed: 30}).json()
    assert p["blocked_apps"] == ["robloxplayerbeta"] and p["app_budgets"] == {"robloxplayerbeta": 30}


@pytest.mark.parametrize("typed", ["x" * 65, "C:\\Games\\"])
def test_z10_unusable_names_are_refused(fam, typed):
    assert fam.put(blocked_apps=[typed]).status_code == 400
    assert fam.put(app_budgets={typed: 30}).status_code == 400


# ---------- Z13 ----------
def test_z13_open_task_is_not_hidden_by_newer_finished_ones(fam):
    from server.db.models import Device, Task
    from server.services import task_service

    s, now = fam.session(), datetime.utcnow()
    s.add(Task(child_id=fam.child, title="Dọn phòng", reward_minutes=30, created_at=now - timedelta(days=30)))
    for i, (status, days) in enumerate([("done", 19)] * 60 + [("done", 1)] * 60 + [("cancelled", 1)] * 60):
        at = now - timedelta(days=days)
        s.add(
            Task(
                child_id=fam.child,
                title=f"{i}",
                reward_minutes=5,
                status=status,
                created_at=at,
                completed_at=at,
            )
        )
    s.commit()
    got = task_service.tasks_for_device(s, s.get(Device, fam.device))
    s.close()
    assert got[0]["title"] == "Dọn phòng" and len(got) == task_service.MAX_SENT
    assert {t["status"] for t in got} == {"open", "done"}


# ---------- Z14 ----------
@pytest.mark.parametrize(
    "body",
    [
        '{"max_minutes_per_day": 1e999}',
        '{"max_minutes_per_day": "abc"}',
        '{"category_budgets": {"games": 1e999}}',
        '{"app_budgets": {"steam": 1e999}}',
    ],
)
def test_z14_bad_numbers_give_a_vietnamese_400(fam, body):
    h = {**fam.h, "Content-Type": "application/json"}
    r = fam.client.put(f"/api/policies/{fam.device}", content=body, headers=h)
    assert r.status_code == 400 and "phải là số phút" in r.json()["detail"]
