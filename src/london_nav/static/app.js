"use strict";

const $ = (id) => document.getElementById(id);
const defaultPreferences = () => ({priority:"balanced", max_walking_m:null, max_transfers:null, avoid_steps:true});
const state = {origin: null, destination: null, markers: {}, map: null, layer: null, pick: null,
  generation: 0, requests: {}, routeController: null, latest: null, selectedIndex: 0, lessCrowded: false, preferences:defaultPreferences(), expired:false, expiryTimer:null, queryScope:"single"};
const modeNames = i18n.labels({wheelchair: "轮椅", walking: "步行", transit: "公交 / 地铁", taxi: "出租车 / 网约车"});
let locationRequest = 0;
const fields = ["origin", "destination"];

function message(text = "", error = false) {
  uiText($("form-message"), () => text);
  $("form-message").classList.toggle("error", error);
}

function updateModeHint() {
  const mode = $("travel-mode").value;
  $("profile-details").hidden = mode !== "wheelchair";
  uiText($("mode-hint"), () => ({wheelchair:t("轮椅出行 · 入口待确认"),walking:t("步行路线；如使用轮椅，请选择轮椅模式。"),transit:t("无障碍优先 · 公交与地铁换乘"),taxi:t("车辆需另行预约 · 上下车位置待确认")})[mode]);
}
function londonTime(value) { return value ? new Date(value).toLocaleTimeString(i18n.locale, {timeZone:"Europe/London",hour:"2-digit",minute:"2-digit",hour12:false}) : ""; }

function routeExpired() {
  return !!state.latest && (state.expired || Date.parse(state.latest.context_expires_at) <= Date.now());
}
function expireRoute() {
  if (!state.latest || state.expired) return;
  state.expired = true;
  uiText($("route-state"), () => t("方案已过期 · 请重新查询"));
  $("recommendation").hidden = false;
  uiText($("recommendation"), () => t("以下为上次查询结果，请重新查询后再选择。"));
  Array.from($("route-options").children).forEach((button, index) => { button.disabled = true; uiText(button, () => optionLabel(state.latest.routes[index], index)); });
  document.dispatchEvent(new CustomEvent("nav:expired"));
}
function checkRouteExpiry() { if (routeExpired()) expireRoute(); }
document.addEventListener("visibilitychange", checkRouteExpiry);
window.addEventListener("focus", checkRouteExpiry);

function clearRoute() {
  state.generation++;
  state.routeController?.abort();
  state.routeController = null;
  state.latest = null;
  state.expired = false;
  clearTimeout(state.expiryTimer);
  if (state.layer) state.layer.remove();
  state.layer = null;
  $("results").hidden = true;
  $("plan-button").disabled = false;
  uiText($("plan-label"), () => t("查找路线"));
  uiText($("route-state"), () => state.origin && state.destination ? t("起终点已选择，等待查询") : t("等待选择起终点"));
  message();
  updateModeHint();
  document.dispatchEvent(new CustomEvent("nav:change"));
}

function setPicker(field) {
  state.pick = field;
  fields.forEach((f) => $("pick-" + f).setAttribute("aria-pressed", String(field === f)));
  $("map").classList.toggle("picking", !!field);
  uiText($("map-hint"), () => field ? t`点击地图，设置${field === "origin" ? t("起点") : t("终点")}` : t("可放大地图查看路线；入口与现场条件仍需确认"));
  if (field && matchMedia("(max-width: 650px)").matches) $("map").scrollIntoView({behavior: "smooth", block: "center"});
}

function selectPlace(field, place) {
  state.requests[field]?.abort();
  state[field] = place;
  $(field + "-input").value = place.label;
  uiText($(field + "-selected"), () => t`已选择 · ${place.lat.toFixed(5)}, ${place.lon.toFixed(5)}`);
  $(field + "-selected").classList.add("confirmed");
  $(field + "-results").replaceChildren();
  state.markers[field]?.remove();
  if (state.map) {
    const label = field === "origin" ? t("起") : t("终");
    const popup = document.createElement("span");
    uiText(popup, () => t`${label}点：${place.label}`);
    state.markers[field] = L.marker([place.lat, place.lon], {
      icon: L.divIcon({className: "point-marker", html: `<span>${label}</span>`, iconSize: [30, 30], iconAnchor: [15, 15]}),
      title: t`${label}点：${place.label}`,
    }).addTo(state.map).bindPopup(popup);
    if (state.origin && state.destination) {
      state.map.fitBounds([[state.origin.lat, state.origin.lon], [state.destination.lat, state.destination.lon]], {padding: [45, 45], maxZoom: 16});
    } else state.map.setView([place.lat, place.lon], 15);
  }
  clearRoute();
  setPicker(null);
}

async function api(url, options = {}) {
  let response;
  try { response = await fetch(url, {...options, headers: {...Object.fromEntries(new Headers(options.headers)), "X-Language": i18n.language}}); }
  catch (error) {
    if (error.name === "AbortError") throw error;
    throw new Error(t("无法连接本地网站，请确认启动窗口仍在运行。"));
  }
  let data;
  try { data = await response.json(); }
  catch (error) {
    if (error.name === "AbortError") throw error;
    throw new Error(t("网站返回了无法读取的数据，请稍后重试。"));
  }
  i18n.register(data.translations);
  if (!response.ok) throw new Error(i18n.translate(data.error?.message) || t("请求未完成，请稍后重试。"));
  return data;
}

async function search(field) {
  const query = $(field + "-input").value.trim();
  if (query.length < 2) { message(t("请输入至少两个字符的地点名称，英文地址通常更容易找到。"), true); return; }
  state.requests[field]?.abort();
  const controller = new AbortController();
  state.requests[field] = controller;
  const button = $(field + "-search");
  button.disabled = true;
  uiText(button, () => t("查询中"));
  $(field + "-results").replaceChildren();
  message();
  try {
    const data = await api("/api/places?q=" + encodeURIComponent(query) + "&travel_mode=" + $("travel-mode").value, {signal: controller.signal});
    if (controller !== state.requests[field] || controller.signal.aborted) return;
    if (!data.places.length) { message(t("没有找到伦敦范围内的匹配地点。请尝试英文名称、完整地址，或在地图上选点。"), true); return; }
    for (const place of data.places) {
      const li = document.createElement("li"), choice = document.createElement("button");
      choice.type = "button";
      choice.textContent = place.label;
      choice.addEventListener("click", () => selectPlace(field, place));
      li.append(choice);
      $(field + "-results").append(li);
    }
    message([t`请选择${field === "origin" ? t("起点") : t("终点")}搜索结果，确认具体位置。`, ...(data.warnings || [])].join(" "));
  } catch (error) {
    if (error.name !== "AbortError" && controller === state.requests[field] && !controller.signal.aborted) message(error.message, true);
  } finally {
    if (controller === state.requests[field]) { button.disabled = false; uiText(button, () => t("搜索")); }
  }
}

function distance(m) { if (m == null) return t("未提供"); return m >= 1000 ? t`${(m / 1000).toFixed(2)} 公里` : t`${Math.round(m)} 米`; }
function duration(seconds) { const minutes = Math.max(1, Math.round(seconds / 60)); return minutes >= 60 ? t`${Math.floor(minutes / 60)} 小时 ${minutes % 60} 分` : t`${minutes} 分钟`; }

function routeTimeLabel(route) {
  if (route.query_scope !== "all" && !(route.travel_mode === "transit" && route.time_basis)) return duration(route.duration_s);
  if (route.travel_mode === "taxi") return t("行车 ") + duration(route.duration_s) + t(" · 候车待定");
  if (route.travel_mode === "transit") return route.comparison_duration_s == null ? duration(route.duration_s) + t(" · 出发等待待定") : t("含等待 ") + duration(route.comparison_duration_s);
  return duration(route.duration_s);
}

function showRoute(data, index = data.analysis?.recommended_index ?? 0, renderOnly = false) {
  if (!renderOnly && state.latest === data && routeExpired()) { expireRoute(); return; }
  const route = data.routes[index];
  if (!renderOnly) {
    state.latest = data;
    state.expired = false;
    clearTimeout(state.expiryTimer);
    state.expiryTimer = setTimeout(checkRouteExpiry, Math.max(0, Date.parse(data.context_expires_at) - Date.now()));
    state.selectedIndex = index;
    state.queryScope = data.query_scope || "single";
    if (state.queryScope === "all") { $("travel-mode").value = route.travel_mode; updateModeHint(); }
    state.layer?.remove();
    if (state.map) {
      state.layer = L.geoJSON(route.geometry, {style: {color: "#3d6558", weight: 5, opacity: 0.95}}).addTo(state.map);
      state.map.fitBounds(state.layer.getBounds(), {padding: [40, 40]});
    }
  }
  i18n.register(data.translations);
  window.roadworksUi?.renderRoute(route.roadworks || null);
  $("route-options").replaceChildren();
  data.routes.forEach((option, i) => {
    if (data.routes.length === 1) return;
    const button = document.createElement("button"); button.type = "button";
    button.setAttribute("aria-pressed", String(i === index));
    uiText(button, () => optionLabel(option, i));
    button.disabled = routeExpired();
    button.addEventListener("click", () => showRoute(data, i)); $("route-options").append(button);
  });
  uiText($("distance"), () => route.travel_mode === "transit" ? t`${distance(route.walking_distance_m)} 接驳` : distance(route.distance_m));
  uiText($("duration"), () => duration(route.comparison_duration_s ?? route.duration_s));
  uiText($("result-mode"), () => modeNames[route.travel_mode] || t("轮椅"));
  const c = route.applied_constraints;
  const constraints = [];
  if (c.avoid_steps) constraints.push(t("避开台阶"));
  if (c.maximum_incline != null) constraints.push(t`坡度 ≤ ${c.maximum_incline}%`);
  if (c.minimum_width != null) constraints.push(t`宽度 ≥ ${c.minimum_width} 米`);
  if (c.maximum_sloped_kerb != null) constraints.push(t`路缘 ≤ ${Math.round(c.maximum_sloped_kerb * 100)} 厘米`);
  if (c.step_free_to_vehicle) constraints.push(t("无障碍优先 · 入口待确认"), t`${route.transfers} 次换乘`, t`下车后接驳 ${distance(route.last_mile_m)}`);
  if (route.time_basis) constraints.push(i18n.translate(route.time_basis));
  uiText($("constraints"), () => constraints.join(" · "));
  uiText($("recommendation"), () => data.analysis?.recommended_index == null ? (data.analysis?.status === "unverified" ? t("部分数据待确认，暂无法可靠推荐。") : t("当前没有符合偏好的推荐方案，以下行程仅供比较。")) : (route.recommendation || ""));
  $("recommendation").hidden = !$("recommendation").textContent;
  $("journey-legs").replaceChildren();
  for (const leg of route.legs || []) {
    const li = document.createElement("li"), heading = document.createElement("h3"), body = document.createElement("p");
    uiText(heading, () => leg.title);
    uiText(body, () => [leg.departure && `${leg.departure} → ${leg.arrival}`, leg.duration_s != null && duration(leg.duration_s), leg.distance_m != null && distance(leg.distance_m), leg.departure_time && t`${londonTime(leg.departure_time)}–${londonTime(leg.arrival_time)}（伦敦）`].filter(Boolean).join(" · "));
    const detail = document.createElement("p"); detail.className = "leg-detail"; uiText(detail, () => leg.detail);
    li.append(heading, body, detail); $("journey-legs").append(li);
  }
  $("station-evidence").replaceChildren();
  for (const check of route.station_checks || []) {
    const box = document.createElement("details"), heading = document.createElement("summary"), text = document.createElement("p");
    uiText(heading, () => `${check.name} · ${check.checked ? (check.disruptions.length ? t("有站点公告") : t("暂无故障公告")) : t("故障状态待确认")}`);
    uiText(text, () => [...check.facilities, ...check.disruptions].map(i18n.translate).join(i18n.language === "en" ? "; " : "；") || t("暂无设施详情。"));
    const note = document.createElement("p"); uiText(note, () => t("电梯与入口位置请向站务人员确认。"));
    box.append(heading,text,note); $("station-evidence").append(box);
  }
  $("limitations").replaceChildren();
  const notes = [...data.limitations, ...(route.limitations || []), ...(route.disruptions || [])];
  if (state.lessCrowded) notes.push(t("没有人流数据，未按拥挤程度筛选或排序。"));
  if (data.excluded_journeys) notes.push(t`已排除 ${data.excluded_journeys} 个有明确通行故障的方案。`);
  for (const note of notes) { const li = document.createElement("li"); uiText(li, () => note); $("limitations").append(li); }
  uiText($("snap-note"), () => route.start_offset_m == null ? t("接驳段来自 TfL，未独立验证沿途路宽、路缘和坡度。") : t`路网起点距选点约 ${Math.round(route.start_offset_m)} 米，终点距选点约 ${Math.round(route.end_offset_m)} 米。连接段未核实。`);
  $("steps").replaceChildren();
  for (const step of route.instructions) {
    const li = document.createElement("li"); uiText(li, () => `${step.text} · ${distance(step.distance_m)}`); $("steps").append(li);
  }
  $("steps").closest("details").hidden = !route.instructions.length;
  const time = new Date(route.queried_at || data.queried_at).toLocaleString(i18n.locale, {timeZone: "Europe/London", hour12: false});
  uiText($("result-source"), () => t`来源：${(route.source || data.source).name} · ${time}（伦敦时间）`);
  $("results").hidden = false;
  uiText($("route-state"), () => t("行程已更新 · 入口待确认"));
  message(route.travel_mode === "transit" && !route.station_checks_complete ? t("方案已显示，但部分站点故障查询失败，请先确认后再出发。") : t("行程已显示在地图下方。"));
  if (routeExpired()) {
    uiText($("route-state"), () => t("方案已过期 · 请重新查询"));
    uiText($("recommendation"), () => t("以下为上次查询结果，请重新查询后再选择。"));
    $("recommendation").hidden = false;
  }
  if (!renderOnly) document.dispatchEvent(new CustomEvent("nav:result", {detail: {index, count: data.routes.length, distance: route.distance_m == null ? t`${distance(route.walking_distance_m)} 接驳` : distance(route.distance_m), duration: routeTimeLabel(route), mode:modeNames[route.travel_mode], lessCrowded: state.lessCrowded}}));
}

$("route-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!state.origin || !state.destination) { message(t("请先从搜索结果或地图中确认起点和终点。"), true); return; }
  const queryScope = state.queryScope;
  clearRoute();
  const generation = state.generation;
  const controller = new AbortController();
  state.routeController = controller;
  $("plan-button").disabled = true;
  uiText($("plan-label"), () => t("正在查找…"));
  uiText($("route-state"), () => t("正在查询行程…"));
  message(t("正在为你规划行程…"));
  document.dispatchEvent(new CustomEvent("nav:loading"));
  const number = (id) => $(id).value ? Number($(id).value) : null;
  try {
    const data = await api(queryScope === "all" ? "/api/routes/compare" : "/api/routes", {method: "POST", headers: {"Content-Type": "application/json"}, signal: controller.signal,
      body: JSON.stringify({origin: state.origin, destination: state.destination, travel_mode: $("travel-mode").value, preferences:state.preferences,
        profile: {max_incline_pct: number("incline"), min_width_m: number("width"), max_kerb_m: number("kerb"), avoid_steps: true}})});
    if (generation !== state.generation || controller.signal.aborted) return;
    showRoute(data);
    document.dispatchEvent(new CustomEvent("nav:planned"));
  } catch (error) {
    if (error.name !== "AbortError" && generation === state.generation) { message(error.message, true); uiText($("route-state"), () => t("未获得路线 · 请查看提示")); document.dispatchEvent(new CustomEvent("nav:error", {detail: error.message})); }
  } finally {
    if (generation === state.generation) { state.routeController = null; $("plan-button").disabled = false; uiText($("plan-label"), () => t("查找路线")); }
  }
});

fields.forEach((field) => {
  $(field + "-search").addEventListener("click", () => search(field));
  $(field + "-input").addEventListener("keydown", (event) => { if (event.key === "Enter") { event.preventDefault(); search(field); } });
  $(field + "-input").addEventListener("input", () => {
    state.requests[field]?.abort();
    state[field] = null;
    state.markers[field]?.remove();
    uiText($(field + "-selected"), () => t("地点已修改，请重新搜索并选择"));
    $(field + "-selected").classList.remove("confirmed");
    $(field + "-results").replaceChildren();
    clearRoute();
  });
  $("pick-" + field).addEventListener("click", () => setPicker(state.pick === field ? null : field));
});
["incline", "width", "kerb", "travel-mode"].forEach((id) => $(id).addEventListener("change", () => { if (id === "travel-mode") state.queryScope = "single"; clearRoute(); }));

$("example-route").addEventListener("click", () => {
  selectPlace("origin", {id: "example-trafalgar", label: "Trafalgar Square", lon: -0.1281, lat: 51.508, source: "example"});
  selectPlace("destination", {id: "example-museum", label: "British Museum", lon: -0.1269, lat: 51.5194, source: "example"});
  message(t("已填入示例选点。点击「查找路线」调用真实服务；无障碍入口尚未核实。"));
});

$("new-route").addEventListener("click", () => {
  locationRequest++;
  $("current-location").disabled = false;
  state.lessCrowded = false;
  state.preferences = defaultPreferences();
  state.queryScope = "single";
  $("route-form").reset();
  fields.forEach((field) => {
    state.requests[field]?.abort(); state[field] = null; state.markers[field]?.remove();
    $(field + "-results").replaceChildren();
    uiText($(field + "-selected"), () => t("搜索后选择地点，或在地图上选点"));
    $(field + "-selected").classList.remove("confirmed");
  });
  clearRoute(); setPicker(null); state.map?.setView([51.514, -0.13], 13);
  $("sidebar").classList.remove("open"); $("menu-toggle").setAttribute("aria-expanded", "false");
  $("origin-input").focus();
  document.dispatchEvent(new CustomEvent("nav:reset"));
});
$("reset-map").addEventListener("click", () => state.map?.setView([51.514, -0.13], 13));
$("menu-toggle").addEventListener("click", () => {
  const open = $("sidebar").classList.toggle("open"); $("menu-toggle").setAttribute("aria-expanded", String(open));
});
document.addEventListener("keydown", (event) => { if (event.key === "Escape") { setPicker(null); $("sidebar").classList.remove("open"); $("menu-toggle").setAttribute("aria-expanded", "false"); } });
$("download-route").addEventListener("click", () => {
  if (!state.latest) return;
  const data = {type: "FeatureCollection", features: state.latest.routes.map((route) => ({type: "Feature", geometry: route.geometry,
    properties: {distance_m: route.distance_m, duration_s: route.duration_s, queried_at: state.latest.queried_at,
      dynamic_data_checked: state.latest.dynamic_data_checked, travel_mode: route.travel_mode, legs: route.legs, station_checks: route.station_checks, crowding_verified: false, attribution: state.latest.source.name, limitations: state.latest.limitations}}))};
  data.features.forEach((feature,index)=>{feature.properties.roadworks=state.latest.routes[index].roadworks;});
  const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], {type: "application/geo+json"}));
  const a = document.createElement("a"); a.href = url; a.download = "london-wheelchair-route.geojson"; a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});

if (window.L) {
  state.map = L.map("map", {scrollWheelZoom: false}).setView([51.514, -0.13], 13);
  const tiles = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {maxZoom: 19, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>'}).addTo(state.map);
  tiles.on("tileerror", () => { uiText($("map-hint"), () => t("部分底图未能加载，请检查网络；路线查询仍可使用。")); });
  state.map.on("click", (event) => {
    if (!state.pick) return;
    const {lat, lng} = event.latlng;
    if (lng < -0.52 || lng > 0.34 || lat < 51.28 || lat > 51.70) { message(t("请在伦敦查询范围内选点。"), true); return; }
    selectPlace(state.pick, {id: `map-${lat.toFixed(6)}-${lng.toFixed(6)}`, label: t`地图选点 ${lat.toFixed(5)}, ${lng.toFixed(5)}`, lat, lon: lng, source: "map"});
  });
} else { uiText($("map-hint"), () => t("地图组件未能加载，请刷新页面；仍可搜索地点并查询文字路线。")); }
window.roadworksUi?.connect(state.map,api);
api("/api/status").then((data) => { uiText($("api-status"), () => data.ors_configured ? t("路线服务已配置") : t("路线服务待配置 · 请填写 api/.env 并重启")); })
  .catch(() => { uiText($("api-status"), () => t("无法读取配置状态")); });

// Explicit bridge keeps the conversation and the original planner in sync.
window.navigationUi = {
  api,
  snapshot: () => ({origin: state.origin, destination: state.destination, lessCrowded: state.lessCrowded,
    travelMode: $("travel-mode").value, modeName: modeNames[$("travel-mode").value], originQuery: $("origin-input").value, destinationQuery: $("destination-input").value,
    preferences:{...state.preferences}, contextId:state.latest?.context_id || null, selectedIndex:state.latest ? state.selectedIndex : null,
    queryScope:state.queryScope, hasResults:!!state.latest, expired:routeExpired(), queriedAt:state.latest?.queried_at || null,
    routeCount: routeExpired() ? 0 : (state.latest?.routes.length || 0), generation: state.generation,
    conditions: [$("incline").selectedOptions[0].text, $("width").selectedOptions[0].text, $("kerb").selectedOptions[0].text]}),
  routeOptions: () => (state.latest?.routes || []).map((route, index) => ({index, generation:state.generation, selected:index === state.selectedIndex, disabled:routeExpired(),
    label:optionLabel(route, index)})),
  selectRoute: (index, generation) => {
    if (routeExpired()) { expireRoute(); return false; }
    if (generation !== state.generation || !Number.isInteger(index) || !state.latest?.routes[index]) return false;
    showRoute(state.latest, index); return true;
  },
  setPreferences: (preferences, analysis = null) => {
    const changed = JSON.stringify(state.preferences) !== JSON.stringify(preferences);
    state.preferences = {...preferences};
    if (changed && state.routeController) clearRoute();
    if (state.latest && analysis && !routeExpired()) {
      state.latest.analysis = analysis;
      uiText($("recommendation"), () => analysis.recommended_index == null ? (analysis.status === "unverified" ? t("部分数据待确认，暂无法可靠推荐。") : t("当前没有符合偏好的推荐方案，以下行程仅供比较。")) : "");
      $("recommendation").hidden = !$("recommendation").textContent;
      showRoute(state.latest, state.selectedIndex, true);
    }
  },
  expireRoute,
  selectPlace,
  setQuery: (field, query) => { $(field + "-input").value = query; $(field + "-input").dispatchEvent(new Event("input")); },
  setMode: (mode) => { if (modeNames[mode] && ($("travel-mode").value !== mode || state.queryScope === "all")) { $("travel-mode").value = mode; state.queryScope = "single"; clearRoute(); } },
  setCrowding: (value) => { if (state.lessCrowded !== value) { state.lessCrowded = value; clearRoute(); } },
  compareModes: () => { if (!$("plan-button").disabled) { state.queryScope = "all"; $("route-form").requestSubmit(); } },
  plan: () => { if (!$("plan-button").disabled) $("route-form").requestSubmit(); },
};

$("current-location").addEventListener("click", () => {
  if (!navigator.geolocation) { message(t("浏览器不支持定位，请输入起点。"), true); return; }
  const request = ++locationRequest, generation = state.generation;
  $("current-location").disabled = true;
  message(t("请允许浏览器读取位置；定位仅用于本次起点选择。"));
  navigator.geolocation.getCurrentPosition(position => {
    if (request !== locationRequest) return;
    $("current-location").disabled = false;
    if (generation !== state.generation) return;
    const {latitude: lat, longitude: lon, accuracy} = position.coords;
    if (!Number.isFinite(lat) || !Number.isFinite(lon) || lon < -0.52 || lon > 0.34 || lat < 51.28 || lat > 51.70) {
      message(t("当前位置不在伦敦查询范围，请输入起点。"), true); return;
    }
    selectPlace("origin", {id:"current-location", label:t("当前位置"), lat, lon, source:"current_location"});
    message(t`已选择当前位置，定位精度约 ${Math.round(accuracy)} 米。请在地图上确认起点；查找路线时位置会发送给路线服务。`);
  }, error => {
    if (request !== locationRequest) return;
    $("current-location").disabled = false;
    if (generation !== state.generation) return;
    message(error.code === 1 ? t("定位权限未开启，请手动输入起点或允许浏览器定位。") : t("暂时无法定位，请重试或输入起点。"), true);
  }, {enableHighAccuracy:true, timeout:15000, maximumAge:0});
});

updateModeHint();

$("transit-example").addEventListener("click", () => {
  $("travel-mode").value = "transit";
  selectPlace("origin", {id:"tfl:940GZZLUWLO", label:t("Waterloo Underground Station · TfL 车站"), lon:-0.11478, lat:51.503299, source:"tfl"});
  selectPlace("destination", {id:"example-museum", label:"British Museum", lon:-0.1269, lat:51.5194, source:"example"});
  message(t("已填入公共交通示例，点击查找路线。"));
});

function optionLabel(route, index) {
  return `${t("方案 ")}${index + 1}${!routeExpired() && state.latest?.analysis?.recommended_index === index ? t(" · 推荐") : ""} · ${modeNames[route.travel_mode]} · ${routeTimeLabel(route)}${route.transfers != null ? " · " + route.transfers + t(" 次换乘") : ""}${route.departure_time ? " · " + londonTime(route.departure_time) + t(" 出发") : ""}`;
}
document.addEventListener('language:change', () => {
  updateModeHint();
  if (state.latest) showRoute(state.latest, state.selectedIndex, true);
  for (const field of fields) {
    const marker=state.markers[field], place=state[field];
    if (!marker || !place) continue;
    const letter=t(field === 'origin' ? '起' : '终');
    marker.setIcon(L.divIcon({className:'point-marker',html:`<span>${letter}</span>`,iconSize:[30,30],iconAnchor:[15,15]}));
    const popup=document.createElement('span');
    popup.textContent=`${t(field === 'origin' ? '起点' : '终点')}: ${place.label}`;
    marker.setPopupContent(popup);
    marker.getElement()?.setAttribute('title',popup.textContent);
  }
  // Language changes never alter selected points or trigger navigation requests.
});
