let authMode = "login";
let token = localStorage.getItem("finsight_token") || "";
let user = JSON.parse(localStorage.getItem("finsight_user") || "null");

const $ = (id) => document.getElementById(id);
const fmtINR = (n) => "₹" + Number(n || 0).toLocaleString("en-IN", { maximumFractionDigits: 2 });

async function api(url, opts = {}) {
  const headers = { "Content-Type": "application/json", ...(opts.headers || {}) };
  if (token) headers.Authorization = `Bearer ${token}`;
  const res = await fetch(url, { ...opts, headers });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
  return data;
}

function setView() {
  const loggedIn = Boolean(token && user);
  $("auth-view").classList.toggle("hidden", loggedIn);
  $("app-view").classList.toggle("hidden", !loggedIn);
  if (loggedIn) {
    $("user-greeting").textContent = `Signed in as ${user.name} (${user.email})`;
    $("tx-date").value = new Date().toISOString().slice(0, 10);
    refreshAll();
  }
}

async function refreshAll() {
  const q = encodeURIComponent($("search-input").value.trim());
  const [summary, txData, anomData] = await Promise.all([
    api("/api/analytics/summary"),
    api(`/api/transactions${q ? `?q=${q}` : ""}`),
    api("/api/ml/anomalies"),
  ]);

  $("kpi-income").textContent = fmtINR(summary.total_income);
  $("kpi-expense").textContent = fmtINR(summary.total_expense);
  $("kpi-balance").textContent = fmtINR(summary.net_balance);
  $("kpi-savings").textContent = `${summary.savings_rate_pct}%`;

  const chart = $("category-chart");
  chart.innerHTML = "";
  const maxVal = Math.max(...summary.category_breakdown.map((c) => c.amount), 1);
  summary.category_breakdown.forEach((c) => {
    const pct = Math.round((c.amount / maxVal) * 100);
    chart.innerHTML += `<div class="bar-row"><span>${c.category}</span><div class="bar-track"><div class="bar-fill" style="width:${pct}%"></div></div><span class="right">${fmtINR(c.amount)}</span></div>`;
  });

  const panel = $("anomaly-panel");
  const list = $("anomaly-list");
  list.innerHTML = "";
  if (anomData.anomalies.length > 0) {
    panel.classList.remove("hidden");
    anomData.anomalies.forEach((a) => {
      list.innerHTML += `<li><strong>${a.description}</strong> (${fmtINR(a.amount)}) — ${a.reason}</li>`;
    });
  } else {
    panel.classList.add("hidden");
  }

  const tbody = $("tx-tbody");
  tbody.innerHTML = "";
  txData.transactions.forEach((tx) => {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td>${tx.tx_date}</td>
      <td>${tx.description}</td>
      <td>${tx.category}</td>
      <td><span class="badge ${tx.tx_type}">${tx.tx_type}</span></td>
      <td class="right">${fmtINR(tx.amount)}</td>
      <td class="right"><button class="btn del" data-id="${tx.id}">Delete</button></td>
    `;
    tr.querySelector("button").addEventListener("click", async () => {
      await api(`/api/transactions/${tx.id}`, { method: "DELETE" });
      refreshAll();
    });
    tbody.appendChild(tr);
  });
}

$("tab-login").addEventListener("click", () => {
  authMode = "login";
  $("tab-login").classList.add("active");
  $("tab-register").classList.remove("active");
  $("name-group").classList.add("hidden");
  $("auth-submit").textContent = "Sign In";
});

$("tab-register").addEventListener("click", () => {
  authMode = "register";
  $("tab-register").classList.add("active");
  $("tab-login").classList.remove("active");
  $("name-group").classList.remove("hidden");
  $("auth-submit").textContent = "Create Account";
});

$("auth-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  $("auth-error").textContent = "";
  try {
    const endpoint = authMode === "login" ? "/api/auth/login" : "/api/auth/register";
    const body = { email: $("auth-email").value, password: $("auth-password").value };
    if (authMode === "register") body.name = $("auth-name").value;
    const data = await api(endpoint, { method: "POST", body: JSON.stringify(body) });
    token = data.token;
    user = data.user;
    localStorage.setItem("finsight_token", token);
    localStorage.setItem("finsight_user", JSON.stringify(user));
    setView();
  } catch (err) {
    $("auth-error").textContent = err.message;
  }
});

$("logout-btn").addEventListener("click", () => {
  token = "";
  user = null;
  localStorage.removeItem("finsight_token");
  localStorage.removeItem("finsight_user");
  setView();
});

$("tx-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const payload = {
    description: $("tx-desc").value.trim(),
    amount: Number($("tx-amount").value),
    tx_type: $("tx-type").value,
    category: $("tx-category").value.trim(),
    tx_date: $("tx-date").value,
  };
  const res = await api("/api/transactions", { method: "POST", body: JSON.stringify(payload) });
  $("ml-hint").textContent = payload.category
    ? `Saved under ${res.transaction.category}`
    : `Auto-categorized as ${res.transaction.category}`;
  $("tx-desc").value = "";
  $("tx-amount").value = "";
  $("tx-category").value = "";
  refreshAll();
});

$("search-input").addEventListener("input", () => refreshAll());

setView();
