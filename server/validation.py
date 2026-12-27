"""Đọc trường chữ trong thân JSON: sai kiểu thì trả 400 thay vì lỗi 500."""

from fastapi import HTTPException


def clean_text(value: str) -> str:
    """Bỏ nửa ký tự Unicode lẻ (JSON cho phép "\\ud800" nhưng SQLite không lưu được)."""
    return value.encode("utf-8", "ignore").decode("utf-8")


def text_field(payload: dict, key: str) -> str:
    """payload[key] là chuỗi; thiếu hoặc null → "". Kiểu khác → 400."""
    value = payload.get(key)
    if value is None:
        return ""
    if not isinstance(value, str):
        raise HTTPException(status_code=400, detail=f"'{key}' phải là chữ")
    return clean_text(value)
