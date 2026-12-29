const profile = document.getElementById("profile");
const walletPanel = document.createElement("div");
walletPanel.className = "panel";
walletPanel.id = "walletPanel";
walletPanel.innerHTML = `
  <div style="display:flex;justify-content:space-between;align-items:center;gap:10px">
    <div><b style="font-size:13px">DONATPAY balansi</b><div id="walletBalance" class="detail-price">Yuklanmoqda...</div></div>
    <button class="secondary" type="button" onclick="loadWallet()">Yangilash</button>
  </div>
  <div class="field"><label for="depositAmount">Balansni to'ldirish summasi (UZS)</label>
    <input id="depositAmount" type="number" min="1000" step="1000" inputmode="numeric" placeholder="Masalan, 50000">
  </div>
  <button class="primary wide" type="button" onclick="createDeposit()">Karta orqali to'ldirish</button>
  <div id="depositInfo"></div>`;
const securityPanel = profile.querySelector("#session").closest(".panel");
securityPanel.before(walletPanel);

const homeHero = document.querySelector("#home .hero");
homeHero.insertAdjacentHTML("afterend", `
  <div class="panel" style="display:flex;justify-content:space-between;align-items:center;gap:10px">
    <div><b style="font-size:12px">Hisob balansi</b><div id="homeWalletBalance" style="font-size:15px;font-weight:900;margin-top:5px">Yuklanmoqda...</div></div>
    <button class="secondary" type="button" onclick="go('profile')">Balansni to'ldirish</button>
  </div>`);

const originalGo = window.go;
window.go = function (page) {
  originalGo(page);
  if (page === "profile" || page === "orders") loadWallet();
};

const originalOpenProduct = window.openProduct;
window.openProduct = function (id) {
  originalOpenProduct(id);
  const notice = document.querySelector("#detailPanel .notice");
  if (notice) {
    notice.textContent = "Xarid summasi DONATPAY balansingizdan yechiladi. Balansingiz yetarli bo'lishi kerak.";
  }
};

let activeDepositTimer;
let paymentConfig;

function setWalletBalance(amount) {
  const formatted = money(amount);
  const profileBalance = document.getElementById("walletBalance");
  const homeBalance = document.getElementById("homeWalletBalance");
  if (profileBalance) profileBalance.textContent = formatted;
  if (homeBalance) homeBalance.textContent = formatted;
}

function renderDeposit(deposit) {
  const target = document.getElementById("depositInfo");
  if (activeDepositTimer) clearInterval(activeDepositTimer);
  const stateNames = {
    awaiting_payment: "To'lov kutilmoqda",
    pending_review: "Admin tekshiruvida",
    approved: "Tasdiqlandi",
    rejected: "Rad etildi",
    expired: "Muddati tugadi",
  };
  const status = stateNames[deposit.status] || deposit.status;
  let cardInfo = "";
  let actions = "";

  if (deposit.status === "awaiting_payment") {
    const expiresAt = new Date(deposit.expires_at).getTime();
    cardInfo = `
      <p>Karta raqami: <b>${esc(paymentConfig.card_number)}</b></p>
      <p>Karta egasi: <b>${esc(paymentConfig.card_holder)}</b></p>
      <p>To'lov izohi: <b>${esc("DONATPAY #" + deposit.id)}</b></p>
      <p>Summani aniq o'tkazing va 5 daqiqa ichida to'lovni tasdiqlash uchun yuboring.</p>
      <div class="field"><label for="transferReference">Bank tranzaksiya ID (ixtiyoriy)</label>
        <input id="transferReference" maxlength="100" placeholder="Bank ilovasidagi tranzaksiya raqami">
      </div>
      <p id="depositCountdown"></p>`;
    actions = `<button class="primary wide" type="button" onclick="submitDepositForReview(${deposit.id})">To'ladim — tekshiruvga yuborish</button>`;
    activeDepositTimer = setInterval(() => {
      const remaining = Math.max(0, Math.ceil((expiresAt - Date.now()) / 1000));
      const countdown = document.getElementById("depositCountdown");
      if (countdown) countdown.textContent = remaining
        ? `Qolgan vaqt: ${Math.floor(remaining / 60)}:${String(remaining % 60).padStart(2, "0")}`
        : "To'lov muddati tugadi.";
      if (!remaining) {
        clearInterval(activeDepositTimer);
        loadWallet();
      }
    }, 1000);
  } else if (deposit.status === "pending_review") {
    cardInfo = "<p>To'lovingiz yuborildi. Admin bank o'tkazmasini tekshirib, balansni tasdiqlaydi.</p>";
  } else if (deposit.status === "approved") {
    cardInfo = "<p>To'lov tasdiqlandi va balansga qo'shildi.</p>";
  } else if (deposit.status === "rejected") {
    cardInfo = "<p>Admin to'lovni tasdiqlamadi. Yangi so'rov ochishdan oldin admin bilan bog'laning.</p>";
  } else {
    cardInfo = "<p>Ushbu so'rov uchun to'lov vaqti tugagan. Yangi so'rov ochishingiz mumkin.</p>";
  }

  target.innerHTML = `
    <div class="notice" style="margin-top:12px">
      <b>To'lov #${deposit.id} · ${money(deposit.amount_uzs)}</b>
      <span class="status">${esc(status)}</span>
      ${cardInfo}
      ${actions}
    </div>`;
}

async function loadWallet() {
  try {
    const [wallet, deposits, config] = await Promise.all([
      api("/api/wallet"),
      api("/api/wallet/deposits"),
      api("/api/wallet/config"),
    ]);
    paymentConfig = config;
    const amountInput = document.getElementById("depositAmount");
    amountInput.min = config.min_deposit_uzs;
    amountInput.max = config.max_deposit_uzs;
    setWalletBalance(wallet.balance_uzs);
    let deposit = deposits[0];
    if (deposit?.status === "awaiting_payment" && Date.parse(deposit.expires_at) <= Date.now()) {
      deposit = { ...deposit, status: "expired" };
    }
    if (deposit) renderDeposit(deposit);
    else document.getElementById("depositInfo").replaceChildren();
  } catch (error) {
    document.getElementById("walletBalance").textContent = "—";
    document.getElementById("homeWalletBalance").textContent = "—";
    document.getElementById("depositInfo").textContent = error.message;
  }
}

async function createDeposit() {
  const amount = Number(document.getElementById("depositAmount").value);
  try {
    const deposit = await api("/api/wallet/deposits", {
      method: "POST",
      body: JSON.stringify({ amount_uzs: amount }),
    });
    paymentConfig = {
      card_number: deposit.card_number,
      card_holder: deposit.card_holder,
    };
    renderDeposit(deposit);
  } catch (error) {
    msg(error.message);
  }
}

async function submitDepositForReview(depositId) {
  const reference = document.getElementById("transferReference")?.value.trim() || "";
  try {
    await api(`/api/wallet/deposits/${depositId}/paid`, {
      method: "POST",
      body: JSON.stringify({ payment_reference: reference }),
    });
    msg("To'lov admin tekshiruviga yuborildi.");
    await loadWallet();
  } catch (error) {
    msg(error.message);
    await loadWallet();
  }
}

window.loadWallet = loadWallet;
window.createDeposit = createDeposit;
window.submitDepositForReview = submitDepositForReview;
window.refreshWallet = loadWallet;
loadWallet();
