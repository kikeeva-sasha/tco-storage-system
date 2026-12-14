"use strict";
const $ = s => document.querySelector(s),
    main = $("main"),
    dialog = $("dialog"),
    editor = $("#editor");
const esc = x => String(x ?? "").replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;").replaceAll('"', "&quot;").replaceAll("'", "&#39;");
const fmt = (x, d = 2) => Number(x).toLocaleString("ru-RU", {
    maximumFractionDigits: d
});
const rub = x => fmt(x) + " ₽",
    pct = x => fmt(x * 100) + " %",
    date = x => new Date(x + "Z").toLocaleString("ru-RU");
const roles = {
        admin: "Администратор",
        analyst: "Аналитик",
        user: "Пользователь"
    },
    types = {
        local: "Локальное",
        cloud: "Облачное"
    };
let me, defaults, page = "home",
    register = false,
    timer, selected, ownerId;
const admin = () => me.role === "admin";

function toast(message) {
    if (dialog.open) {
        $("#error").textContent = message;
        return
    }
    $("#toast").textContent = message;
    $("#toast").hidden = false;
    clearTimeout(timer);
    timer = setTimeout(() => $("#toast").hidden = true, 5000);
}

function exit() {
    dialog.close();
    $("#shell").hidden = true;
    $("#auth").hidden = false;
    me = null;
    selected = null;
    ownerId = null;
    page = "home";
    main.innerHTML = "";
    $("#login").reset()
}
async function api(url, method = "GET", data, optional = false) {
    const r = await fetch(url, {
        method,
        headers: {
            "Content-Type": "application/json"
        },
        body: JSON.stringify(data)
    });
    if (r.status === 204) return;
    if (optional && [401, 404].includes(r.status)) return null;
    const obj = await r.json();
    if (!r.ok) {
        if (r.status === 401 && me) exit();
        throw Error(obj.detail || "Операция не выполнена");
    }
    return obj
}
window.addEventListener("unhandledrejection", e => toast(e.reason.message === "Failed to fetch" ? "Сервер недоступен. Проверьте запуск программы." : e.reason.message));
$("#switch").onclick = () => {
    register = !register;
    $("#welcome").textContent = register ? "Регистрация" : "Вход в систему";
    $("#hint").textContent = register ? "Логин от 3 символов без пробелов." : "Войдите, чтобы открыть свои сценарии.";
    $("#sign").textContent = register ? "Зарегистрироваться" : "Войти";
    $("#switch").textContent = register ? "Уже есть аккаунт? Войти" : "Создать аккаунт";
};
$("#login").onsubmit = async e => {
    e.preventDefault();
    const data = Object.fromEntries(new FormData(e.target));
    if (register) {
        await api("/auth/register", "POST", data);
        $("#switch").click()
    }
    me = await api("/auth/login", "POST", data);
    await start()
};
$("#exit").onclick = async () => {
    await api("/auth/logout", "POST");
    exit()
};
const btn = (text, action, cl = "") => `<button type="button" class="${cl}" data-action="${esc(action)}">${esc(text)}</button>`;
const card = (title, body) => `<section class="card stack"><h2>${esc(title)}</h2>${body}</section>`;
const row = (a, b = "") => `<div class="row">${a}<div class="actions">${b}</div></div>`;
const table = (heads, rows) => `<div class="scroll"><table><thead><tr>${heads.map(h=>`<th>${esc(h)}</th>`).join("")}</tr></thead><tbody>${rows.map(r=>`<tr>${r.map(c=>`<td>${c}</td>`).join("")}</tr>`).join("")}</tbody></table>${rows.length?"":"<p>Записей пока нет.</p>"}</div>`;

function input(name, label, value = "", type = "text", attrs = "required") {
    return `<label>${esc(label)}<input name="${name}" type="${type}" value="${esc(value)}" ${attrs}></label>`
}
const num = (n, l, v, min = 0, max = 1e9, step = "any") => input(n, l, v, "number", `required min="${min}" max="${max}" step="${step}"`);

function select(name, options, value, label) {
    const el = `<select name="${name}" aria-label="${esc(label||name)}">${Object.entries(options).map(([v,t])=>`<option value="${esc(v)}" ${String(value)===v?"selected":""}>${esc(t)}</option>`).join("")}</select>`;
    return label ? `<label>${esc(label)}${el}</label>` : el
}

function edit(title, fields, save, submit = "Сохранить") {
    editor.innerHTML = row(`<h2>${esc(title)}</h2>`, btn("Закрыть", "close", "link")) + `<div class="fields">${fields}</div><p class="error" id="error" role="alert"></p><button class="primary">${submit}</button>`;
    editor.onsubmit = async e => {
        e.preventDefault();
        const button = editor.querySelector(".primary");
        button.disabled = true;
        try {
            const after = await save(Object.fromEntries(new FormData(editor)));
            dialog.close();
            if (after) await after()
        } finally {
            button.disabled = false
        }
    };
    dialog.showModal()
}
let actions = {};
document.addEventListener("click", async e => {
    const b = e.target.closest("[data-action]");
    if (!b) return;
    const [key, id] = b.dataset.action.split(":");
    if (key === "close") return dialog.close();
    b.disabled = true;
    try {
        if (key === "nav") await go(id);
        else await actions[key](Number(id))
    } finally {
        b.disabled = false
    }
});
async function start() {
    defaults = await api("/about");
    ownerId = me.id;
    $("#account").innerHTML = `${esc(me.username)}<small>${roles[me.role]}</small>`;
    $("#auth").hidden = true;
    $("#shell").hidden = false;
    await go("home")
}
async function go(name) {
    page = name;
    actions = {};
    const menu = {
        home: "Обзор",
        list: "Сценарии",
        files: "Данные",
        ...(admin() ? {
            users: "Пользователи",
            log: "Журнал"
        } : {}),
        ...(me.role !== "user" ? {
            settings: "Настройки"
        } : {}),
        about: "Об авторе"
    };
    $("nav").innerHTML = Object.entries(menu).map(([k, v]) => btn(v, "nav:" + k, k === name ? "active" : "")).join("");
    await ({
        home: dashboard,
        list: listing,
        files: inventory,
        users: accounts,
        log: audit,
        settings: settingsPage,
        about
    })[name]();
}

function scenarioForm(s = {}) {
    edit(s.id ? "Изменить сценарий" : "Новый сценарий",
        input("name", "Название", s.name || "Новый расчёт", "text", "required maxlength=200") +
        num("data_volume_gb", "Начальный объём, ГБ", s.data_volume_gb ?? 5000) +
        num("storage_period_months", "Срок хранения, мес.", s.storage_period_months ?? 36, 1, 600, 1) +
        num("growth_rate", "Рост в месяц, %", +(Number(s.growth_rate ?? .02) * 100).toFixed(4), 0, 100) +
        num("excess_share", "Кандидаты на очистку, %", +(Number(s.excess_share ?? 0) * 100).toFixed(7), 0, 100) +
        '<small>Объём и долю можно перенести из раздела «Данные». При изменении нужен новый расчёт.</small>', async d => {
            d.growth_rate = (+d.growth_rate / 100).toFixed(6);
            d.excess_share = (+d.excess_share / 100).toFixed(9);
            selected = (await api("/scenarios" + (s.id ? "/" + s.id : ""), s.id ? "PUT" : "POST", d)).id;
            return () => go("home")
        })
}
async function destroy(url, text, after) {
    if (!confirm(text)) return;
    await api(url + (url.includes("?") ? "&" : "?") + "confirm=true", "DELETE");
    await after()
}
async function listing() {
    const list = await api("/scenarios");
    main.innerHTML = row("<h1>Сценарии</h1>", btn("+ Новый сценарий", "new", "primary")) + `<section class="card stack"><input id="search" placeholder="Поиск по названию или номеру владельца"><div id="rows"></div></section>`;

    function render() {
        const q = $("#search").value.toLowerCase();
        $("#rows").innerHTML = table(["Название", "Владелец", "Объём, ГБ", "Срок", "Рост", "Создан", "Действия"], list.filter(s => (s.name + " " + s.user_id).toLowerCase().includes(q)).map(s => [btn(s.name, "open:" + s.id, "link"), "№ " + s.user_id, fmt(s.data_volume_gb, 9), s.storage_period_months + " мес.", pct(s.growth_rate), date(s.created_at), btn("Изменить", "edit:" + s.id) + btn("Удалить", "delete:" + s.id, "danger")]))
    }
    $("#search").oninput = render;
    render();
    actions = {
        new: () => scenarioForm(),
        open: id => {
            selected = id;
            return go("home")
        },
        edit: id => scenarioForm(list.find(x => x.id === id)),
        delete: id => destroy("/scenarios/" + id, "Удалить сценарий со всеми результатами?", listing)
    }
}

function tariff(type, s) {
    const o = s.options.find(x => x.storage_type === type) || {},
        local = type === "local";
    const f = (k, l, v = 0) => num(k, l, o[k] ?? v);
    const fields = local ? f("equipment_cost", "Оборудование, ₽", 240000) + num("depreciation_months", "Амортизация, мес. (0 — покупка)", o.depreciation_months ?? 0, 0, 600, 1) + f("power_watts", "Мощность, Вт", 250) + f("tariff_electricity", "Электричество, ₽/кВт·ч", defaults.tariff_electricity) + f("electricity_cost", "Доплата за питание, ₽/мес.") : f("cloud_price_per_gb_month", "Хранение, ₽/ГБ в месяц", defaults.cloud_price_per_gb_month);
    edit(types[type] + " хранилище", fields + f("storage_cost", "Фиксированная плата, ₽/мес.") + f("maintenance_cost", "Обслуживание, ₽/мес.", local ? 2500 : 0) + f("backup_cost", "Копирование, ₽/мес.", local ? 1000 : 500) + f("data_transfer_cost", "Связь, ₽/мес.") + num("egress_share", "Исходящий трафик, % объёма", +(100 * Number(o.egress_share ?? (local ? 0 : .1))).toFixed(4), 0, 100) + f("price_per_gb_out", "Передача, ₽/ГБ", local ? 0 : 1) + num("kwh_per_gb_month", "Удельная энергия, кВт·ч/ГБ в месяц", o.kwh_per_gb_month ?? (local ? 0 : .005), 0, 100), async d => {
        d.storage_type = type;
        d.egress_share = (d.egress_share / 100).toFixed(6);
        await api(`/scenarios/${s.id}/options` + (o.id ? "/" + o.id : ""), o.id ? "PUT" : "POST", d);
        return dashboard
    })
}
const colors = ["#087c6c", "#6366cf", "#e3ac47", "#6cbdd3", "#cb7961", "#91a75e"];
const labels = {
    equipment: "Оборудование",
    storage: "Хранение",
    electricity: "Электричество",
    maintenance: "Обслуживание",
    backup: "Копирование",
    transfer: "Передача"
};

function plot(id, data, extra = {}) {
    Plotly.newPlot(id, data, {
        font: {
            family: "Segoe UI, Arial",
            color: "#53696d",
            size: 12
        },
        colorway: colors,
        margin: {
            l: 65,
            t: 16,
            r: 18,
            b: 56
        },
        legend: {
            orientation: "h",
            y: -.16
        },
        yaxis: {
            gridcolor: "#e5eded",
            rangemode: "tozero",
            automargin: true
        },
        xaxis: {
            showgrid: false,
            automargin: true
        },
        ...extra
    }, {
        responsive: true,
        displayModeBar: false,
        scrollZoom: false
    })
}
const chart = id => `<div class="chart" id="${id}"></div>`;
async function dashboard() {
    const list = await api("/scenarios");
    actions.new = () => scenarioForm();
    if (!list.length) {
        main.innerHTML = card("Первый расчёт", "<p>Задайте объём, срок и темп роста. Затем добавьте локальный и облачный варианты.</p>" + btn("+ Новый сценарий", "new", "primary"));
        return
    }
    selected = list.find(x => x.id === selected)?.id ?? list.find(x => x.user_id === me.id)?.id ?? list[0].id;
    const path = "/scenarios/" + selected;
    const report = await api(path + "/results", "GET", undefined, true);
    const s = report?.scenario || await api(path);
    let html = row("<h1>Стоимость хранения</h1>", select("scenario", Object.fromEntries(list.map(x => [x.id, x.name + (admin() ? " · №" + x.user_id : "")])), selected) + btn("+ Новый сценарий", "new", "primary"));
    html += row(`<div><h2>${esc(s.name)}</h2><p>${fmt(s.data_volume_gb,9)} ГБ · ${s.storage_period_months} мес. · рост ${pct(s.growth_rate)} в месяц</p></div>`, btn("Параметры", "edit") + btn("Рассчитать", "run", "primary"));
    const options = Object.keys(types).map(t => {
        const o = s.options.find(x => x.storage_type === t);
        return `<div class="card stack"><h3><span class="dot ${t}"></span>${types[t]} хранилище</h3><p>${o?(t==="local"?rub(o.equipment_cost)+" за оборудование · "+fmt(o.power_watts)+" Вт":rub(o.cloud_price_per_gb_month)+" за ГБ в месяц"):"Задайте параметры для расчёта."}</p><div class="actions">${btn(o?"Изменить":"Добавить",t)}${o?btn("Удалить","drop:"+o.id,"danger"):""}</div></div>`
    }).join("");
    if (report) {
        const {
            results: r,
            recommendation: a
        } = report;
        html += `<div class="grid three">` + r.map(x => `<div class="card"><span class="dot ${x.storage_type}"></span>${types[x.storage_type]} хранилище<div class="value">${rub(x.total_cost)}</div><small>${fmt(x.energy_consumption_kwh,6)} кВт·ч за весь срок</small></div>`).join("") + `<div class="card best"><p>${esc(a.message)}</p><div class="value">${rub(a.savings)}</div><small>Разница за ${s.storage_period_months} мес.</small></div></div>`;
        html += `<div class="grid split">${card("Накопленные затраты, ₽",chart("trend")+"<small>"+(r.length<2?"Для сравнения нужен второй вариант.":a.crossings.length?"Равенство или смена лидера · месяц "+a.crossings.join(", "):"На выбранном горизонте смены лидера нет.")+"</small>")}${card("Стоимость за весь срок, ₽",chart("totals"))}</div>`;
        html += `<div class="grid">${card("Структура затрат, ₽",chart("structure"))}${card("Расходы по месяцам, ₽",chart("monthly"))}</div>`;
        html += card("Сравнение вариантов", table(["Показатель", ...r.map(x => types[x.storage_type])], [...Object.entries(labels).map(([k, l]) => [l, ...r.map(x => rub(x.cost_breakdown[k]))]), ["<b>Итого</b>", ...r.map(x => rub(x.total_cost))],
            ["Энергия, кВт·ч", ...r.map(x => fmt(x.energy_consumption_kwh, 9))],
            ["Затраты на кандидатов", ...r.map(x => rub(x.impact.attributed_cost))],
            ["Их энергия, кВт·ч", ...r.map(x => fmt(x.impact.attributed_energy, 9))],
            ["Прогноз экономии при очистке", ...r.map(x => rub(x.impact.potential_saving))]
        ]) + row(`<small>Кандидаты на очистку — ${pct(s.excess_share)}. Расчёт от ${date(r[0].calculated_at)}.</small>`, `<a class="button" href="${path}/export">Скачать JSON ↓</a>`))
    }
    main.innerHTML = html + '<h2>Варианты хранения</h2><div class="grid">' + options + "</div>";
    $('[name=scenario]').onchange = e => {
        selected = +e.target.value;
        dashboard()
    };
    Object.assign(actions, {
        edit: () => scenarioForm(s),
        local: () => tariff("local", s),
        cloud: () => tariff("cloud", s),
        drop: id => destroy(path + "/options/" + id, "Удалить вариант и сбросить расчёт?", dashboard),
        run: async () => {
            await api(path + "/calculate", "POST");
            await dashboard();
            toast("Расчёт сохранён")
        }
    });
    if (!report) return;
    const r = report.results;
    const lines = k => r.map(x => ({
        type: "scatter",
        mode: "lines+markers",
        marker: {
            size: 4
        },
        line: {
            width: 3,
            color: colors[+(x.storage_type === "cloud")]
        },
        name: types[x.storage_type],
        x: x.monthly_costs.map(m => m.month),
        y: x.monthly_costs.map(m => +m[k]),
        hovertemplate: "Месяц %{x} · %{y:,.2f} ₽"
    }));
    plot("trend", lines("cumulative"), {
        shapes: report.recommendation.crossings.map(x => ({
            type: "line",
            x0: x,
            x1: x,
            yref: "paper",
            y0: 0,
            y1: 1,
            line: {
                dash: "dot",
                color: "#9c7d39"
            }
        }))
    });
    plot("monthly", lines("cost"));
    plot("totals", [{
        type: "bar",
        x: r.map(x => types[x.storage_type]),
        y: r.map(x => +x.total_cost),
        marker: {
            color: r.map(x => colors[+(x.storage_type === "cloud")])
        }
    }], {
        bargap: .42
    });
    plot("structure", Object.entries(labels).map(([k, l]) => ({
        type: "bar",
        name: l,
        x: r.map(x => types[x.storage_type]),
        y: r.map(x => +x.cost_breakdown[k])
    })), {
        barmode: "stack"
    })
}

async function accounts() {
    const users = await api("/users");
    main.innerHTML = row("<h1>Пользователи</h1>", btn("+ Добавить", "add", "primary")) + card("Учётные записи", table(["№", "Имя", "Роль", "Статус", "Создан", "Действия"], users.map(u => [u.id, esc(u.username), roles[u.role], u.is_active ? "Активен" : "Заблокирован", date(u.created_at), btn("Изменить", "edit:" + u.id) + (me.id === u.id ? "" : btn("Удалить", "delete:" + u.id, "danger"))])));

    function form(u = {}) {
        edit(u.id ? "Изменить профиль" : "Добавить пользователя", input("username", "Логин", u.username, "text", "required minlength=3 maxlength=100") + input("password", u.id ? "Новый пароль (необязательно)" : "Пароль", "", "password", (u.id ? "" : "required ") + "minlength=8 autocomplete=new-password") + select("role", roles, u.role || "user", "Роль") + select("is_active", {
            yes: "Активен",
            no: "Заблокирован"
        }, u.is_active === false ? "no" : "yes", "Статус"), async d => {
            d.is_active = d.is_active === "yes";
            if (!d.password) delete d.password;
            const result = await api("/users" + (u.id ? "/" + u.id : ""), u.id ? "PUT" : "POST", d);
            if (u.id === me.id) {
                me = result;
                $("#account").innerHTML = esc(me.username) + "<small>Администратор</small>";
                if (d.password) return exit
            }
            return accounts
        })
    }
    actions = {
        add: () => form(),
        edit: id => form(users.find(u => u.id === id)),
        delete: id => destroy("/users/" + id, "Удалить учётную запись?", accounts)
    }
}
async function audit() {
    const data = await api("/audit-log");
    main.innerHTML = "<h1>Журнал действий</h1>" + card("Последние события", table(["Время", "Пользователь", "Действие", "Объект", "№", "Подробности"], data.map(e => [date(e.created_at), esc(e.details.actor), esc(e.action), esc(e.entity), e.entity_id, esc(JSON.stringify(e.details))])))
}
const bio = {
    author: "ФИО",
    group: "Учебная группа",
    contact: "Контакт",
    experience: "Опыт работы",
    dates: "Даты начала и завершения"
};
async function about() {
    defaults = await api("/about");
    main.innerHTML = "<h1>Об авторе</h1>" + card(defaults.author, "<p>Финансовый университет при Правительстве Российской Федерации</p><h3>Система оценки совокупной стоимости владения локальным и облачным хранилищем</h3>" + Object.entries(bio).slice(1).map(([k, l]) => `<div><small>${l}</small><p>${esc(defaults[k]||"Не указано")}</p></div>`).join(""))
}
async function settingsPage() {
    const d = await api("/settings");
    main.innerHTML = row("<h1>Настройки</h1>", admin() ? btn("Изменить", "edit", "primary") : "") + card("Тарифы по умолчанию и архивирование", table(["Показатель", "Значение"], [
        ["Электричество за кВт·ч", rub(d.tariff_electricity)],
        ["Облако за ГБ в месяц", rub(d.cloud_price_per_gb_month)],
        ["Порог неактивности", d.dark_days + " дн."], ...Object.entries(d.retention).map(([k, v]) => [esc(k), v + " дн. до архива"])
    ])) + '<p>Правила применяются при открытии и изменении каталога. Тарифы подставляются в новые формы.</p>';
    actions.edit = () => edit("Настройки системы", num("tariff_electricity", "Электричество, ₽/кВт·ч", d.tariff_electricity) + num("cloud_price_per_gb_month", "Хранение, ₽/ГБ в месяц", d.cloud_price_per_gb_month) + num("dark_days", "Неактивность, дни", d.dark_days, 1, 36500, 1) + input("rules", "Категория=дни, через запятую", Object.entries(d.retention).map(x => x.join("=")).join(", "), "text", "") + Object.entries(bio).map(([k, l]) => input(k, l, d[k], "text", ["author", "experience"].includes(k) ? "required" : "")).join(""), async values => {
        values.retention = {};
        for (const rule of values.rules.split(",").filter(x => x.trim())) {
            const [k, v] = rule.split("=");
            if (!k.trim() || !Number.isInteger(+v) || +v < 1) throw Error("Пример правила — Документы=365");
            values.retention[k.trim()] = +v
        }
        delete values.rules;
        defaults = await api("/settings", "PUT", values);
        return settingsPage
    })
}
const flags = {
    duplicate: "Дубликат",
    version: "Старая версия",
    dark: "Без обращений",
    expired: "Истёк срок",
    anomaly: "Аномалия",
    missing: "Неполные поля",
    invalid: "Ошибка SHA-256"
};
async function inventory() {
    const q = "?uid=" + ownerId;
    const {
        items,
        stats: s,
        history,
        users,
        objects
    } = await api("/inventory" + q);
    const people = admin() ? await api("/users") : [me];
    const points = admin() ? await api("/backups" + q) : [];
    let html = row("<h1>Данные</h1>", (admin() ? select("owner", Object.fromEntries(people.map(u => [u.id, u.username])), ownerId) : "") + btn("Сканировать папку", "scan") + btn("В расчёт", "model", "primary"));
    html += `<p>Папка на сервере <b>data/inbox/${ownerId}</b> · до 500 файлов и 32 МиБ. В системе ${users} учётных записей и ${objects} объектов.</p>`;
    const stat = (l, v, h, cl = "") => `<div class="card ${cl}"><p>${l}</p><div class="value">${v}</div><small>${h}</small></div>`;
    html += '<div class="grid three">' + stat("Индекс экологичности", s.score == null ? "—" : fmt(s.score) + " / 100", "Выше — меньше потерь", "best") + stat("Объём каталога", fmt(s.total) + " Б", s.count + " объектов") + stat("Кандидаты на очистку", fmt(s.excess) + " Б", pct(s.share) + " объёма") + "</div>";
    html += '<div class="notice">Проверьте дубликаты, затем сравните версии. Перенесите неактуальные данные в архив. Кнопка «В расчёт» покажет возможную экономию после очистки. Архив входит в объём.</div>';
    if (items.length) html += '<div class="grid">' + card("Распределение объёма, Б", select("grouping", {
        category: "По категориям",
        department: "По подразделениям",
        type: "По типам"
    }, "category") + chart("dist")) + card("История измерений", select("measure", {
        score: "Индекс экологичности",
        total: "Объём, Б"
    }, "score") + chart("history")) + "</div>";
    html += `<details class="card"><summary>Метрики качества, избыточности и возраста</summary>${table(["Показатель","Значение"],[...Object.entries({...flags,copy:"Копии и производные"}).map(([k,v])=>[v,pct(s[k])]),["Средний возраст, дни",fmt(s.mean_age)],["Максимальный возраст, дни",s.max_age],["Коэффициент сжатия",s.compression]])}</details>`;
    html += card("Каталог", `<div class="grid three"><input id="filter" placeholder="Имя, тип, дата, размер, SHA-256" aria-label="Поиск">${select("filterMode",{all:"Все файлы",candidate:"Кандидаты на очистку",archived:"Архив",...flags},"all")}${select("sort",{name:"По имени",size:"По объёму ↓",accessed:"По обращению ↓",age:"По возрасту ↓"},"name")}</div><div id="files"></div>`);
    if (admin()) html += card("Резервные копии", row("Текущий каталог", btn("Полная копия", "full") + btn("Инкрементальная", "delta")) + table(["Точка восстановления, UTC", "Действия"], points.map((p, i) => [esc(p.slice(6, 8) + "." + p.slice(4, 6) + "." + p.slice(0, 4) + " " + p.slice(8, 10) + ":" + p.slice(10, 12) + ":" + p.slice(12, 14) + (p.endsWith("full") ? " · полная" : " · инкрементальная")), btn("Проверить", "verify:" + i) + btn("Восстановить", "restore:" + i)])));
    main.innerHTML = html;
    if (admin()) $("[name=owner]").onchange = e => {
        ownerId = +e.target.value;
        inventory()
    };
    if (items.length) {
        const group = $("[name=grouping]"),
            measure = $("[name=measure]");
        group.onchange = () => {
            const values = s[group.value];
            plot("dist", [{
                type: "bar",
                x: Object.keys(values).map(esc),
                y: Object.values(values),
                marker: {
                    color: colors
                }
            }])
        };
        group.onchange();
        measure.onchange = () => plot("history", [{
            mode: "lines+markers",
            x: history.map((h, i) => i + 1),
            y: history.map(h => h[measure.value]),
            text: history.map(h => date(h.time)),
            marker: {
                size: 9
            }
        }], {
            xaxis: {
                title: {
                    text: "Номер измерения"
                },
                dtick: Math.max(1, Math.ceil(history.length / 10))
            }
        });
        measure.onchange()
    }

    function render() {
        const text = $("#filter").value.toLowerCase(),
            mode = $("[name=filterMode]").value,
            key = $("[name=sort]").value;
        const found = items.filter(m => (mode === "all" || m[mode]) && (Object.values(m).join(" ") + date(m.accessed)).toLowerCase().includes(text)).sort((a, b) => key === "name" ? a.name.localeCompare(b.name) : key === "accessed" ? b.accessed.localeCompare(a.accessed) : b[key] - a[key]);
        $("#files").innerHTML = table(["Название", "Признаки", "Размер, Б", "Действия", "Категория", "Подразделение", "Тип", "Владелец", "Обращение", "Создание", "Изменение", "SHA-256"], found.map(m => [esc(m.name), Object.entries({
            ...flags,
            archived: "Архив"
        }).filter(([k]) => m[k]).map(([, v]) => `<span class="tag">${v}</span>`).join(" "), m.size, btn("Изменить", "edit:" + m.id) + `<a class="button" href="/inventory/${m.id}/download${q}">Скачать</a>` + (admin() && m.archived ? btn("Удалить", "erase:" + m.id, "danger") : ""), esc(m.category), esc(m.department), esc(m.type), esc(m.owner), date(m.accessed), date(m.created), date(m.modified), m.sha256]))
    }
    $("#filter").oninput = $("[name=filterMode]").onchange = $("[name=sort]").onchange = render;
    render();
    async function copy(kind) {
        const r = await api("/backups" + q + "&kind=" + kind, "POST");
        await inventory();
        toast("Копия создана. Проверено файлов — " + r.verified + ", изменений — " + r.changed)
    }
    async function check(i, op) {
        if (op === "restore" && !confirm("Заменить текущий каталог выбранной копией? Несохранённые в ней изменения будут потеряны.")) return;
        const r = await api("/backups/" + points[i] + "/" + op + q + "&confirm=true", "POST");
        await inventory();
        toast((op === "restore" ? "Восстановлено и проверено" : "Проверено") + " файлов — " + r.verified)
    }
    actions = {
        full: () => copy("full"),
        delta: () => copy("delta"),
        verify: i => check(i, "verify"),
        restore: i => check(i, "restore"),
        scan: async () => {
            const r = await api("/inventory/scan" + q, "POST");
            await inventory();
            toast("Добавлено файлов — " + r.added)
        },
        model: () => scenarioForm({
            name: "По данным каталога",
            data_volume_gb: s.total / 1e9,
            excess_share: s.share
        }),
        erase: id => destroy("/inventory/" + id + q, "Удалить из каталога? Исходный файл останется на диске.", inventory),
        edit: id => {
            const m = items.find(x => x.id === id);
            edit("Карточка файла", input("name", "Название", m.name) + input("category", "Категория", m.category) + input("department", "Подразделение", m.department) + select("archived", {
                0: "Активный",
                1: "Архив"
            }, +m.archived, "Статус"), async d => {
                d.archived = d.archived === "1";
                await api("/inventory/" + id + q, "PUT", d);
                return inventory
            })
        }
    }
}
async function init() {
    me = await api("/auth/me", "GET", undefined, true);
    if (me) await start()
}
window.addEventListener("DOMContentLoaded", init);
