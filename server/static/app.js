/* OGK App - JavaScript chung */

const OGK = {
    getToken() {
        return localStorage.getItem("ogk_token");
    },

    setToken(token) {
        localStorage.setItem("ogk_token", token);
    },

    clearToken() {
        localStorage.removeItem("ogk_token");
    },

    async fetch(url, options = {}) {
        const token = this.getToken();
        const headers = options.headers || {};
        if (token) {
            headers["Authorization"] = "Bearer " + token;
        }
        if (options.body && typeof options.body === "object" && !(options.body instanceof FormData)) {
            headers["Content-Type"] = "application/json";
            options.body = JSON.stringify(options.body);
        }
        options.headers = headers;
        return fetch(url, options);
    },

    formatDate(isoString) {
        if (!isoString) return "?";
        return new Date(isoString).toLocaleString("vi-VN");
    },

    escapeHtml(s) {
        if (s == null) return "";
        return String(s).replace(/[&<>"']/g, c => ({
            '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
        }[c]));
    }
};

// Tự động logout khi token hết hạn
const origFetch = window.fetch;
window.fetch = async function(url, options = {}) {
    const resp = await origFetch(url, options);
    if (resp.status === 401 && url.includes("/api/")) {
        OGK.clearToken();
        if (window.location.pathname !== "/login") {
            window.location.href = "/login";
        }
    }
    return resp;
};

// ==========================================
// Navbar: hiện tên user + xử lý nút đăng xuất
// Token nằm trong localStorage nên server không render được tên user.
// Navbar được render với style="display:none" trong base.html, JS bật lại.
// ==========================================
(function initNavbar() {
    const nav = document.getElementById("main-nav");
    if (!nav) return;

    const token = OGK.getToken();
    if (!token) {
        // Chưa đăng nhập: nếu không phải trang login thì chuyển hướng
        if (window.location.pathname !== "/login") {
            window.location.href = "/login";
        }
        return;
    }

    nav.style.display = "flex";

    // Tên user lấy từ API (nếu API lỗi thì vẫn hiện navbar, chỉ thiếu tên)
    fetch("/api/auth/me", { headers: { "Authorization": "Bearer " + token } })
        .then(r => r.ok ? r.json() : null)
        .then(u => {
            const el = document.getElementById("nav-username");
            if (el && u && u.username) el.textContent = u.username;
        })
        .catch(() => {});

    // Nút đăng xuất
    const logoutBtn = document.getElementById("logout-btn");
    if (logoutBtn) {
        logoutBtn.addEventListener("click", (e) => {
            e.preventDefault();
            OGK.clearToken();
            window.location.href = "/login";
        });
    }
})();
