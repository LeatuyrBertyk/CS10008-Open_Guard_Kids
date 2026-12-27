"""L18 phía server: heartbeat kèm `usage_history` (số phút cuối của các ngày
agent chưa gửi kịp, vd máy offline qua nửa đêm) được lưu vào daily_usage."""

from datetime import date

from tests.server.regression.test_bugfix_regressions import _setup_child_device


def test_server_stores_usage_history(client, temp_db):
    from server.db.models import DailyUsage

    _h, _cid, did, dh = _setup_child_device(client, temp_db)
    today = date(2026, 12, 2)
    r = client.post(
        "/api/devices/heartbeat",
        json={
            "usage_minutes_today": 3,
            "usage_date": today.isoformat(),
            "usage_history": [
                {"date": "2026-12-01", "minutes": 95},
                {"date": "2026-11-30", "minutes": 99999},  # chặn trên 1440
                {"date": "2026-12-02", "minutes": 500},  # ngày hiện tại: bỏ (đã có usage_minutes_today)
                {"date": "2026-12-03", "minutes": 7},  # tương lai: bỏ
                {"date": "2025-01-01", "minutes": 7},  # quá 14 ngày: bỏ
                {"date": "không-phải-ngày", "minutes": 7},
                "rác",
            ],
        },
        headers=dh,
    )
    assert r.status_code == 200, r.text
    db = temp_db[0]()
    try:
        rows = {u.date: u.minutes for u in db.query(DailyUsage).filter(DailyUsage.device_id == did).all()}
    finally:
        db.close()
    assert rows == {"2026-12-02": 3, "2026-12-01": 95, "2026-11-30": 1440}
