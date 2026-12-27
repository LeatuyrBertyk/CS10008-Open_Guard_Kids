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
            const err = new Error(msg);
            err.status = r.status;
            throw err;
        }
        return data;
    },

    formatDate(iso) {
        if (!iso) return "?";
        const s = /[zZ]|[+-]\d\d:\d\d$/.test(iso) ? iso : iso + "Z"; // server lưu UTC
        return new Date(s).toLocaleString("vi-VN");
    },

    minutes(m) {
        const raw = Number(m) || 0;
        if (raw > 0 && raw < 1) return "< 1 phút";  // dùng vài giây: không hiện "0 phút"
        m = Math.round(raw);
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
        allowed_domains: "Tên miền luôn cho phép", domain_categories: "Trang bố mẹ tự xếp nhóm", school_url: "Trang web của trường", schedule: "Lịch tuần", bedtime_start: "Giờ ngủ từ",
        bedtime_end: "Giờ ngủ đến", blocked_categories: "Nhóm bị chặn", safesearch_enabled: "SafeSearch",
        app_allowlist_mode: "Chế độ chỉ cho phép ứng dụng trong danh sách", allowed_apps: "Ứng dụng được phép",
        allowed_app_hashes: "Mã băm ứng dụng được phép", category_budgets: "Ngân sách theo nhóm",
        quota_exempt_categories: "Nhóm không trừ vào hạn mức",
        app_budgets: "Giới hạn riêng từng ứng dụng",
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
        if (field === "app_budgets" && typeof v === "object" && !Array.isArray(v)) {
            const e = Object.entries(v);
            return e.length ? e.map(([a, m]) => `${a} ${m} phút`).join(", ") : "(không)";
        }
        if (field === "domain_categories" && typeof v === "object")
            return OGK.siteGroupText(v) || "(không)";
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

    /* ---------- Trang web thuộc nhóm nào ---------- */
    // {"slither.io": "games"} → "slither.io → Trò chơi"
    siteGroupText(own) {
        return Object.entries(own || {}).map(([d, c]) => `${d} → ${OGK.CAT_VI[c] || c}`).join(", ");
    },

    // Nhóm bố mẹ xếp cho trang hoặc tên miền cha gần nhất của nó; null nếu không xếp
    ownGroup(host, own) {
        const d = Object.keys(own || {}).filter(r => host === r || host.endsWith("." + r)).sort((a, b) => b.length - a.length)[0];
        return d ? own[d] : null;
    },

    // Nhóm của trang theo luật p và trang có đang bị chặn không. info: trả lời của
    // /api/policies/site-group. Thứ tự như bộ lọc trên máy con (agent/dns_proxy.py: decide),
    // không tính lúc máy khóa
    siteStatus(info, p) {
        const under = r => info.domain === r || info.domain.endsWith("." + r);
        const own = OGK.ownGroup(info.domain, p.domain_categories), cat = own || info.category;
        let school = "";
        try { school = new URL(/:\/\//.test(p.school_url) ? p.school_url : "https://" + p.school_url).hostname.replace(/^www\./, ""); }
        catch (e) { /* chưa nhập trang trường */ }
        const is = (blocked, why) => ({ cat, label: OGK.CAT_VI[cat] || cat, byParent: !!own, blocked, why });
        if (info.always_open) return is(false, "luôn vào được (trang khẩn cấp, trường học, cơ quan nhà nước)");
        if (p.school_url && school && under(school)) return is(false, "luôn vào được (trang web của trường)");
        if ((p.allowed_domains || []).some(under)) return is(false, "vào được, vì có trong danh sách luôn cho phép");
        if ((p.blocked_domains || []).some(under)) return is(true, "đang bị chặn, vì có trong danh sách chặn thêm");
        if ((p.blocked_categories || []).includes(cat)) return is(true, "đang bị chặn, vì nhóm này bị chặn");
        return is(false, "vào được, vì nhóm này không bị chặn");
    },

    // Danh sách của 6 nhóm trong thẻ <details>, dựng mỗi lần mở. getOwn: {tên miền: nhóm} bố mẹ xếp
    siteGroupLists(details, getOwn) {
        let groups = null;
        details.addEventListener("toggle", async () => {
            const box = details.querySelector("[data-lists]");
            if (!details.open) return;
            try {
                groups = groups || (await OGK.json("/api/policies/site-groups")).groups;
                const own = getOwn() || {};
                const line = (what, names) => names.length
                    ? `<p><b>${what} (${names.length}):</b> ${names.map(OGK.escapeHtml).join(", ")}</p>` : "";
                box.innerHTML = groups.map(g => `<h4>${OGK.escapeHtml(g.label)}</h4>`
                    + (g.note ? `<p class="muted">${OGK.escapeHtml(g.note)}</p>` : "")
                    + line("Bố mẹ xếp", Object.keys(own).filter(d => own[d] === g.key))
                    + line("Trang web", g.domains.filter(d => (OGK.ownGroup(d, own) || g.key) === g.key && !own[d]))
                    + line("Ứng dụng", g.apps)).join("");
            } catch (e) {
                box.innerHTML = `<p class="muted">Không tải được danh sách: ${OGK.escapeHtml(e.message)}</p>`;
            }
        });
    },

    /* Biểu tượng SVG từ sprite /static/icons.svg (không dùng emoji) */
    icon(name, cls = "ico") {
        return `<svg class="${cls}" aria-hidden="true"><use href="/static/icons.svg#${name}"></use></svg>`;
    },

    /* Mỗi con một màu avatar cố định (theo tên), chữ trắng đủ tương phản */
    AVATAR: ["#8764b8", "#038387", "#c43e1c", "#4f6bed", "#986f0b", "#c239b3", "#00666d", "#5c2e91"],
    avatarColor(name) {
        let h = 0;
        for (const ch of String(name || "")) h = (h * 31 + ch.codePointAt(0)) >>> 0;
        return OGK.AVATAR[h % OGK.AVATAR.length];
    },
    avatar(name, cls = "avatar") {
        const ini = String(name || "?").trim().split(/\s+/).pop().slice(0, 1).toUpperCase();
        return `<span class="${cls}" style="--avatar:${OGK.avatarColor(name)}" aria-hidden="true">${OGK.escapeHtml(ini)}</span>`;
    },

    /* Biểu đồ 7 ngày nhỏ trên thẻ của con: cột hôm nay đậm, vạch đứt = hạn mức hôm nay.
     * week: [{date: "YYYY-MM-DD", minutes}], quota: số phút | null */
    weekChart(el, week, quota) {
        const NS = "http://www.w3.org/2000/svg";
        // viewBox = đúng bề rộng thật: chữ giữ 11px, không phóng theo thẻ
        const W = Math.max(240, Math.round(el.clientWidth || 300)), H = 88, padB = 18, padT = 6, n = week.length || 7;
        const vals = week.map(d => Number(d.minutes) || 0);
        const max = Math.max(1, quota || 0, ...vals) * 1.05;
        const slot = W / n, bw = Math.min(28, slot * 0.5);
        const y = v => H - padB - (H - padB - padT) * (v / max);
        const dayVi = ["CN", "T2", "T3", "T4", "T5", "T6", "T7"];
        const desc = "7 ngày gần nhất: " + week.map((d, i) =>
            `${i === n - 1 ? "hôm nay" : d.date.slice(8) + "/" + d.date.slice(5, 7)} ${OGK.minutes(vals[i])}`).join(", ")
            + (quota != null ? `. Hạn mức hôm nay ${OGK.minutes(quota)}` : "");
        let s = `<div class="wk-caption"><span>7 ngày qua</span>${quota != null && quota > 0
            ? `<span class="wk-key"><svg width="18" height="6" aria-hidden="true"><line class="wk-ref" x1="0" x2="18" y1="3" y2="3"/></svg>hạn mức hôm nay ${OGK.escapeHtml(OGK.minutes(quota))}</span>` : ""}</div>`;
        s += `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="${OGK.escapeHtml(desc)}" xmlns="${NS}">`;
        s += `<line class="wk-axis" x1="0" x2="${W}" y1="${H - padB}" y2="${H - padB}"/>`;
        week.forEach((d, i) => {
            const today = i === n - 1, v = vals[i], x = i * slot + (slot - bw) / 2;
            const h = Math.max(v ? 2 : 0, H - padB - y(v)), r = Math.min(3, bw / 2, h), b0 = H - padB;
            if (h) s += `<path class="wk-bar${today ? " today" : ""}" d="M${x},${b0} V${b0 - h + r} Q${x},${b0 - h} ${x + r},${b0 - h} H${x + bw - r} Q${x + bw},${b0 - h} ${x + bw},${b0 - h + r} V${b0} Z"><title>${OGK.escapeHtml(OGK.minutes(v))}</title></path>`;
            const wd = new Date(d.date + "T12:00:00").getDay();
            s += `<text class="wk-label${today ? " today" : ""}" x="${x + bw / 2}" y="${H - 4}" text-anchor="middle">${today ? "Nay" : dayVi[wd]}</text>`;
        });
        if (quota != null && quota > 0) {
            const qy = Math.round(y(quota)) + 0.5;
            s += `<line class="wk-ref" x1="0" x2="${W}" y1="${qy}" y2="${qy}"/>`;
        }
        el.innerHTML = s + "</svg>";
        el._ogkWeek = [week, quota];
    },

    /* "1 giờ 4 phút / 1 giờ 30 phút hôm nay · Còn 26 phút" + thanh tiến độ.
     * Cam khi đã dùng >= 80%, đỏ khi hết giờ. leftWho: "Em còn" cho trang của con. */
    usageMeter(used, q, leftWho = "Còn") {
        used = Number(used) || 0;
        const esc = OGK.escapeHtml;
        if (q == null) return `<div class="usage-line"><span><span class="usage-num">${esc(OGK.minutes(used))}</span>
            <span class="usage-of">hôm nay</span></span></div>`;
        const left = q - used, ratio = q > 0 ? used / q : 1;
        const level = left <= 0 ? "over" : ratio >= 0.8 ? "warn" : "";
        const leftText = left <= 0 ? "Đã hết giờ hôm nay" : `${leftWho} ${OGK.minutes(left)}`;
        return `<div class="usage">
            <div class="usage-line"><span><span class="usage-num">${esc(OGK.minutes(used))}</span>
                <span class="usage-of">/ ${esc(OGK.minutes(q))} hôm nay</span></span>
                <span class="usage-left ${level}">${esc(leftText)}</span></div>
            <div class="meter" role="meter" aria-valuemin="0" aria-valuemax="${q}" aria-valuenow="${Math.min(used, q)}"
                aria-label="${esc(`Đã dùng ${OGK.minutes(used)} trên hạn mức ${OGK.minutes(q)}`)}">
                <div class="meter-fill ${level}" style="width:${Math.min(100, Math.round(ratio * 100))}%"></div></div>
        </div>`;
    },

    /* "vừa xong", "12 phút trước", "hôm qua 21:30", "28/11 08:15" */
    ago(iso) {
        if (!iso) return "";
        const t = new Date(/[zZ]|[+-]\d\d:\d\d$/.test(iso) ? iso : iso + "Z"), now = new Date();
        const min = Math.round((now - t) / 60000);
        const hm = t.toLocaleTimeString("vi-VN", { hour: "2-digit", minute: "2-digit" });
        if (min < 1) return "vừa xong";
        if (min < 60) return `${min} phút trước`;
        const day = d => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
        const dd = Math.round((day(now) - day(t)) / 86400000);
        if (dd === 0) return `hôm nay ${hm}`;
        if (dd === 1) return `hôm qua ${hm}`;
        return `${t.getDate()}/${t.getMonth() + 1} ${hm}`;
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
        let valueLabel = null;  // nhãn giá trị lớn nhất của biểu đồ cột đứng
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
                bar.setAttribute("class", "viz-bar" + (opts.highlightLast && i === n - 1 ? " viz-today" : ""));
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
            // vạch đứt tham chiếu (vd hạn mức mỗi ngày)
            if (opts.refLine && opts.refLine.value > 0 && opts.refLine.value <= max * 1.001) {
                const ry = H - padB - (H - padB - padT) * (opts.refLine.value / max);
                const ln = document.createElementNS(NS, "line");
                ln.setAttribute("x1", 0); ln.setAttribute("x2", W);
                ln.setAttribute("y1", ry); ln.setAttribute("y2", ry);
                ln.setAttribute("class", "viz-ref");
                const lt = document.createElementNS(NS, "text");
                lt.setAttribute("x", W); lt.setAttribute("y", ry - 4);
                lt.setAttribute("text-anchor", "end"); lt.setAttribute("class", "viz-label");
                lt.textContent = opts.refLine.label || "";
                svg.append(ln, lt);
            }
            // chỉ ghi nhãn giá trị lớn nhất (nhãn chọn lọc)
            const iMax = rows.findIndex(r => Number(r.value) === max);
            const t = document.createElementNS(NS, "text");
            t.setAttribute("x", iMax * slot + slot / 2); t.setAttribute("y", padT - 4);
            t.setAttribute("text-anchor", "middle"); t.setAttribute("class", "viz-value");
            t.textContent = fmt(max);
            svg.append(t);
            valueLabel = { t, cx: iMax * slot + slot / 2, W };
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
        btn.type = "button"; btn.className = "link-btn";
        // Nhớ lựa chọn trên thẻ chứa: trang tự tải lại dữ liệu mỗi phút là vẽ lại biểu đồ
        const showAs = table => {
            el._ogkTable = table;
            tbl.style.display = table ? "table" : "none";
            wrap.style.display = table ? "none" : "block";
            btn.textContent = table ? "Xem biểu đồ" : "Xem dạng bảng";
        };
        btn.onclick = () => showAs(!el._ogkTable);
        el.append(wrap, tbl, btn);
        // U7: nhãn giá trị trên cột sát mép (vd "2 giờ 20 phút" ở cột cuối, màn 390px)
        // bị cắt → đo độ dài thật rồi kéo vào trong, căn theo mép đó
        if (valueLabel) {
            const { t, cx, W } = valueLabel;
            let len = 0;
            try { len = t.getComputedTextLength(); } catch (e) { len = 0; }
            if (len && cx - len / 2 < 2) {
                t.setAttribute("x", 2); t.setAttribute("text-anchor", "start");
            } else if (len && cx + len / 2 > W - 2) {
                t.setAttribute("x", W - 2); t.setAttribute("text-anchor", "end");
            }
        }
        showAs(!!el._ogkTable);  // sau khi đo: phần tử đang ẩn thì không đo được độ dài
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
    setTimeout(() => document.querySelectorAll(".week-chart").forEach(el => {
        if (el._ogkWeek) OGK.weekChart(el, ...el._ogkWeek);
    }), 220);
});

// Số yêu cầu đang chờ trên thanh điều hướng (chỉ tài khoản bố mẹ có ô này)
OGK.refreshPending = async () => {
    const el = document.getElementById("nav-pending");
    if (!el) return;
    try {
        const r = await OGK.json("/api/requests?status=pending&page=1&page_size=1");
        const n = (r.page_info && r.page_info.total) || 0;
        el.textContent = n > 99 ? "99+" : String(n);
        el.hidden = n === 0;
        el.setAttribute("aria-label", `${n} yêu cầu đang chờ`);
    } catch (e) { el.hidden = true; }
};
OGK.refreshPending();
setInterval(OGK.refreshPending, 30000);

// Đăng xuất: thu hồi phiên phía server (POST + CSRF)
document.addEventListener("click", async e => {
    const a = e.target.closest("#logout-btn");
    if (!a) return;
    e.preventDefault();
    try { await OGK.fetch("/api/auth/logout", { method: "POST" }); } catch (err) { /* bỏ qua */ }
    location.href = "/login";
});
