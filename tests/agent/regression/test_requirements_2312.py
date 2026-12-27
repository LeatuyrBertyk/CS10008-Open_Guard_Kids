"""Đối chiếu với mô tả đề bài ngày 23/12 (mã Y… trong DoiChieu_YeuCau_2312.md), phía agent.
Các test này KHÔNG ĐẠT trên bản build 23/12 09:42 (trừ hai test giữ hành vi vốn đúng:
test_y7_nothing_is_said_while_locked và test_y1_tray_report_covers_7_14_30_days[7]).

Chỉ dùng thư mục tạm: không đụng dữ liệu, nhật ký, DNS hay tiến trình thật.
"""

import json
import logging
import threading
import time
from datetime import datetime, timedelta, timezone
from logging.handlers import RotatingFileHandler
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from agent import lock_state
from tests.agent.regression.test_bughunt_2312b import _agent_data, _core, _notes, _wait_for, cache  # noqa: F401

DOH = "chrome.cloudflare-dns.com"


# ---------- Y1: con xem được cùng báo cáo với bố mẹ (NT5) ----------
def _stats(days):
    return {
        "total_minutes": 60 * days,
        "blocked_count": 4,
        "daily": [
            {"date": f"{datetime(2026, 12, 23) - timedelta(days=days - 1 - i):%Y-%m-%d}", "minutes": 60}
            for i in range(days)
        ],
        "weekly": [
            {"week_start": f"{datetime(2026, 11, 2) + timedelta(days=7 * i):%Y-%m-%d}", "minutes": 60 * i}
            for i in range(8)  # server luôn trả 8 tuần, tuần mới nhất ở cuối
        ],
        "top_apps": [{"name": "Chrome", "minutes": 100}],
        "top_domains": [{"name": "wikipedia.org", "visits": 9}],
        "top_blocked": [{"type": "blocked_domain", "name": "tiktok.com", "count": 4}],
        "requests": [
            {
                "request_type": "extra_time",
                "status": "approved",
                "extra_minutes": 15,
                "grant_minutes": 15,
                "parent_response": "Con làm bài xong nhé",
                "created_at": "2026-12-22T10:00:00",
            }
        ],
    }


def _week_tab(days):
    """Vẽ tab "Những ngày qua" bằng phần giả; trả (các dòng chữ, các biểu đồ, đường dẫn đã hỏi)."""
    from agent.tray_ui import InfoWindow

    texts, bars, asked = [], [], []

    def get(path, default=None):
        asked.append(path)
        return _stats(days)

    fake = SimpleNamespace(
        app=SimpleNamespace(client=SimpleNamespace(get=get)),
        _l=lambda f, text, **k: texts.append(text),
        _bars=lambda f, rows, key, fmt, color=None, max_rows=8, **k: bars.append(
            [r.get("name") for r in rows][:max_rows]
        ),
        _days=SimpleNamespace(get=lambda: days),
        _day_choice=lambda f: None,
    )
    InfoWindow._week(fake, None)
    return texts, bars, asked


@pytest.mark.parametrize("days", [7, 14, 30])
def test_y1_tray_report_covers_7_14_30_days(days):
    texts, bars, asked = _week_tab(days)
    assert asked == [f"/usage-stats?days={days}"]
    assert any(f"{days} ngày qua" in t for t in texts)
    assert len(bars[0]) == days  # mỗi ngày một cột


def test_y1_tray_report_has_every_part_the_parent_sees():
    texts, bars, _ = _week_tab(7)
    names = [n for b in bars for n in b]
    assert "Tuần từ 02/11" in names and "Tuần từ 21/12" in names  # đủ các tuần, có tuần này
    assert "wikipedia.org" in names and "tiktok.com" in names  # trang web và thứ bị chặn nhiều nhất
    line = next(t for t in texts if "Con làm bài xong nhé" in t)  # yêu cầu + lời nhắn của bố mẹ
    assert "15 phút" in line and "đồng ý" in line


def test_y1_agent_keeps_all_three_reports_for_offline_use(cache):  # noqa: F811
    from agent.heartbeat import HeartbeatThread
    from agent.local_server import LocalStateProvider

    client = MagicMock()
    client.get_usage_stats.side_effect = lambda days: {"total_minutes": days}
    client.get_audit_log.return_value = {"items": []}
    fake = SimpleNamespace(client=client, cache=cache)
    HeartbeatThread.refresh_child_views(fake)
    provider = LocalStateProvider.__new__(LocalStateProvider)
    provider.cache = cache
    assert [provider.get_usage_stats(d)["total_minutes"] for d in (7, 14, 30)] == [7, 14, 30]


# ---------- Y2: con thấy cả ứng dụng bị chặn theo tệp (NT1, NT5) ----------
def _now_tab(policy):
    from agent.tray_ui import InfoWindow

    texts = []
    fake = SimpleNamespace(
        app=SimpleNamespace(state={"current_policy": policy, "usage_minutes_today": 0}, _button=MagicMock()),
        _l=lambda f, text, **k: texts.append(text),
        open_tasks=lambda st: [],
    )
    InfoWindow._now(fake, None)
    return "\n".join(texts)


@pytest.fixture
def no_window(monkeypatch):
    """Thay Tk bằng phần giả: chỉ cần xem các dòng chữ của tab."""
    import agent.tray_ui as t

    fake_tk = MagicMock()
    fake_tk.Canvas.return_value.winfo_width.return_value = 560
    monkeypatch.setattr(t, "tk", fake_tk)
    return fake_tk


def test_y2_apps_blocked_by_file_are_listed(no_window):
    text = _now_tab({"weekday_max_minutes": 60, "blocked_app_hashes": {"game.exe": "ab" * 32}})
    assert "game.exe" in text and "ab" * 32 not in text


def test_y2_apps_allowed_by_file_are_listed(no_window):
    text = _now_tab(
        {
            "weekday_max_minutes": 60,
            "app_allowlist_mode": True,
            "allowed_apps": ["word.exe"],
            "allowed_app_hashes": {"scratch.exe": "cd" * 32, "word.exe": "ef" * 32},
        }
    )
    line = next(x for x in text.splitlines() if "bố mẹ cho phép" in x)
    assert line.endswith("word.exe, scratch.exe")


def test_y2_history_names_the_apps_not_the_codes(no_window):
    from agent.tray_ui import InfoWindow

    box = no_window.Text.return_value
    old, new = {"a.exe": "1" * 64, "b.exe": "2" * 64}, {"b.exe": "3" * 64, "c.exe": "4" * 64}
    item = {
        "timestamp": "2026-12-22T10:00:00",
        "username": "me",
        "action": "update_policy",
        "details": {"changes": {"blocked_app_hashes": {"old": old, "new": new}}},
    }
    fake = SimpleNamespace(
        app=SimpleNamespace(client=SimpleNamespace(get=lambda *a: {"items": [item]})),
        _l=lambda *a, **k: None,
    )
    InfoWindow._history(fake, None)
    text = "".join(c.args[1] for c in box.insert.call_args_list)
    assert "thêm c.exe" in text and "bỏ a.exe" in text and "đổi tệp của b.exe" in text
    assert "1111" not in text and "4444" not in text


# ---------- Y3: ngoài khung giờ thì khóa trong 5 giây (F1) ----------
@pytest.mark.parametrize(
    "second, micro, most",
    [(0, 0, 10.0), (45, 0, 10.0), (52, 0, 8.1), (59, 500_000, 0.6)],
)
def test_y3_next_check_never_sleeps_past_the_minute(monkeypatch, second, micro, most):
    from agent import screentime

    now = datetime(2026, 12, 23, 20, 59, second, micro)
    monkeypatch.setattr(screentime.clock, "local_now", lambda: now)
    wait = screentime.ScreenTimeCounter._seconds_to_next_tick(now)
    assert 0 < wait <= most
    # nhịp kế tiếp hoặc còn trong phút này, hoặc rơi ngay đầu phút sau
    assert (now + timedelta(seconds=wait)) < datetime(2026, 12, 23, 21, 0, 0, 200_000)


def test_y3_check_that_straddles_the_minute_is_repeated_at_once(monkeypatch):
    """Lượt kiểm bắt đầu 20:59:59,99 (còn trong giờ) và xong lúc 21:00:00,02: phải kiểm lại ngay."""
    from agent import screentime

    monkeypatch.setattr(screentime.clock, "local_now", lambda: datetime(2026, 12, 23, 21, 0, 0, 20_000))
    started = datetime(2026, 12, 23, 20, 59, 59, 990_000)
    assert screentime.ScreenTimeCounter._seconds_to_next_tick(started) <= 0.05


# ---------- Y4: dữ liệu trên máy con cũng chỉ giữ 90 ngày (F3) ----------
@pytest.fixture
def log(tmp_path):
    lg = logging.getLogger("test-y4")
    lg.propagate = False
    h = RotatingFileHandler(tmp_path / "agent.log", maxBytes=10_000, backupCount=3, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(message)s", "%Y-%m-%d %H:%M:%S"))
    lg.addHandler(h)
    yield lg, tmp_path / "agent.log"
    lg.removeHandler(h)
    h.close()


def test_y4_old_log_lines_are_dropped_and_logging_goes_on(log):
    from agent import logs

    lg, path = log
    h = lg.handlers[0]
    h.stream.write(
        "2026-01-01 08:00:00 CHẶN: cu.com\nTraceback của dòng cũ\n"
        "2026-12-20 08:00:00 CHẶN: moi.com\n  chi tiết của dòng mới\n"
    )
    h.flush()
    (path.parent / "agent.log.1").write_text("2026-01-01 07:00:00 cũ hết\n", encoding="utf-8")
    (path.parent / "agent.log.2").write_text(
        "2026-01-01 07:00:00 cũ\n2026-12-01 07:00:00 còn hạn\n", encoding="utf-8"
    )
    logs.purge_before(datetime(2026, 9, 24), lg)
    lg.warning("ghi tiếp")
    text = path.read_text(encoding="utf-8")
    assert "cu.com" not in text and "dòng cũ" not in text
    assert text.startswith("2026-12-20 08:00:00 CHẶN: moi.com\n  chi tiết của dòng mới\n")
    assert text.endswith("ghi tiếp\n") and "\0" not in text
    assert not (path.parent / "agent.log.1").exists()
    assert (path.parent / "agent.log.2").read_text(encoding="utf-8") == "2026-12-01 07:00:00 còn hạn\n"


def test_y4_old_notifications_are_dropped():
    from agent import notifications

    notifications.clear()
    path = notifications._path()
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = [{"id": 1, "timestamp": "2026-01-01T08:00:00"}, {"id": 2, "timestamp": "2026-12-20T08:00:00"}]
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    assert notifications.purge_before(datetime(2026, 9, 24)) == 1
    assert [n["id"] for n in notifications.list_recent()] == [2]


def test_y4_unsent_events_past_the_limit_are_dropped(cache):  # noqa: F811
    now = datetime.now(timezone.utc)
    for days, app in ((91, "quá hạn"), (89, "còn hạn")):
        cache.save_event("app_start", now - timedelta(days=days), app)
    _core(cache)._purge_expired()
    assert [e["subject"] for e in cache.get_pending_events()] == ["còn hạn"]


def test_y4_agent_purges_at_start_and_then_every_day(cache, monkeypatch):  # noqa: F811
    core = _core(cache)
    runs, waits = [], []
    monkeypatch.setattr(core, "_purge_expired", lambda: runs.append(1), raising=False)
    core.stopped = SimpleNamespace(wait=lambda s: waits.append(s) or len(waits) >= 2)
    core._retention_loop()
    assert len(runs) == 2 and waits == [24 * 3600] * 2


# ---------- Y5: gỡ máy là hết dữ liệu của con trên máy đó ----------
def test_y5_removing_the_device_clears_the_agent_log(cache, monkeypatch):  # noqa: F811
    from agent import logs

    cleared = []
    monkeypatch.setattr(logs, "clear_log_files", lambda *a: cleared.append(1))
    _core(cache)._purge_after_revoke()
    assert cleared


def test_y5_deleted_rows_do_not_stay_in_the_cache_file(cache):  # noqa: F811
    cache.save_event("domain_visit", datetime.now(timezone.utc), "trang-bi-mat.example")
    cache.purge_all()
    assert b"trang-bi-mat" not in cache.db_path.read_bytes()


# ---------- Y7: chặn DNS mã hóa cũng nói cho con biết (NT4) ----------
def _ask(resolver, name, qtype="A"):
    from dnslib import DNSRecord

    return resolver.resolve(DNSRecord.question(name, qtype), SimpleNamespace(client_address=("127.0.0.1", 1)))


def test_y7_child_is_told_once_a_day_when_doh_is_blocked(cache):  # noqa: F811
    from agent.dns_proxy import FilteringResolver

    core = _core(cache)
    core._policy = {"updated_by": "me"}
    r = FilteringResolver(MagicMock())
    r.on_doh = core._on_doh_blocked
    for q in ("A", "AAAA", "A"):
        _ask(r, DOH, q)
    notes = cache.get_state("recent_notices") or []
    assert [n["title"] for n in notes] == ["OGK đã chặn DNS mã hóa"]
    assert DOH in notes[0]["message"] and "phụ huynh 'me'" in notes[0]["message"]
    assert len(notes[0]["message"]) <= 255  # giới hạn của thông báo Windows
    core.events.blocked_domain.assert_called_once_with(DOH)


def test_y7_service_connects_the_resolver_to_the_notice():
    import inspect

    from agent.service import AgentCore

    assert "resolver.on_doh = self._on_doh_blocked" in inspect.getsource(AgentCore)


def test_y7_nothing_is_said_while_locked(cache):  # noqa: F811
    from agent.dns_proxy import FilteringResolver

    core = _core(cache)
    r = FilteringResolver(MagicMock())
    r.on_doh = getattr(core, "_on_doh_blocked", None)
    lock_state.add(cache, lock_state.QUOTA)
    _ask(r, DOH)
    assert _notes(cache) == []


# ---------- Vòng dọn dữ liệu chạy trong luồng riêng, dừng theo agent ----------
def test_y4_retention_thread_stops_with_the_agent(cache):  # noqa: F811
    core = _core(cache)
    t = threading.Thread(target=core._retention_loop, daemon=True)
    t.start()
    time.sleep(0.1)
    core.stopped.set()
    assert _wait_for(lambda: not t.is_alive())
