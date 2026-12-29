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
  table("userTable", ["Telegram ID", "Balans", "Buyurtmalar", "Oxirgi o‘zgarish"], users.map(user => [
    user.telegram_id,
    money(user.balance_uzs),
    user.order_count,
    user.updated_at,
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
  const products = await api("/api/admin/catalog");
  table("catalogTable", ["SKU", "O‘yin", "Mahsulot", "Narx", "Mavjud", "Qoldiq"], products.map(product => [
    product.id,
    product.game,
    product.title,
    money(product.price_uzs),
    product.in_stock ? "Ha" : "Yo‘q",
    product.stock,
  ]));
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
