const $ = (selector) => document.querySelector(selector);

const elements = {
  hotelSelect: $("#hotel-select"), hotelHint: $("#hotel-hint"), editHotel: $("#edit-hotel"),
  searchForm: $("#search-form"), searchButton: $("#search-button"), resultsPanel: $(".results-panel"),
  empty: $("#empty-state"), loading: $("#loading-state"), error: $("#error-state"),
  errorMessage: $("#error-message"), results: $("#results"), resultsBody: $("#results-body"),
  areaResults: $("#area-results"), areaResultsBody: $("#area-results-body"),
  statusList: $("#status-list"), dialog: $("#register-dialog"), registerForm: $("#register-form"),
  registerError: $("#register-error"), saveHotel: $("#save-hotel")
};

const state = { hotels: [], mode: "hotel" };
const statusLabels = {
  success: "取得成功", sold_out: "満室", access_blocked: "アクセス制限",
  parse_failed: "料金解析失敗", no_offers: "料金なし", not_listed: "正規掲載なし",
  skipped: "スキップ", error: "エラー", unknown: "未確認"
};

function localDate(offset) {
  const value = new Date();
  value.setDate(value.getDate() + offset);
  return `${value.getFullYear()}-${String(value.getMonth() + 1).padStart(2, "0")}-${String(value.getDate()).padStart(2, "0")}`;
}

function setInitialDates() {
  $("#window-start").value = localDate(14);
  $("#window-end").value = localDate(19);
}

function selectedHotel() {
  return state.hotels[Number(elements.hotelSelect.value)] || null;
}

function setView(view, message = "") {
  elements.empty.hidden = view !== "empty";
  elements.loading.hidden = view !== "loading";
  elements.error.hidden = view !== "error";
  elements.results.hidden = view !== "results";
  elements.areaResults.hidden = view !== "area-results";
  elements.resultsPanel.setAttribute("aria-busy", view === "loading" ? "true" : "false");
  elements.errorMessage.textContent = message;
}

function setSearchMode(mode) {
  state.mode = mode;
  const areaMode = mode === "area";
  $("#hotel-mode").classList.toggle("active", !areaMode);
  $("#area-mode").classList.toggle("active", areaMode);
  $("#hotel-mode").setAttribute("aria-selected", areaMode ? "false" : "true");
  $("#area-mode").setAttribute("aria-selected", areaMode ? "true" : "false");
  $("#hotel-field").hidden = areaMode;
  elements.hotelSelect.required = !areaMode;
  elements.hotelSelect.disabled = areaMode;
  $("#destination-field").hidden = !areaMode;
  $("#destination").required = areaMode;
  $("#room-filter-section").hidden = areaMode;
  elements.editHotel.hidden = areaMode;
  elements.searchButton.querySelector("span").textContent = areaMode ? "ホテル候補を検索" : "最安日を検索";
  setView("empty");
}

async function api(url, options = {}) {
  const response = await fetch(url, options);
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = Array.isArray(body.detail)
      ? body.detail.map((item) => item.msg).join(" / ")
      : body.detail;
    throw new Error(detail || `通信エラー (${response.status})`);
  }
  return body;
}

async function loadHotels(preferredName = "") {
  const body = await api("/api/hotels");
  state.hotels = body.hotels || [];
  elements.hotelSelect.replaceChildren(new Option("ホテルを選択", ""));
  state.hotels.forEach((hotel, index) => {
    const label = hotel.city ? `${hotel.name}（${hotel.city}）` : hotel.name;
    elements.hotelSelect.add(new Option(label, String(index)));
  });
  const preferredIndex = state.hotels.findIndex((hotel) => hotel.name === preferredName);
  if (preferredIndex >= 0) elements.hotelSelect.value = String(preferredIndex);
  if (!preferredName && state.hotels.length === 1) elements.hotelSelect.value = "0";
  updateHotelHint();
}

function updateHotelHint() {
  const hotel = selectedHotel();
  elements.editHotel.disabled = !hotel;
  if (!hotel) {
    elements.hotelHint.textContent = state.hotels.length
      ? "比較するホテルを選んでください。"
      : "最初にホテルと正規掲載URLを登録してください。";
    return;
  }
  const platforms = [...new Set([
    ...Object.keys(hotel.urls || {}),
    ...Object.keys(hotel.ids || {})
  ])].map(platformName);
  elements.hotelHint.textContent = `登録済みサイト: ${platforms.join(" / ") || "なし"}`;
}

function price(value, currency = "JPY") {
  if (value === null || value === undefined) return "—";
  return new Intl.NumberFormat("ja-JP", { style: "currency", currency, maximumFractionDigits: 0 }).format(Number(value));
}

function shortDate(value) {
  const date = new Date(`${value}T00:00:00`);
  return `${date.getMonth() + 1}月${date.getDate()}日`;
}

function platformName(value) {
  return { trip: "Trip.com", booking: "Booking.com", agoda: "Agoda", google_hotels: "Google Hotels", rakuten: "楽天トラベル" }[value] || value;
}

function renderChildAgeFields() {
  const count = Number($("#children").value);
  const section = $("#child-age-section");
  const container = $("#child-age-fields");
  const previous = [...container.querySelectorAll("select")].map((select) => select.value);
  const previousAges = [...container.querySelectorAll(".child-age")].map((select) => select.value);
  const previousCategories = [...container.querySelectorAll(".child-category")].map((select) => select.value);
  container.replaceChildren();
  section.hidden = count === 0;
  for (let index = 0; index < count; index += 1) {
    const label = document.createElement("label");
    label.className = "field";
    const title = document.createElement("span");
    title.textContent = `子ども${index + 1}`;
    const select = document.createElement("select");
    select.className = "child-age";
    select.setAttribute("aria-label", `子ども${index + 1}の年齢`);
    for (let age = 0; age <= 17; age += 1) {
      select.add(new Option(age === 0 ? "0歳（乳児）" : `${age}歳`, String(age)));
    }
    select.value = previousAges[index] ?? previous[index] ?? "0";
    const category = document.createElement("select");
    category.className = "child-category";
    category.setAttribute("aria-label", `子ども${index + 1}の楽天料金区分`);
    [
      ["elementary_upper", "小学生高学年"],
      ["elementary_lower", "小学生低学年"],
      ["infant_meal_bed", "幼児（食事・布団あり）"],
      ["infant_meal_only", "幼児（食事のみ）"],
      ["infant_bed_only", "幼児（布団のみ）"],
      ["infant_no_meal_bed", "幼児（食事・布団なし）"]
    ].forEach(([value, text]) => category.add(new Option(text, value)));
    category.value = previousCategories[index]
      ?? (Number(select.value) >= 10 ? "elementary_upper" : Number(select.value) >= 6 ? "elementary_lower" : "infant_no_meal_bed");
    label.append(title, select, category);
    container.append(label);
  }
}

function selectedRoomFilters() {
  const presets = [...document.querySelectorAll('input[name="room-filter"]:checked')]
    .map((input) => input.value);
  const keywords = $("#room-keywords").value.split(/[、,]/)
    .map((value) => value.trim()).filter(Boolean);
  return [...new Set([...presets, ...keywords])];
}

function appendCell(row, text, className = "") {
  const cell = document.createElement("td");
  cell.textContent = text;
  if (className) cell.className = className;
  row.append(cell);
  return cell;
}

function renderResults(data) {
  const best = data.best_overall;
  if (best) {
    $("#best-dates").textContent = `${shortDate(best.checkin)} → ${shortDate(best.checkout)}`;
    $("#best-room").textContent = [best.room_name, best.meal_plan, best.cancellation_policy].filter(Boolean).join(" ／ ");
    $("#best-platform").textContent = platformName(best.platform);
    $("#best-price").textContent = price(best.final_price, best.currency);
    $("#best-nightly").textContent = best.nightly_price ? `1泊換算 ${price(best.nightly_price, best.currency)}` : "宿泊期間の合計";
  } else {
    const hasRoomFilters = (data.request?.room_filters || []).length > 0;
    $("#best-dates").textContent = hasRoomFilters ? "条件に合う部屋なし" : "比較可能な料金なし";
    $("#best-room").textContent = hasRoomFilters
      ? `指定条件: ${data.request.room_filters.join("・")}`
      : "各サイトの取得状況をご確認ください。";
    $("#best-platform").textContent = "—";
    $("#best-price").textContent = "—";
    $("#best-nightly").textContent = "";
  }

  elements.resultsBody.replaceChildren();
  elements.statusList.replaceChildren();
  (data.stays || []).forEach((stay) => {
    const row = document.createElement("tr");
    appendCell(row, stay.checkin);
    appendCell(row, stay.checkout);
    appendCell(row, stay.best_offer ? platformName(stay.best_offer.platform) : "料金取得なし", stay.best_offer ? "" : "no-rate");
    appendCell(row, stay.best_offer ? price(stay.best_offer.final_price, stay.best_offer.currency) : "—", "price-cell");
    const linkCell = appendCell(row, "");
    if (stay.best_offer?.source_url) {
      const link = document.createElement("a");
      link.className = "rate-link"; link.textContent = "予約ページ ↗"; link.href = stay.best_offer.source_url;
      link.target = "_blank"; link.rel = "noopener noreferrer"; linkCell.append(link);
    }
    elements.resultsBody.append(row);

    const dateLabel = document.createElement("div");
    dateLabel.className = "status-date";
    dateLabel.textContent = `${stay.checkin} ～ ${stay.checkout}`;
    elements.statusList.append(dateLabel);
    Object.entries(stay.statuses || {}).forEach(([platform, status]) => {
      const item = document.createElement("div"); item.className = "status-row";
      const platformElement = document.createElement("span"); platformElement.textContent = platformName(platform);
      const statusElement = document.createElement("span"); statusElement.className = "status-code"; statusElement.textContent = statusLabels[status] || status;
      const diagnosisElement = document.createElement("span"); diagnosisElement.textContent = stay.diagnoses?.[platform] || "";
      item.append(platformElement, statusElement, diagnosisElement); elements.statusList.append(item);
    });
  });
  $("#generated-at").textContent = `取得: ${new Date(data.generated_at).toLocaleString("ja-JP")}`;
  setView("results");
}

function addTemporaryHotel(candidate, destination) {
  let index = state.hotels.findIndex((hotel) => hotel.name === candidate.hotel_name && hotel.urls?.trip === candidate.source_url);
  if (index < 0) {
    state.hotels.push({ name: candidate.hotel_name, city: destination, aliases: [], strict: true, urls: { trip: candidate.source_url } });
    index = state.hotels.length - 1;
    elements.hotelSelect.add(new Option(`${candidate.hotel_name}（${destination}）`, String(index)));
  }
  elements.hotelSelect.value = String(index);
  updateHotelHint();
}

function renderAreaResults(data) {
  elements.areaResultsBody.replaceChildren();
  $("#area-title").textContent = `${data.request.destination}のホテル候補`;
  $("#area-generated-at").textContent = `${data.searched_stays}日程を検索`;
  (data.results || []).forEach((candidate) => {
    const row = document.createElement("tr");
    const hotelCell = appendCell(row, "");
    const name = document.createElement("span"); name.className = "hotel-result-name"; name.textContent = candidate.hotel_name;
    const room = document.createElement("span"); room.className = "hotel-result-room"; room.textContent = candidate.room_name || "部屋名は予約ページで確認";
    hotelCell.append(name, room);
    appendCell(row, `${candidate.checkin} ～ ${candidate.checkout}`);
    appendCell(row, price(candidate.display_price, candidate.currency), "price-cell");
    const actionCell = appendCell(row, "");
    const button = document.createElement("button"); button.className = "compare-button"; button.type = "button"; button.textContent = "このホテルを比較";
    button.addEventListener("click", () => {
      addTemporaryHotel(candidate, data.request.destination);
      setSearchMode("hotel");
      window.setTimeout(() => elements.searchForm.requestSubmit(), 0);
    });
    actionCell.append(button); elements.areaResultsBody.append(row);
  });
  const warnings = data.warnings || [];
  $("#area-warnings").hidden = warnings.length === 0;
  $("#area-warnings").textContent = warnings.join(" ／ ");
  if (!data.results?.length) {
    setView("error", warnings[warnings.length - 1] || "条件に合うホテルを取得できませんでした。");
    return;
  }
  setView("area-results");
}

elements.searchForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const start = $("#window-start").value;
  const end = $("#window-end").value;
  if (end <= start) { setView("error", "候補期間の終了日は開始日より後にしてください。"); return; }
  const shared = {
    window_start: start, window_end: end, nights: Number($("#nights").value),
    adults: Number($("#adults").value), children: Number($("#children").value),
    children_ages: [...document.querySelectorAll(".child-age")].map((select) => Number(select.value)),
    children_categories: [...document.querySelectorAll(".child-category")].map((select) => select.value),
    currency: "JPY", locale: "ja-JP"
  };
  if (state.mode === "area") {
    const destination = $("#destination").value.trim();
    if (!destination) { setView("error", "行き先を入力してください。"); return; }
    elements.searchButton.disabled = true; setView("loading");
    try {
      const result = await api("/meta/search/trip-area", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ...shared, destination, limit: 20 }) });
      renderAreaResults(result);
    } catch (error) {
      setView("error", `${error.message} PowerShellの画面に詳しい情報が表示されている場合があります。`);
    } finally { elements.searchButton.disabled = false; }
    return;
  }
  const hotel = selectedHotel();
  if (!hotel) { setView("error", "ホテルを選択してください。"); return; }
  const payload = {
    ...shared, hotel_name: hotel.name, city: hotel.city,
    room_filters: selectedRoomFilters(),
    market: "JP", known_urls: hotel.urls || {}, verified_urls_only: true,
    known_ids: hotel.ids || {},
    include_fallback_offers: false
  };
  elements.searchButton.disabled = true; setView("loading");
  try {
    const result = await api("/meta/quote/date-window", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
    renderResults(result);
  } catch (error) {
    setView("error", `${error.message} PowerShellの画面に詳しい情報が表示されている場合があります。`);
  } finally { elements.searchButton.disabled = false; }
});

function clearRegisterForm() {
  elements.registerForm.reset();
  $("#register-strict").checked = true;
  elements.registerError.hidden = true;
  elements.registerError.textContent = "";
}

function openRegister(hotel = null) {
  clearRegisterForm();
  if (hotel) {
    $("#register-name").value = hotel.name || ""; $("#register-city").value = hotel.city || "";
    $("#register-aliases").value = (hotel.aliases || []).join(", "); $("#register-strict").checked = hotel.strict !== false;
    $("#register-trip").value = hotel.urls?.trip || ""; $("#register-agoda").value = hotel.urls?.agoda || "";
    $("#register-booking").value = hotel.urls?.booking || ""; $("#register-google").value = hotel.urls?.google_hotels || "";
    $("#register-rakuten").value = hotel.urls?.rakuten || ""; $("#register-rakuten-id").value = hotel.ids?.rakuten || "";
  }
  elements.dialog.showModal();
}

$("#open-register").addEventListener("click", () => openRegister());
$("#hotel-mode").addEventListener("click", () => setSearchMode("hotel"));
$("#area-mode").addEventListener("click", () => setSearchMode("area"));
elements.editHotel.addEventListener("click", () => openRegister(selectedHotel()));
$("#close-register").addEventListener("click", () => elements.dialog.close());
$("#cancel-register").addEventListener("click", () => elements.dialog.close());
elements.dialog.addEventListener("click", (event) => { if (event.target === elements.dialog) elements.dialog.close(); });
elements.hotelSelect.addEventListener("change", updateHotelHint);
$("#children").addEventListener("change", renderChildAgeFields);

elements.registerForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const urls = {
    trip: $("#register-trip").value.trim(), agoda: $("#register-agoda").value.trim(),
    booking: $("#register-booking").value.trim(), google_hotels: $("#register-google").value.trim(),
    rakuten: $("#register-rakuten").value.trim()
  };
  Object.keys(urls).forEach((key) => { if (!urls[key]) delete urls[key]; });
  const name = $("#register-name").value.trim();
  const payload = {
    name, city: $("#register-city").value.trim(),
    aliases: $("#register-aliases").value.split(",").map((item) => item.trim()).filter(Boolean),
    strict: $("#register-strict").checked, urls,
    ids: { rakuten: $("#register-rakuten-id").value.trim() }
  };
  elements.saveHotel.disabled = true; elements.registerError.hidden = true;
  try {
    await api("/api/hotels", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
    await loadHotels(name); elements.dialog.close(); setView("empty");
  } catch (error) {
    elements.registerError.textContent = error.message; elements.registerError.hidden = false;
  } finally { elements.saveHotel.disabled = false; }
});

setInitialDates();
renderChildAgeFields();
loadHotels().catch((error) => setView("error", `ホテル一覧を読み込めませんでした: ${error.message}`));
