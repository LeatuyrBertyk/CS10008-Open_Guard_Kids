"""Chuẩn bị tài nguyên cho bản build (gọi bởi packaging/build_windows.ps1).

Tạo trong build/packaging/:
  - ogk.ico           biểu tượng chiếc khiên (giống biểu tượng khay)
  - DIEU_KHOAN.txt    điều kiện sử dụng hiện ở trang đầu bộ cài (lấy từ agent/enroll.py
                      — một nguồn duy nhất với cửa sổ ghép đôi)
  - ogk.iss           bản sao packaging/ogk.iss có BOM UTF-8 (Inno Setup cần BOM để
                      đọc đúng tiếng Việt)
  - ogk_parent.ico    biểu tượng khiên XANH LÁ của ứng dụng OGK Phụ huynh
  - ogk_parent.iss    bản sao packaging/ogk_parent.iss có BOM
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
OUT = ROOT / "build" / "packaging"

LEGAL_NOTE = """
Trước khi cài:
  - Chỉ cài trên máy tính của trẻ do bạn giám hộ hợp pháp.
  - Hãy nói cho con biết phần mềm này làm gì. Biểu tượng chiếc khiên luôn hiện ở
    khay hệ thống; con xem được cùng báo cáo và nhật ký thay đổi luật như bố mẹ.
  - Nên cho con dùng tài khoản Windows loại Standard (không phải Administrator).

Gỡ cài đặt bất cứ lúc nào trong Settings > Apps > OGK. Khi gỡ, DNS của máy được
trả về như cũ; bạn được hỏi có xóa dữ liệu trên máy hay không. Nhớ bấm "Gỡ" thiết
bị trên dashboard để thu hồi quyền truy cập.
"""


def make_icon(path: Path, outer: str = "#2c7be5", inner_color: str = "#4f95ee"):
    from PIL import Image, ImageDraw

    size = 256
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    s = size / 64
    shield = [(32, 4), (58, 14), (54, 42), (32, 60), (10, 42), (6, 14)]
    d.polygon([(x * s, y * s) for x, y in shield], fill=outer)
    inner = [(32, 12), (50, 19), (47, 40), (32, 52), (17, 40), (14, 19)]
    d.polygon([(x * s, y * s) for x, y in inner], fill=inner_color)
    try:
        from PIL import ImageFont

        font = ImageFont.truetype("segoeuib.ttf", int(17 * s))
    except Exception:
        font = None
    d.text((32 * s, 31 * s), "OGK", fill="white", anchor="mm", font=font)
    img.save(path, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])


def make_license(path: Path):
    from agent.enroll import CONSENT_TEXT
    from shared.version import PRODUCT_NAME, VERSION

    text = f"{PRODUCT_NAME} — phiên bản {VERSION}\n\nĐIỀU KIỆN SỬ DỤNG\n{CONSENT_TEXT}\n{LEGAL_NOTE}"
    text = text.replace("🛡️", "chiếc khiên")
    # Ô điều khoản của Inno Setup cần đúng CRLF. KHÔNG tự thay "\n" → "\r\n" rồi write_text ở
    # chế độ văn bản: trên Windows nó đổi "\n" lần nữa thành "\r\r\n" → các dòng dính vào nhau.
    text = text.replace("\r\n", "\n")
    path.write_text(text, encoding="utf-8-sig", newline="\r\n")


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    make_icon(OUT / "ogk.ico")
    make_license(OUT / "DIEU_KHOAN.txt")
    make_icon(OUT / "ogk_parent.ico", "#2f9e44", "#51b968")
    for name in ("ogk.iss", "ogk_parent.iss"):
        iss = (ROOT / "packaging" / name).read_text(encoding="utf-8")
        (OUT / name).write_text(iss, encoding="utf-8-sig", newline="\r\n")  # Inno Setup: CRLF rõ ràng
    print(f"Đã tạo tài nguyên build trong {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
