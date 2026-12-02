/* OGK — JavaScript chung cho dashboard.
 *
 * Xác thực (spec F5): phiên phía server trong cookie HttpOnly `ogk_session`
 * (JS KHÔNG đọc được) + chống CSRF kiểu double-submit: mọi request ghi
 * (POST/PUT/PATCH/DELETE) gửi kèm header X-CSRF-Token = cookie `ogk_csrf`.
 * Không lưu token trong localStorage.
 */

const OGK = {
    csrf() {
        const m = document.cookie.match(/(?:^|;\s*)ogk_csrf=([^;]+)/);
        return m ? decodeURIComponent(m[1]) : "";
    },

    async fetch(url, options = {}) {
        const opts = { credentials: "same-origin", ...options };
        const headers = { ...(opts.headers || {}) };
        const method = (opts.method || "GET").toUpperCase();
        if (!["GET", "HEAD", "OPTIONS"].includes(method)) headers["X-CSRF-Token"] = OGK.csrf();
        if (opts.body && typeof opts.body === "object" && !(opts.body instanceof FormData)
            && !(opts.body instanceof URLSearchParams)) {
            headers["Content-Type"] = "application/json";
            opts.body = JSON.stringify(opts.body);
        }
        opts.headers = headers;
        const resp = await fetch(url, opts);
        if (resp.status === 401 && location.pathname !== "/login" && location.pathname !== "/register") {
            location.href = "/login";
        }
        return resp;
    },

    async json(url, options = {}) {
        const r = await OGK.fetch(url, options);
        let data = null;
        try { data = await r.json(); } catch (e) { data = null; }
        if (!r.ok) {
            const msg = (data && (typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail)))
                || `Lỗi ${r.status}`;
            throw new Error(msg);
        }
        return data;
    },

    formatDate(iso) {
        if (!iso) return "?";
        const s = /[zZ]|[+-]\d\d:\d\d$/.test(iso) ? iso : iso + "Z"; // server lưu UTC
        return new Date(s).toLocaleString("vi-VN");
    },

    minutes(m) {
        m = Math.round(Number(m) || 0);
        return m >= 60 ? `${Math.floor(m / 60)} giờ` + (m % 60 ? ` ${m % 60} phút` : "") : `${m} phút`;
    },

    tzOffset() { return -new Date().getTimezoneOffset(); },

    escapeHtml(s) {
        if (s == null) return "";
        return String(s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
    },

    /* Nhãn tiếng Việt dùng chung cho nhật ký thay đổi (cũ → mới) */
    FIELD_VI: { max_minutes_per_day: "Hạn mức ngày thường", weekend_max_minutes_per_day: "Hạn mức cuối tuần",
        blocked_apps: "Ứng dụng bị chặn", blocked_app_hashes: "Mã băm ứng dụng", blocked_domains: "Tên miền bị chặn",
        allowed_domains: "Tên miền luôn cho phép", schedule: "Lịch tuần", bedtime_start: "Giờ ngủ từ",
        bedtime_end: "Giờ ngủ đến", blocked_categories: "Nhóm bị chặn", safesearch_enabled: "SafeSearch",
        app_allowlist_mode: "Chế độ chỉ cho phép ứng dụng trong danh sách", allowed_apps: "Ứng dụng được phép",
        allowed_app_hashes: "Mã băm ứng dụng được phép", category_budgets: "Ngân sách theo nhóm",
        quota_exempt_categories: "Nhóm không trừ vào hạn mức",
        name: "Tên", birth_year: "Năm sinh" },
    CAT_VI: { education: "Giáo dục", entertainment: "Giải trí", social: "Mạng xã hội", games: "Trò chơi",
        inappropriate: "Không phù hợp lứa tuổi", unclassified: "Chưa phân loại" },
    DAY_VI: { mon: "T2", tue: "T3", wed: "T4", thu: "T5", fri: "T6", sat: "T7", sun: "CN" },

    /* "111000..." (48 ô, 0 = chặn) → "07:00–11:30, ..." */
    blockedRanges(bits) {
        if (typeof bits !== "string") return "";
        const out = []; let s = null;
        const hh = i => String(Math.floor(i / 2)).padStart(2, "0") + ":" + (i % 2 ? "30" : "00");
        for (let i = 0; i <= bits.length; i++) {
            const blocked = i < bits.length && bits[i] === "0";
            if (blocked && s === null) s = i;
            if (!blocked && s !== null) { out.push(`${hh(s)}–${i === 48 ? "24:00" : hh(i)}`); s = null; }
        }
        return out.join(", ");
    },

    // Chỉ các thay đổi THẬT: bỏ trường mà giá trị cũ và mới hiển thị giống hệt nhau
    // (vd nhật ký cũ "Lịch tuần: cả tuần được dùng → cả tuần được dùng")
    realChanges(ch) {
        return Object.entries(ch || {}).filter(([k, v]) =>
            v && typeof v === "object" && OGK.fmtPolicyValue(k, v.old) !== OGK.fmtPolicyValue(k, v.new));
    },

    fmtPolicyValue(field, v) {
        if (v == null || v === "") return "(trống)";
        if (field === "category_budgets" && typeof v === "object" && !Array.isArray(v)) {
            const e = Object.entries(v);
            return e.length ? e.map(([c, m]) => `${OGK.CAT_VI[c] || c} ${m} phút`).join(", ") : "(không)";
        }
        if ((field === "blocked_categories" || field === "quota_exempt_categories") && Array.isArray(v))
            return v.length ? v.map(c => OGK.CAT_VI[c] || c).join(", ") : "(không)";
        if (field === "schedule" && typeof v === "object") {
            const parts = Object.entries(v).map(([d, b]) => [d, OGK.blockedRanges(b)]).filter(([, r]) => r);
            return parts.length ? "chặn " + parts.map(([d, r]) => `${OGK.DAY_VI[d] || d} ${r}`).join("; ") : "cả tuần được dùng";
        }
        if ((field === "blocked_app_hashes" || field === "allowed_app_hashes") && typeof v === "object") {
            const e = Object.entries(v);
            return e.length ? e.map(([k, h]) => `${k} (${String(h).slice(0, 8)}…)`).join(", ") : "(trống)";
        }
        if (Array.isArray(v)) return v.length ? v.join(", ") : "(trống)";
        if (v === true) return "bật";
        if (v === false) return "tắt";
        if (typeof v === "object") return JSON.stringify(v);
        return String(v) + (/minutes/.test(field) ? " phút" : "");
    },

    toast(msg, kind = "ok") {
        let el = document.getElementById("ogk-toast");
        if (!el) {
            el = document.createElement("div");
            el.id = "ogk-toast";
            el.setAttribute("role", "status");
            document.body.appendChild(el);
        }
        el.className = "toast toast-" + kind;
        el.textContent = msg;
        el.style.display = "block";
        clearTimeout(el._t);
        el._t = setTimeout(() => (el.style.display = "none"), 4000);
    },

    /* Biểu đồ cột 1 chuỗi (SVG, không thư viện ngoài).
     * rows: [{label, value}], opts: {fmt, horizontal, height, emptyText}
     * Có tooltip khi rê chuột + nút "Xem dạng bảng" (truy cập không cần màu). */
    barChart(el, rows, opts = {}) {
        const fmt = opts.fmt || (v => String(v));
        el._ogkChart = [rows, opts];  // vẽ lại khi đổi kích thước cửa sổ
        el.innerHTML = "";
        el.classList.add("viz-root");
        if (!rows || !rows.length || rows.every(r => !r.value)) {
            el.innerHTML = `<p class="muted">${OGK.escapeHtml(opts.emptyText || "Chưa có dữ liệu")}</p>`;
            return;
        }
        const max = Math.max(...rows.map(r => Number(r.value) || 0)) || 1;
        const tip = document.createElement("div");
        tip.className = "viz-tip";
        const NS = "http://www.w3.org/2000/svg";
        const svg = document.createElementNS(NS, "svg");
        svg.setAttribute("role", "img");
        svg.setAttribute("aria-label", opts.title || "Biểu đồ");
        // viewBox = đúng bề rộng thật → chữ luôn 12px, không phóng/thu theo thẻ
        const W = Math.max(280, Math.round(el.clientWidth || 640));
        if (opts.horizontal) {
            const rowH = 26, labelW = Math.min(170, Math.round(W * 0.34)), H = rows.length * rowH + 4;
            svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
            rows.forEach((r, i) => {
                const y = i * rowH + 4, w = Math.max(2, (W - labelW - 90) * (r.value / max));
                const t = document.createElementNS(NS, "text");
                t.setAttribute("x", labelW - 8); t.setAttribute("y", y + 14);
                t.setAttribute("text-anchor", "end"); t.setAttribute("class", "viz-label");
                t.textContent = String(r.label).slice(0, Math.floor(labelW / 7));
                const bar = document.createElementNS(NS, "rect");
                bar.setAttribute("x", labelW); bar.setAttribute("y", y + 2);
                bar.setAttribute("width", w); bar.setAttribute("height", rowH - 8);
                bar.setAttribute("rx", 4); bar.setAttribute("class", "viz-bar");
                const v = document.createElementNS(NS, "text");
                v.setAttribute("x", labelW + w + 6); v.setAttribute("y", y + 14);
                v.setAttribute("class", "viz-value"); v.textContent = fmt(r.value);
                const hit = document.createElementNS(NS, "rect");
                hit.setAttribute("x", 0); hit.setAttribute("y", y); hit.setAttribute("width", W);
                hit.setAttribute("height", rowH); hit.setAttribute("fill", "transparent");
                OGK._hover(hit, tip, el, `${r.label}: ${fmt(r.value)}`, bar);
                svg.append(t, bar, v, hit);
            });
        } else {
            const H = opts.height || 200, padB = 24, padT = 18, n = rows.length;
            const slot = W / n, bw = Math.max(4, Math.min(48, slot - 2));
            svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
            const base = document.createElementNS(NS, "line");
            base.setAttribute("x1", 0); base.setAttribute("x2", W);
            base.setAttribute("y1", H - padB); base.setAttribute("y2", H - padB);
            base.setAttribute("class", "viz-axis");
            svg.append(base);
            const every = Math.ceil(n / Math.max(2, Math.floor(W / 64)));
            rows.forEach((r, i) => {
                const h = (H - padB - padT) * ((Number(r.value) || 0) / max);
                const x = i * slot + (slot - bw) / 2;
                const bar = document.createElementNS(NS, "path");
                const y0 = H - padB, y1 = y0 - Math.max(h, r.value ? 2 : 0), rr = Math.min(4, bw / 2, h);
                // đầu cột bo 4px, chân cột vuông trên đường đáy
                bar.setAttribute("d", `M${x},${y0} V${y1 + rr} Q${x},${y1} ${x + rr},${y1} H${x + bw - rr} Q${x + bw},${y1} ${x + bw},${y1 + rr} V${y0} Z`);
                bar.setAttribute("class", "viz-bar");
                svg.append(bar);
                if (i % every === 0 || i === n - 1) {
                    const t = document.createElementNS(NS, "text");
                    t.setAttribute("x", x + bw / 2); t.setAttribute("y", H - 6);
                    t.setAttribute("text-anchor", "middle"); t.setAttribute("class", "viz-label");
                    t.textContent = r.short || r.label;
                    svg.append(t);
                }
                const hit = document.createElementNS(NS, "rect");
                hit.setAttribute("x", i * slot); hit.setAttribute("y", 0);
                hit.setAttribute("width", slot); hit.setAttribute("height", H);
                hit.setAttribute("fill", "transparent");
                OGK._hover(hit, tip, el, `${r.label}: ${fmt(r.value)}`, bar);
                svg.append(hit);
            });
            // chỉ ghi nhãn giá trị lớn nhất (nhãn chọn lọc)
            const iMax = rows.findIndex(r => Number(r.value) === max);
            const t = document.createElementNS(NS, "text");
            t.setAttribute("x", iMax * slot + slot / 2); t.setAttribute("y", padT - 4);
            t.setAttribute("text-anchor", "middle"); t.setAttribute("class", "viz-value");
            t.textContent = fmt(max);
            svg.append(t);
        }
        const wrap = document.createElement("div");
        wrap.className = "viz-wrap";
        wrap.append(svg, tip);
        const tbl = document.createElement("table");
        tbl.className = "data-table viz-table";
        tbl.style.display = "none";
        tbl.innerHTML = `<thead><tr><th>${OGK.escapeHtml(opts.labelHeader || "Mục")}</th><th>${OGK.escapeHtml(opts.valueHeader || "Giá trị")}</th></tr></thead><tbody>` +
            rows.map(r => `<tr><td>${OGK.escapeHtml(r.label)}</td><td>${OGK.escapeHtml(fmt(r.value))}</td></tr>`).join("") + "</tbody>";
        const btn = document.createElement("button");
        btn.type = "button"; btn.className = "link-btn"; btn.textContent = "Xem dạng bảng";
        btn.onclick = () => {
            const show = tbl.style.display === "none";
            tbl.style.display = show ? "table" : "none";
            wrap.style.display = show ? "none" : "block";
            btn.textContent = show ? "Xem biểu đồ" : "Xem dạng bảng";
        };
        el.append(wrap, tbl, btn);
    },

    _hover(hit, tip, root, text, mark) {
        hit.addEventListener("mousemove", e => {
            const box = root.getBoundingClientRect();
            tip.textContent = text;
            tip.style.display = "block";
            tip.style.left = Math.min(e.clientX - box.left + 12, box.width - 180) + "px";
            tip.style.top = (e.clientY - box.top - 28) + "px";
            mark.classList.add("viz-hot");
        });
        hit.addEventListener("mouseleave", () => { tip.style.display = "none"; mark.classList.remove("viz-hot"); });
    },
};

// Đổi kích thước cửa sổ → vẽ lại biểu đồ theo bề rộng mới
window.addEventListener("resize", () => {
    clearTimeout(OGK._rz);
    OGK._rz = setTimeout(() => document.querySelectorAll(".viz-root").forEach(el => {
        if (el._ogkChart && el.querySelector(".viz-wrap") && el.querySelector(".viz-wrap").style.display !== "none")
            OGK.barChart(el, ...el._ogkChart);
    }), 200);
});

// Đăng xuất: thu hồi phiên phía server (POST + CSRF)
document.addEventListener("click", async e => {
    const a = e.target.closest("#logout-btn");
    if (!a) return;
    e.preventDefault();
    try { await OGK.fetch("/api/auth/logout", { method: "POST" }); } catch (err) { /* bỏ qua */ }
    location.href = "/login";
});
