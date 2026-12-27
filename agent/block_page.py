"""Trang chặn web (NT4 — chặn luôn kèm lý do, không bao giờ "trang trắng").

Khi máy chủ nhỏ này mở được cổng 80 trên địa chỉ loopback riêng
127.0.0.2, DNS proxy trả bản ghi A của tên miền bị chặn về 127.0.0.2
(thay vì 0.0.0.0). Trình duyệt mở http://<tên miền bị chặn>/ sẽ thấy trang
giải thích: tên miền, lý do, ai đặt luật, cách xin bỏ chặn, số khẩn cấp.

Giới hạn (ghi rõ trong docs/security.md): trang HTTPS không hiện được trang
này — trình duyệt báo "không kết nối được" vì agent KHÔNG giả chứng chỉ
(không MITM HTTPS, NT2). Khi đó lý do vẫn hiện qua popup của biểu tượng khay.

An toàn: chỉ GET, chỉ nghe 127.0.0.2, không đọc cookie / đường dẫn / tham
số (không ghi lại gì); nội dung đều được escape HTML.
"""

import html
import logging
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable, Optional, Tuple

from agent.notifications import local_time_text
from shared.domains import normalize_domain

logger = logging.getLogger("ogk.agent.block_page")

BLOCK_PAGE_HOST = "127.0.0.2"
BLOCK_PAGE_PORT = 80

PAGE = """<!doctype html>
<html lang="vi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Trang bị chặn — OGK</title>
<style>
 body{{font-family:"Segoe UI Variable Text","Segoe UI",system-ui,sans-serif;font-size:15px;line-height:1.5;
       background:#f5f5f5;color:#242424;margin:0;padding:16px}}
 .card{{max-width:640px;margin:40px auto;background:#fff;border-radius:8px;padding:28px 32px;
       box-shadow:0 1px 2px rgba(0,0,0,.10),0 2px 8px rgba(0,0,0,.06)}}
 h1{{font-size:1.5rem;font-weight:600;margin:0 0 14px}}
 .domain{{font-family:"Cascadia Mono",Consolas,monospace;background:#f5f5f5;border:1px solid #e0e0e0;
       padding:1px 6px;border-radius:4px}} .muted{{color:#616161;font-size:.9rem}}
 .sos{{margin-top:20px;padding:12px 14px;background:#fdf3f4;border:1px solid #eeacb2;border-radius:6px}}
 @media (prefers-color-scheme: dark){{body{{background:#1a1a1a;color:#fff}}
   .card{{background:#292929;box-shadow:0 1px 2px rgba(0,0,0,.4),0 2px 8px rgba(0,0,0,.28)}}
   .domain{{background:#1f1f1f;border-color:#3d3d3d}} .muted{{color:#c2c2c2}}
   .sos{{background:#3b0509;border-color:#8e192e}}}}
</style></head><body><div class="card">
<h1><svg width="28" height="28" viewBox="0 0 24 24" aria-hidden="true" style="vertical-align:-6px;margin-right:8px"><path d="M12 2 3.5 5.4v6.2c0 5.2 3.5 9.3 8.5 10.4 5-1.1 8.5-5.2 8.5-10.4V5.4L12 2Z" fill="#107c10"/><path d="m8.3 12 2.5 2.5 4.9-5" fill="none" stroke="#fff" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>Trang này đang bị chặn</h1>
<p>Trang <span class="domain">{domain}</span> không mở được trên máy này.</p>
<p><b>Lý do:</b> {reason}</p>
<p class="muted">Luật do <b>{owner}</b> đặt{updated}.</p>
<p>Nếu con nghĩ bị chặn nhầm hoặc cần trang này để học: bấm chuột phải vào biểu tượng
chiếc khiên xanh ở khay hệ thống → <b>"Con nghĩ bị chặn nhầm"</b>. Bố mẹ sẽ nhận được yêu cầu.</p>
<div class="sos">Cần giúp đỡ? Luôn gọi được: <b>111</b> (Tổng đài bảo vệ trẻ em) ·
<b>113</b> Công an · <b>114</b> Cứu hỏa · <b>115</b> Cấp cứu</div>
</div></body></html>"""


class ExclusiveHTTPServer(ThreadingHTTPServer):
    """Không dùng SO_REUSEADDR: trên Windows nó cho tiến trình khác (của trẻ) bind
    chồng lên cùng cổng và cướp kết nối. Dùng chung cho API cục bộ 127.0.0.1:9999."""

    allow_reuse_address = False
    daemon_threads = True

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


class BlockPageServer:
    """Máy chủ HTTP tối giản hiển thị lý do chặn. `explain(host)` → (lý do, người đặt, cập nhật)."""

    def __init__(
        self,
        explain: Callable[[str], Tuple[str, str, str]],
        host: str = BLOCK_PAGE_HOST,
        port: int = BLOCK_PAGE_PORT,
    ):
        self.explain = explain
        self.host, self.port = host, port
        self.httpd: Optional[ThreadingHTTPServer] = None

    @property
    def running(self) -> bool:
        return self.httpd is not None

    def render(self, host_header: str) -> str:
        domain = normalize_domain((host_header or "").split(":")[0]) or "(không rõ)"
        try:
            reason, owner, updated = self.explain(domain)
        except Exception:
            reason, owner, updated = "", "", ""
        return PAGE.format(
            domain=html.escape(domain),
            reason=html.escape(reason or "Trang nằm ngoài danh sách bố mẹ cho phép"),
            owner=html.escape(owner or "bố mẹ"),
            updated=html.escape(f" (cập nhật lúc {local_time_text(updated)})" if updated else ""),
        )

    def start(self) -> bool:
        if self.httpd:
            return True
        page = self

        class Handler(BaseHTTPRequestHandler):
            server_version = "OGK-BlockPage"

            def do_GET(self):  # noqa: N802
                body = page.render(self.headers.get("Host", "")).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            do_HEAD = do_GET

            def log_message(self, *args):  # không ghi URL/đường dẫn (NT2)
                pass

        try:
            self.httpd = ExclusiveHTTPServer((self.host, self.port), Handler)
        except OSError as e:
            logger.info(
                f"Không mở được trang chặn tại {self.host}:{self.port} ({e}) — "
                f"dùng 0.0.0.0, lý do chặn vẫn hiện qua biểu tượng khay"
            )
            self.httpd = None
            return False
        threading.Thread(target=self.httpd.serve_forever, name="ogk-block-page", daemon=True).start()
        logger.info(f"Trang chặn chạy tại http://{self.host}:{self.port}/")
        return True

    def stop(self):
        if self.httpd:
            try:
                self.httpd.shutdown()
                self.httpd.server_close()
            except Exception:
                pass
            self.httpd = None
