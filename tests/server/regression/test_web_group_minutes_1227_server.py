"""Ngân sách nhóm tính cả trang web (27/12): trang Sửa luật và trang của em nói đúng điều đó."""

from pathlib import Path

TEMPLATES = Path(__file__).resolve().parents[3] / "server" / "templates"


def test_pages_say_websites_count_too():
    policy = (TEMPLATES / "policy_edit.html").read_text(encoding="utf-8")
    assert "Ngân sách theo nhóm ứng dụng và trang web (phút / ngày)" in policy
    assert "Riêng nhóm Chưa phân loại chỉ dừng ứng dụng" in policy
    assert "Ứng dụng không trừ vào hạn mức tổng" in policy  # phần miễn hạn mức tổng chưa tính trang web
    child = (TEMPLATES / "child_view.html").read_text(encoding="utf-8")
    assert "Thời gian riêng cho từng nhóm (ứng dụng và trang web) mỗi ngày" in child
