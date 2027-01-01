const csrfToken = document.querySelector('meta[name="csrf-token"]').content;
const errorBox = document.getElementById("error");
const money = value => `${new Intl.NumberFormat("uz-UZ").format(Number(value || 0))} UZS`;
const labels = {
  awaiting_payment: "To‘lov kutilmoqda",
  pending_review: "Tekshiruvda",
  approved: "Tasdiqlangan",
  rejected: "Rad etilgan",
  expired: "Muddati tugagan",
  paid: "To‘langan",
  supplier_processing: "Yetkazilmoqda",
  supplier_submission_unknown: "YuPay holati noma’lum",
  supplier_error: "YuPay xatosi",
  supplier_connection_error: "YuPay ulanish xatosi",
  delivered: "Yetkazildi",
  refunded: "Qaytarildi",
  created: "Yaratildi",
};
let currentTab = "deposits";
let catalogProducts = [];

async function api(url, options = {}) {
  const response = await fetch(url, {
    cache: "no-store",
    ...options,
    headers: {
      ...(options.method ? { "X-Admin-CSRF": csrfToken } : {}),
      ...(options.headers || {}),
    },
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.detail || `Server xatosi (${response.status})`);
  return data;
}

function text(value) {
  return value === null || value === undefined || value === "" ? "—" : String(value);
}

function table(containerId, headings, rows) {
  const container = document.getElementById(containerId);
  container.replaceChildren();
  if (!rows.length) {
    const empty = document.createElement("div");
    empty.className = "empty";
    empty.textContent = "Hozircha ma’lumot yo‘q.";
    container.append(empty);
    return;
  }
  const element = document.createElement("table");
  const head = element.createTHead().insertRow();
  headings.forEach(label => {
    const cell = document.createElement("th");
    cell.textContent = label;
    head.append(cell);
  });
  const body = element.createTBody();
  rows.forEach(row => {
    const line = body.insertRow();
    row.forEach(value => {
      const cell = line.insertCell();
      if (value instanceof Node) cell.append(value);
      else cell.textContent = text(value);
    });
  });
  container.append(element);
}

function badge(status) {
  const element = document.createElement("span");
  element.className = `pill ${status === "approved" || status === "delivered" ? "good" : ""} ${status === "rejected" || status === "refunded" ? "bad" : ""}`;
  element.textContent = labels[status] || status || "—";
  return element;
}

function actionButton(label, className, callback) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = className;
  button.textContent = label;
  button.addEventListener("click", callback);
  return button;
}

async function loadOverview() {
  const data = await api("/api/admin/overview");
  const pending = Number(data.deposits_by_status?.pending_review || 0);
  const cards = [
    ["Foydalanuvchilar", data.users],
    ["Jami balans", money(data.balance_total_uzs)],
    ["Buyurtmalar", data.orders_total],
    ["Tekshiruvdagi to‘lovlar", pending],
  ];
  const root = document.getElementById("overview");
  root.replaceChildren();
  cards.forEach(([label, value]) => {
    const card = document.createElement("div");
    card.className = "card";
    const name = document.createElement("span");
    name.textContent = label;
    const amount = document.createElement("strong");
    amount.textContent = text(value);
    card.append(name, amount);
    root.append(card);
  });
}

async function loadDeposits() {
  const filter = document.getElementById("depositStatus").value;
  const deposits = await api(`/api/admin/deposits?status=${encodeURIComponent(filter)}`);
  const rows = deposits.map(deposit => {
    const actions = document.createElement("div");
    actions.className = "actions";
    if (deposit.status === "pending_review") {
      actions.append(
        actionButton("Tasdiqlash", "approve", () => reviewDeposit(deposit.id, "approve")),
        actionButton("Rad etish", "reject", () => reviewDeposit(deposit.id, "reject")),
      );
    }
    return [
      `#${deposit.id}`,
      deposit.telegram_id,
      money(deposit.amount_uzs),
      badge(deposit.status),
      deposit.payment_reference,
      deposit.submitted_at || deposit.created_at,
      deposit.reviewed_by_username || deposit.reviewed_by,
      actions,
    ];
  });
  table("depositTable", ["ID", "Telegram ID", "Summa", "Holat", "Tranzaksiya ID", "Vaqt", "Ko‘rgan admin", "Amallar"], rows);
}

async function reviewDeposit(id, action) {
  const verb = action === "approve" ? "tasdiqlash" : "rad etish";
  if (!window.confirm(`#${id} to‘lovni ${verb}ni tasdiqlaysizmi? Bank o‘tkazmasini tekshiring.`)) return;
  try {
    const result = await api(`/api/admin/deposits/${id}/review`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action }),
    });
    showError(result.notification_sent ? "" : "Amal bajarildi, ammo foydalanuvchiga bot xabari yetkazilmadi.");
    await refreshAll();
  } catch (error) {
    showError(error.message);
  }
}

async function loadOrders() {
  const orders = await api("/api/admin/orders");
  const rows = orders.map(order => {
    const actions = document.createElement("div");
    actions.className = "actions";
    if (["supplier_error", "supplier_connection_error"].includes(order.status)) {
      actions.append(actionButton("Balansga qaytarish", "refund", () => refundOrder(order.id)));
    }
    return [
      `#${order.id}`,
      order.telegram_id,
      `${order.game} · ${order.title}`,
      order.player_id,
      money(order.amount_uzs),
      badge(order.status),
      order.supplier_ref,
      order.created_at,
      actions,
    ];
  });
  table("orderTable", ["ID", "Telegram ID", "Mahsulot", "O‘yin ID", "Summa", "Holat", "YuPay ID", "Vaqt", "Amallar"], rows);
}

async function refundOrder(id) {
  const confirmation = window.prompt(
    `YuPay panelida DONATPAY-${id} buyurtmasi bajarilmaganini tekshiring.\nDavom etish uchun YUPAYDA TEKSHIRILDI deb yozing:`,
  );
  if (confirmation !== "YUPAYDA TEKSHIRILDI") return;
  try {
    const result = await api(`/api/admin/orders/${id}/refund`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ confirm_yupay_failure: true }),
    });
    showError(result.notification_sent ? "" : "Pul qaytarildi, ammo foydalanuvchiga bot xabari yetkazilmadi.");
    await refreshAll();
  } catch (error) {
    showError(error.message);
  }
}

async function loadUsers() {
  const users = await api("/api/admin/users");
  table("userTable", ["Telegram ID", "Balans", "Buyurtmalar", "Oxirgi o‘zgarish", "Amallar"], users.map(user => [
    user.telegram_id,
    money(user.balance_uzs),
    user.order_count,
    user.updated_at,
    actionButton("Balansni tuzatish", "refund", () => adjustBalance(user.telegram_id, user.balance_uzs)),
  ]));
}

async function loadLedger() {
  const entries = await api("/api/admin/ledger");
  table("ledgerTable", ["ID", "Telegram ID", "Summa", "Turi", "Havola", "Izoh", "Vaqt"], entries.map(entry => [
    entry.id,
    entry.telegram_id,
    money(entry.amount_uzs),
    entry.kind,
    entry.reference,
    entry.note,
    entry.created_at,
  ]));
}

async function loadCatalog() {
  const [products, settings] = await Promise.all([
    api("/api/admin/catalog"),
    api("/api/admin/catalog/settings"),
  ]);
  catalogProducts = products;
  document.getElementById("globalMarkup").value = settings.global_markup_uzs;
  document.getElementById("catalogSyncStatus").textContent = settings.catalog_last_synced_at
    ? `Oxirgi sinxronlash: ${new Date(settings.catalog_last_synced_at).toLocaleString("uz-UZ")}`
    : "YuPay katalogi hali sinxronlanmagan.";
  renderGameMarkups(settings.games);
  renderCatalogProducts();
}

function renderGameMarkups(games) {
  const rows = games.map(game => {
    const amount = document.createElement("input");
    amount.type = "number";
    amount.min = "0";
    amount.max = "10000000";
    amount.step = "1";
    amount.value = game.markup_uzs;
    amount.setAttribute("aria-label", `${game.name} ustamasi UZS`);
    const save = actionButton("Saqlash", "save-product", async () => {
      try {
        await api(`/api/admin/catalog/games/${encodeURIComponent(game.slug)}`, {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ markup_uzs: Number(amount.value) }),
        });
        showError("");
        await loadCatalog();
      } catch (error) {
        showError(error.message);
      }
    });
    return [game.name, amount, save];
  });
  table("gameMarkupTable", ["O‘yin", "Qo‘shimcha ustama (UZS)", "Amallar"], rows);
}

function renderCatalogProducts() {
  const query = document.getElementById("catalogSearch").value.trim().toLowerCase();
  const products = catalogProducts.filter(product =>
    `${product.game} ${product.title} ${product.id}`.toLowerCase().includes(query),
  );
  const rows = products.map(product => {
    const enabled = document.createElement("input");
    enabled.type = "checkbox";
    enabled.checked = product.enabled;
    enabled.setAttribute("aria-label", `${product.title} mahsuloti faol`);
    const override = document.createElement("input");
    override.type = "number";
    override.min = String(product.supplier_cost_uzs);
    override.step = "1";
    override.placeholder = "Avtomatik";
    override.value = product.price_override_uzs ?? "";
    override.setAttribute("aria-label", `${product.title} maxsus narxi UZS`);
    const save = actionButton("Saqlash", "save-product", async () => {
      const overrideValue = override.value.trim();
      const price = overrideValue ? Number(overrideValue) : null;
      if (overrideValue && (!Number.isSafeInteger(price) || price < product.supplier_cost_uzs)) {
        showError("Maxsus narx YuPay tannarxidan past bo‘lmasin.");
        return;
      }
      try {
        await api(`/api/admin/catalog/${encodeURIComponent(product.id)}`, {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ enabled: enabled.checked, price_override_uzs: price }),
        });
        showError("");
        await loadCatalog();
      } catch (error) {
        showError(error.message);
      }
    });
    return [
      product.id,
      product.game,
      product.title,
      money(product.supplier_cost_uzs),
      money(product.price_uzs),
      enabled,
      override,
      save,
    ];
  });
  table(
    "catalogTable",
    ["SKU", "O‘yin", "Paket", "YuPay tannarxi", "Sotuv narxi", "Faol", "Maxsus narx", "Amallar"],
    rows,
  );
}

async function loadSalesReport() {
  const report = await api("/api/admin/reports/sales?days=30");
  const cards = [
    ["Sotilgan buyurtmalar", report.orders],
    ["Tushum", money(report.revenue_uzs)],
    ["YuPay tannarxi", money(report.supplier_cost_uzs)],
    ["Taxminiy yalpi foyda", money(report.estimated_profit_uzs)],
  ];
  const root = document.getElementById("salesCards");
  root.replaceChildren();
  cards.forEach(([label, value]) => {
    const card = document.createElement("div");
    card.className = "sales-card";
    const name = document.createElement("span");
    name.textContent = label;
    const amount = document.createElement("strong");
    amount.textContent = text(value);
    card.append(name, amount);
    root.append(card);
  });
  document.getElementById("salesNote").textContent =
    `${report.orders_without_cost} ta eski buyurtmada tannarx saqlanmagan; `
    + `${report.failed_orders} ta xato, ${report.refunded_orders} ta qaytarilgan buyurtma. `
    + "Foyda faqat yetkazilgan/qabul qilingan buyurtmalar va saqlangan tannarx asosida taxmin qilinadi.";
}

async function loadPromos() {
  const promos = await api("/api/admin/promos");
  const rows = promos.map(promo => [
    promo.code,
    promo.discount_type === "percent" ? `${promo.discount_value}%` : money(promo.discount_value),
    promo.max_uses === null ? "Cheklanmagan" : `${promo.used_count} / ${promo.max_uses}`,
    promo.expires_at ? new Date(promo.expires_at).toLocaleString("uz-UZ") : "Muddatsiz",
    promo.active ? "Faol" : "O‘chirilgan",
    actionButton(promo.active ? "O‘chirish" : "Yoqish", promo.active ? "reject" : "approve", async () => {
      try {
        await api(`/api/admin/promos/${promo.id}`, {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ active: !promo.active }),
        });
        await loadPromos();
      } catch (error) {
        showError(error.message);
      }
    }),
  ]);
  table("promoTable", ["Kod", "Chegirma", "Ishlatilgan", "Tugash vaqti", "Holat", "Amallar"], rows);
}

async function adjustBalance(telegramId, currentBalance) {
  const rawAmount = window.prompt(
    `Joriy balans: ${money(currentBalance)}\nQo‘shish uchun musbat, ayirish uchun manfiy UZS kiriting:`,
  );
  if (rawAmount === null) return;
  const amount = Number(rawAmount);
  if (!Number.isSafeInteger(amount) || amount === 0) {
    showError("Nol bo‘lmagan butun UZS summasini kiriting.");
    return;
  }
  const note = window.prompt("Balans o‘zgarishi sababini yozing (audit uchun):");
  if (note === null) return;
  if (note.trim().length < 5) {
    showError("Sabab kamida 5 ta belgidan iborat bo‘lsin.");
    return;
  }
  if (!window.confirm(`${telegramId} balansini ${amount > 0 ? "+" : ""}${money(amount)} ga o‘zgartirasizmi?`)) return;
  try {
    const result = await api(`/api/admin/users/${telegramId}/balance`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ amount_uzs: amount, note: note.trim() }),
    });
    showError(result.notification_sent ? "" : "Balans o‘zgardi, ammo foydalanuvchiga bot xabari yetkazilmadi.");
    await loadUsers();
  } catch (error) {
    showError(error.message);
  }
}

function showError(message) {
  errorBox.textContent = message;
  errorBox.style.display = message ? "block" : "none";
}

async function loadCurrentTab() {
  if (currentTab === "deposits") await loadDeposits();
  if (currentTab === "orders") await loadOrders();
  if (currentTab === "users") await loadUsers();
  if (currentTab === "ledger") await loadLedger();
  if (currentTab === "catalog") await loadCatalog();
  if (currentTab === "sales") await loadSalesReport();
  if (currentTab === "promos") await loadPromos();
}

async function refreshAll() {
  showError("");
  try {
    await Promise.all([loadOverview(), loadCurrentTab()]);
  } catch (error) {
    showError(error.message);
  }
}

document.querySelectorAll(".tab").forEach(button => {
  button.addEventListener("click", async () => {
    currentTab = button.dataset.tab;
    document.querySelectorAll(".tab").forEach(tab => tab.classList.toggle("active", tab === button));
    document.querySelectorAll("main > section.box").forEach(section => {
      section.hidden = section.id !== currentTab;
    });
    await refreshAll();
  });
});

document.getElementById("refresh").addEventListener("click", refreshAll);
document.getElementById("catalogSearch").addEventListener("input", renderCatalogProducts);
document.getElementById("saveGlobalMarkup").addEventListener("click", async () => {
  const markup = Number(document.getElementById("globalMarkup").value);
  if (!Number.isSafeInteger(markup) || markup < 0 || markup > 10000000) {
    showError("Umumiy ustama 0–10 000 000 UZS oralig‘idagi butun son bo‘lsin.");
    return;
  }
  try {
    await api("/api/admin/catalog/settings", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ global_markup_uzs: markup }),
    });
    showError("");
    await loadCatalog();
  } catch (error) {
    showError(error.message);
  }
});
document.getElementById("syncCatalog").addEventListener("click", async event => {
  const button = event.currentTarget;
  button.disabled = true;
  try {
    const result = await api("/api/admin/catalog/sync", { method: "POST" });
    document.getElementById("catalogSyncStatus").textContent =
      `${result.products} ta paket yangilandi · ${new Date(result.synced_at).toLocaleString("uz-UZ")}`;
    showError("");
    await loadCatalog();
  } catch (error) {
    showError(error.message);
  } finally {
    button.disabled = false;
  }
});
document.getElementById("refreshSales").addEventListener("click", () => {
  loadSalesReport().catch(error => showError(error.message));
});
document.getElementById("promoForm").addEventListener("submit", async event => {
  event.preventDefault();
  const formElement = event.currentTarget;
  const form = new FormData(formElement);
  const rawExpiry = String(form.get("expires_at") || "");
  try {
    await api("/api/admin/promos", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        code: String(form.get("code") || "").trim().toUpperCase(),
        discount_type: form.get("discount_type"),
        discount_value: Number(form.get("discount_value")),
        max_uses: form.get("max_uses") ? Number(form.get("max_uses")) : null,
        expires_at: rawExpiry ? new Date(rawExpiry).toISOString() : null,
      }),
    });
    formElement.reset();
    showError("");
    await loadPromos();
  } catch (error) {
    showError(error.message);
  }
});
document.getElementById("logout").addEventListener("click", async () => {
  try {
    await api("/api/admin/logout", { method: "POST" });
    window.location.replace("/admin");
  } catch (error) {
    showError(error.message);
  }
});
document.getElementById("depositStatus").addEventListener("change", () => {
  if (currentTab === "deposits") loadDeposits().catch(error => showError(error.message));
});
refreshAll();
