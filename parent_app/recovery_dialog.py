"""Hộp thoại "Tắt xác thực hai lớp (mất điện thoại)" của ứng dụng OGK Phụ huynh.

Chỉ người đang dùng Windows của máy bố mẹ (nơi chạy máy chủ) mở được — không
có cách làm việc này qua mạng. Xem server/services/account_recovery.py.
"""

import tkinter as tk
from tkinter import messagebox


def _db():
    from server.db.session import SessionLocal

    return SessionLocal()


class TotpResetDialog:
    def __init__(self, root):
        from server.services.account_recovery import users_with_totp

        db = _db()
        try:
            names = users_with_totp(db)
        finally:
            db.close()
        if not names:
            top = tk.Toplevel(root)  # cha ẩn luôn-trên-cùng: không bị che sau cửa sổ khác
            top.withdraw()
            top.attributes("-topmost", True)
            messagebox.showinfo(
                "Xác thực hai lớp",
                "Không có tài khoản nào đang bật xác thực hai lớp.",
                parent=top,
            )
            top.destroy()
            return
        w = self.win = tk.Toplevel(root)
        w.title("Tắt xác thực hai lớp (mất điện thoại)")
        w.resizable(False, False)
        tk.Label(
            w,
            text=(
                "Dùng khi mất điện thoại có ứng dụng xác thực nên không đăng nhập được.\n"
                "Sau khi tắt, đăng nhập chỉ cần mật khẩu; nên bật lại với điện thoại mới.\n\n"
                "Chọn tài khoản:"
            ),
            justify="left",
            font=("Segoe UI", 10),
        ).pack(anchor="w", padx=16, pady=(14, 4))
        self.var = tk.StringVar(value=names[0])
        for n in names:
            tk.Radiobutton(w, text=n, variable=self.var, value=n, font=("Segoe UI", 10)).pack(
                anchor="w", padx=28
            )
        bar = tk.Frame(w)
        bar.pack(fill="x", padx=16, pady=14)
        tk.Button(bar, text="Tắt xác thực hai lớp", command=self._do, bg="#e03131", fg="white", padx=10).pack(
            side="left"
        )
        tk.Button(bar, text="Hủy", command=w.destroy, padx=10).pack(side="right")
        w.update_idletasks()
        x = (w.winfo_screenwidth() - w.winfo_reqwidth()) // 2
        y = (w.winfo_screenheight() - w.winfo_reqheight()) // 3
        w.geometry(f"+{max(x, 0)}+{max(y, 0)}")
        w.lift()
        w.attributes("-topmost", True)
        w.focus_force()

    def _do(self):
        from server.services.account_recovery import reset_totp

        name = self.var.get()
        if not messagebox.askyesno(
            "Xác nhận", f"Tắt xác thực hai lớp cho tài khoản '{name}'?", parent=self.win, icon="warning"
        ):
            return
        db = _db()
        try:
            ok = reset_totp(db, name, via="parent_app_tray")
        finally:
            db.close()
        if ok:
            messagebox.showinfo(
                "Đã tắt",
                f"Đã tắt xác thực hai lớp cho '{name}'. Đăng nhập bằng mật khẩu, rồi vào Trang chủ → "
                "Bảo mật tài khoản để bật lại với điện thoại mới.",
                parent=self.win,
            )
        else:
            messagebox.showwarning(
                "Không đổi gì", "Tài khoản không còn bật xác thực hai lớp.", parent=self.win
            )
        self.win.destroy()
