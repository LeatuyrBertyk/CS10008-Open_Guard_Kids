"""Phần dùng chung cho test của agent."""

import pytest


@pytest.fixture(autouse=True)
def _clean_agent(monkeypatch):
    """Đồng hồ tin cậy là biến toàn cục: test trước đã đồng bộ giờ thì test sau hiểu sai ngày.
    Màn khóa trong test không được đụng tới cửa sổ thật (kể cả Zalo) của máy đang chạy test."""
    from agent import activity, clock

    clock.reset()
    monkeypatch.setattr(activity, "visible_windows", lambda: [])
    yield
    clock.reset()
