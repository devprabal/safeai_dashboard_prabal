const API_BASE = "http://127.0.0.1:8000";
const form = document.querySelector("#filter-form");
const dateInput = document.querySelector("#date-filter");
const serviceSelect = document.querySelector("#service-filter");
const regionSelect = document.querySelector("#region-filter");
const body = document.querySelector("#records-body");
const errorBanner = document.querySelector("#error-banner");
const connection = document.querySelector("#connection");
const refreshButton = document.querySelector("#refresh-button");
let activeFilters = {};

const numberFormat = new Intl.NumberFormat("en-US");
const currencyFormat = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", minimumFractionDigits: 2 });

async function apiGet(path, params = {}) {
  const url = new URL(path, API_BASE);
  for (const [key, value] of Object.entries(params)) {
    if (value) url.searchParams.set(key, value);
  }
  const response = await fetch(url, { headers: { Accept: "application/json" } });
  if (!response.ok) {
    let message = `API request failed (${response.status})`;
    try {
      const detail = await response.json();
      if (detail.detail) message = detail.detail;
    } catch { /* Keep the HTTP status message. */ }
    throw new Error(message);
  }
  return response.json();
}

function setConnection(connected, label) {
  connection.classList.toggle("connected", connected);
  connection.classList.toggle("disconnected", !connected);
  connection.querySelector("span:last-child").textContent = label;
}

function showError(message) {
  errorBanner.textContent = message;
  errorBanner.hidden = false;
}

function clearError() {
  errorBanner.hidden = true;
  errorBanner.textContent = "";
}

function fillSelect(select, options, placeholder) {
  const selected = select.value;
  select.replaceChildren(new Option(placeholder, ""));
  for (const value of options) select.add(new Option(value, value));
  if (options.includes(selected)) select.value = selected;
}

async function loadFilterOptions() {
  const options = await apiGet("/api/filters");
  fillSelect(serviceSelect, options.services || [], "All services");
  fillSelect(regionSelect, options.regions || [], "All regions");
  if (options.dates?.length) {
    dateInput.min = options.dates[0];
    dateInput.max = options.dates.at(-1);
  }
}

function formatDate(value) {
  const [year, month, day] = value.split("-").map(Number);
  return new Intl.DateTimeFormat("en-US", { month: "short", day: "numeric", year: "numeric" })
    .format(new Date(year, month - 1, day));
}

function updateMetrics(records) {
  const requests = records.reduce((sum, row) => sum + Number(row.requests || 0), 0);
  const errors = records.reduce((sum, row) => sum + Number(row.errors || 0), 0);
  const cost = records.reduce((sum, row) => sum + Number(row.cost_usd || 0), 0);
  const avgLatency = records.length
    ? records.reduce((sum, row) => sum + Number(row.p95_ms || 0), 0) / records.length
    : 0;

  document.querySelector("#metric-requests").textContent = numberFormat.format(requests);
  document.querySelector("#metric-errors").textContent = numberFormat.format(errors);
  document.querySelector("#metric-latency").innerHTML = `${numberFormat.format(Math.round(avgLatency))}<span class="metric-unit"> ms</span>`;
  document.querySelector("#metric-cost").textContent = currencyFormat.format(cost);
  const rate = requests ? (errors / requests) * 100 : 0;
  document.querySelector("#error-rate").textContent = `${rate.toFixed(2)}% of total requests`;
}

function renderRecords(records) {
  if (!records.length) {
    body.innerHTML = '<tr><td colspan="7" class="empty-cell">No records match these filters. Try changing or clearing your selections.</td></tr>';
    return;
  }
  const rows = records.map((row) => `
    <tr>
      <td class="date-cell">${formatDate(row.date)}</td>
      <td class="service-cell">${escapeHtml(row.service)}</td>
      <td><span class="region-tag">${escapeHtml(row.region)}</span></td>
      <td class="numeric">${numberFormat.format(Number(row.requests))}</td>
      <td class="numeric error-cell">${numberFormat.format(Number(row.errors))}</td>
      <td class="numeric">${numberFormat.format(Number(row.p95_ms))} ms</td>
      <td class="numeric">${currencyFormat.format(Number(row.cost_usd))}</td>
    </tr>`).join("");
  body.innerHTML = rows;
}

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#039;",
  })[char]);
}

function updateLabels(records) {
  const count = records.length;
  document.querySelector("#result-count").textContent = `${numberFormat.format(count)} ${count === 1 ? "record" : "records"} found`;
  document.querySelector("#table-count").textContent = `${numberFormat.format(count)} ${count === 1 ? "record" : "records"}`;
  document.querySelector("#table-footer-text").textContent = count ? `Showing all ${numberFormat.format(count)} matching records` : "No records to display";
  const chosen = [];
  if (activeFilters.date) chosen.push(formatDate(activeFilters.date));
  if (activeFilters.service) chosen.push(activeFilters.service);
  if (activeFilters.region) chosen.push(activeFilters.region);
  document.querySelector("#range-label").textContent = chosen.length ? chosen.join(" · ") : "All available data";
}

async function loadUsage(filters = activeFilters) {
  clearError();
  body.innerHTML = '<tr><td colspan="7" class="loading-cell"><span class="loader"></span> Fetching service data…</td></tr>';
  try {
    const result = await apiGet("/api/usage", filters);
    const records = result.data || [];
    activeFilters = { ...filters };
    updateMetrics(records);
    updateLabels(records);
    renderRecords(records);
    document.querySelector("#last-updated").textContent = `Updated ${new Intl.DateTimeFormat("en-US", { hour: "numeric", minute: "2-digit" }).format(new Date())}`;
    setConnection(true, "API connected");
  } catch (error) {
    body.innerHTML = '<tr><td colspan="7" class="empty-cell">Could not load service data.</td></tr>';
    showError(`Could not reach the API at ${API_BASE}. Make sure the Python server is running on port 8000. ${error.message}`);
    setConnection(false, "API unavailable");
    document.querySelector("#result-count").textContent = "Data unavailable";
    document.querySelector("#table-count").textContent = "— records";
    document.querySelector("#table-footer-text").textContent = "Waiting for API connection";
  }
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  loadUsage({ date: dateInput.value, service: serviceSelect.value, region: regionSelect.value });
});

document.querySelector("#clear-button").addEventListener("click", () => {
  form.reset();
  loadUsage({});
});

refreshButton.addEventListener("click", async () => {
  try {
    await loadFilterOptions();
    await loadUsage(activeFilters);
  } catch (error) {
    showError(`Could not load filter options from ${API_BASE}. ${error.message}`);
    setConnection(false, "API unavailable");
  }
});

async function initialize() {
  try {
    await loadFilterOptions();
    await loadUsage({});
  } catch (error) {
    showError(`Could not load filter options from ${API_BASE}. Make sure the Python server is running on port 8000. ${error.message}`);
    setConnection(false, "API unavailable");
    body.innerHTML = '<tr><td colspan="7" class="empty-cell">Start the Python API server to load records.</td></tr>';
    document.querySelector("#result-count").textContent = "Data unavailable";
  }
}

initialize();
