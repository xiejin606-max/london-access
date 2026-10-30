"use strict";

(() => {
  const el = (id) => document.getElementById(id);
  const nav = window.navigationUi;
  let draft = {origin_query: null, destination_query: null, less_crowded: false, travel_mode:"wheelchair"};
  let history = [], pendingComparison = false;
  let coachState = {}, lastReviewedContext = null;
  let selectedModel = null;
  const chatHelp = () => t("请选择准确地点。实时人流与施工信息暂不可用。");
  function showModelHelp() {
    const label = el("chat-model").selectedOptions[0]?.textContent || t("所选模型");
    uiText(el("chat-help"), () => selectedModel === "local" ? chatHelp() :
      t`${chatHelp()} 发送后，最近对话、行程草稿、偏好及路线摘要将交给 ${label} 理解。`);
  }
  let controller = null, revision = 0, ownChange = false, active = false;
  const names = i18n.labels({origin:"起点", destination:"终点"});
  const aliases = {"大英博物馆": "British Museum", "特拉法加广场": "Trafalgar Square", "伦敦眼": "London Eye", "滑铁卢车站": "Waterloo Station", "国王十字车站": "King's Cross Station", "海德公园": "Hyde Park", "大本钟": "Big Ben", "白金汉宫": "Buckingham Palace"};

  function say(text, role = "assistant") {
    history.push({role, content:text.slice(0,1000)}); history = history.slice(-8);
    const row = document.createElement("div"); row.className = "chat-message " + role;
    const label = document.createElement("span"); label.className = "chat-role"; uiText(label, () => role === "user" ? t("你") : t("路线助手"));
    const body = document.createElement("p"); body.textContent = text;
    row.append(label, body); el("chat-messages").append(row);
    // Session-only display, with a bounded DOM. Never save chats in browser storage.
    while (el("chat-messages").children.length > 30) el("chat-messages").firstElementChild.remove();
    el("chat-messages").scrollTop = el("chat-messages").scrollHeight;
  }

  function status(text, error = false) {
    uiText(el("chat-status"), () => text);
    el("chat-status").classList.toggle("error", error);
  }

  function stop() {
    revision++;
    controller?.abort(); controller = null;
    el("chat-send").disabled = false;
    uiText(el("chat-send"), () => "↑");
    el("chat-actions").replaceChildren();
    status("");
  }

  function syncDraft() {
    const current = nav.snapshot();
    draft = {origin_query: current.originQuery.trim() || null, destination_query: current.destinationQuery.trim() || null, less_crowded: current.lessCrowded, travel_mode:current.travelMode};
    el("chat-preference").hidden = !draft.less_crowded;
    renderPreferences();
  }

  function renderPreferences(syncInputs = true) {
    const p = nav.snapshot().preferences;
    if (syncInputs) {
    el("preference-priority").value = p.priority;
    el("preference-walking").value = p.max_walking_m ?? "";
    el("preference-transfers").value = p.max_transfers ?? "";
    }
    const labels = {balanced:t("综合推荐"), fewest_transfers:t("少换乘优先"), least_walking:t("少走路优先"), fastest:t("用时短优先"), wheelchair:t("轮椅适用优先")};
    const parts = [labels[p.priority]];
    if (p.max_walking_m != null) parts.push(t`接驳 / 路程 ≤ ${p.max_walking_m} 米`);
    if (p.max_transfers != null) parts.push(t`换乘 ≤ ${p.max_transfers} 次`);
    uiText(el("preference-summary"), () => parts.join(" · "));
    el("reset-preferences").hidden = p.priority === "balanced" && p.max_walking_m == null && p.max_transfers == null;
  }

  function changePlanner(action) {
    ownChange = true;
    try { action(); } finally { ownChange = false; }
  }

  function confirmation() {
    el("chat-confirm")?.remove();
    const current = nav.snapshot();
    if (!current.origin || !current.destination) return;
    const box = document.createElement("div"); box.id = "chat-confirm"; box.className = "chat-confirm";
    const summary = document.createElement("p");
    uiText(summary, () => `${current.origin.label} → ${current.destination.label}`);
    const conditions = document.createElement("p"); conditions.className = "chat-condition-note";
    uiText(conditions, () => current.modeName);
    const button = document.createElement("button"); button.type = "button"; button.className = "chat-plan-button";
    uiText(button, () => pendingComparison ? t("确认并比较出行方式") : current.lessCrowded ? t("确认并规划（人流未核验）") : t("确认并规划行程"));
    button.addEventListener("click", () => { button.disabled = true; pendingComparison ? nav.compareModes() : nav.plan(); pendingComparison = false; });
    box.append(summary, conditions, button); el("chat-actions").append(box);
  }

  function syncModeButtons() {
    const mode = nav.snapshot().travelMode;
    document.querySelectorAll("[data-chat-mode]").forEach(button => button.setAttribute("aria-pressed", String(button.dataset.chatMode === mode)));
  }

  function renderOptions() {
    const options = nav.routeOptions();
    const current = nav.snapshot();
    el("journey-tools").hidden = !current.hasResults;
    uiText(el("journey-freshness"), () => current.expired ? t("资料已过期，请重新查询") : (current.queriedAt ? new Date(current.queriedAt).toLocaleTimeString(i18n.locale, {timeZone:"Europe/London",hour:"2-digit",minute:"2-digit"}) + t(" 查询") : ""));
    document.querySelectorAll("[data-assistant-message]").forEach(button => button.disabled = current.expired && button.dataset.assistantMessage !== "比较出行方式");
    el("chat-route-options").replaceChildren();
    el("chat-route-options").hidden = !options.length;
    if (!options.length) return;
    const title = document.createElement("h3"); uiText(title, () => t("选择方案")); el("chat-route-options").append(title);
    for (const option of options) {
      const button = document.createElement("button"); button.type = "button"; uiText(button, () => option.label);
      button.setAttribute("aria-pressed", String(option.selected));
      button.disabled = option.disabled;
      button.addEventListener("click", () => {
        stop(); active = true;
        if (!nav.selectRoute(option.index, option.generation)) { renderOptions(); status(t("方案已更新，请重新选择。")); }
      });
      el("chat-route-options").append(button);
    }
  }

  function helpLink(topic) {
    const targets = {decision:"decision-controls",travel_mode:"chat-mode-controls",route_choices:nav.snapshot().routeCount ? "chat-route-options" : "planner",current_location:"current-location",planning:"planner"};
    const button = document.createElement("button"); button.type = "button"; button.className = "small-button";
    uiText(button, () => ({decision:t("查看智能建议"),travel_mode:t("查看出行方式"),route_choices:t("查看方案"),current_location:t("查看定位按钮"),planning:t("开始规划")})[topic] || t("查看行程"));
    button.addEventListener("click", () => {
      const target = el(targets[topic] || "planner"); target.scrollIntoView({behavior:"smooth",block:"center"});
      const focus = target.matches("button") ? target : target.querySelector("button, input, select"); focus?.focus({preventScroll:true});
    });
    el("chat-actions").append(button);
  }

  async function candidates(field, query, signal, version) {
    const current = nav.snapshot();
    if (!query || (current[field] && current[field].label === query)) return;
    const section = document.createElement("section"); section.className = "chat-candidates";
    const heading = document.createElement("h3"); uiText(heading, () => t`确认${names[field]} · ${query}`);
    const note = document.createElement("p"); note.className = "chat-candidate-note";
    const searchText = aliases[query] || query;
    const candidateNote = () => aliases[query] ? t`使用英文名称 ${searchText} 搜索。请选择具体位置，地点中心不一定是无障碍入口。` : t("请选择具体位置，地点中心不一定是无障碍入口。");
    uiText(note, candidateNote);
    section.append(heading, note); el("chat-actions").append(section);
    try {
      const data = await nav.api("/api/places?q=" + encodeURIComponent(searchText) + "&travel_mode=" + (pendingComparison ? "transit" : draft.travel_mode), {signal});
      if (version !== revision || signal.aborted) return;
      if (!data.places.length) { uiText(note, () => t("没有匹配结果。请在对话中补充英文地址，或使用下方地图选点。")); return; }
      if (data.warnings?.length) uiText(note, () => candidateNote() + " " + data.warnings.map(i18n.translate).join(" "));
      const list = document.createElement("div"); list.className = "chat-choices";
      for (const place of data.places) {
        const button = document.createElement("button"); button.type = "button"; button.textContent = place.label;
        button.addEventListener("click", () => {
          if (version !== revision) return;
          changePlanner(() => nav.selectPlace(field, place));
          draft[field + "_query"] = place.label;
          list.replaceChildren(); uiText(note, () => t`已确认${names[field]}：${place.label}`);
          section.classList.add("chosen"); confirmation();
        });
        list.append(button);
      }
      section.append(list);
    } catch (error) {
      if (error.name !== "AbortError" && version === revision) uiText(note, () => error.message + t(" 你也可以使用下方地图选点。"));
    }
  }

  function refreshJourney() {
    stop(); active = true;
    const current = nav.snapshot();
    if (!current.origin || !current.destination) {
      say(t("请先搜索并确认起点和终点，再重新查询。")); helpLink("planning"); return;
    }
    changePlanner(() => nav.plan());
    renderOptions();
  }

  function recoveryAction(action) {
    if (action === "planning") { helpLink("planning"); return; }
    if (!["refresh", "preferences"].includes(action)) return;
    const button = document.createElement("button"); button.type = "button"; button.className = "small-button";
    uiText(button, () => action === "refresh" ? t("重新查询路线") : t("调整偏好"));
    button.addEventListener("click", action === "refresh" ? refreshJourney : () => {
      el("preference-editor").open = true; el("preference-priority").focus();
    });
    el("chat-actions").append(button);
  }

  function followups(prompts) {
    for (const text of prompts || []) {
      const button = document.createElement("button"); button.type = "button"; button.className = "small-button";
      uiText(button, () => ({"我更在意少走路，请按这个帮我综合分析":t("少走路更重要"), "我更在意少换乘，请按这个帮我综合分析":t("少换乘更重要")})[text] || text); button.addEventListener("click", () => send(text)); el("chat-actions").append(button);
    }
  }

  async function send(text, preferencesOverride = null, automatic = false, displayText = text) {
    text = text.trim();
    if (!text) { status(t("先输入你的出行需求。"), true); el("chat-input").focus(); return; }
    stop(); active = true;
    const initial = nav.snapshot();
    const version = revision;
    const request = new AbortController(); controller = request;
    const recentHistory = history.slice(-8);
    if (!automatic) {
      say(displayText, "user"); el("chat-input").value = "";
      el("chat-send").disabled = true; uiText(el("chat-send"), () => "…");
    }
    status(t("正在理解需求并核对当前方案…"));
    try {
      const data = await nav.api("/api/chat", {method: "POST", headers: {"Content-Type": "application/json"}, signal: request.signal,
        body: JSON.stringify({message: text, model_id:selectedModel, history:recentHistory, coach_state:coachState, draft, route_count: initial.routeCount, preferences:preferencesOverride || initial.preferences, route_context_id:initial.contextId, selected_index:initial.selectedIndex})});
      if (version !== revision || request.signal.aborted) return;
      coachState = data.coach_state || coachState;
      if (data.mode === "model") uiText(el("chat-mode"), () => t("规划行程 · 综合建议 · 调整偏好"));
      if (data.mode === "local_fallback") uiText(el("chat-mode"), () => t("所选模型暂不可用 · 当前使用基础助手"));
      if (data.context_expired) changePlanner(() => nav.expireRoute());
      if (data.action === "refresh") { changePlanner(() => nav.setPreferences(data.preferences)); renderPreferences(); say(data.reply); refreshJourney(); return; }
      if (data.action === "compare_modes") {
        pendingComparison = true; say(data.reply);
        changePlanner(() => nav.setPreferences(data.preferences)); renderPreferences();
        const changed = ["origin", "destination"].some(field => data.draft[field + "_query"] !== draft[field + "_query"]);
        draft = data.draft;
        if (!changed && initial.origin && initial.destination) {
          pendingComparison = false; changePlanner(() => nav.compareModes()); return;
        }
        changePlanner(() => { for (const field of ["origin", "destination"]) {
          if (draft[field + "_query"] && draft[field + "_query"] !== initial[field + "Query"]) nav.setQuery(field, draft[field + "_query"]);
        }});
        await Promise.all(["origin", "destination"].map(field => candidates(field, draft[field + "_query"], request.signal, version)));
        if (version !== revision || request.signal.aborted) return;
        confirmation(); status(t("请确认具体起终点，再比较出行方式。")); return;
      }
      if (data.action === "decision" && !data.analysis) {
        changePlanner(() => nav.setPreferences(data.preferences)); renderPreferences();
        say(data.reply); status(""); followups(data.followups);
        if (data.mode === "local_fallback") say(t("智能分析暂不可用，以上为基础建议；路线仍可正常查询。"));
        if (!initial.routeCount) confirmation();
        if (data.context_expired || initial.expired) recoveryAction("refresh");
        return;
      }
      if (data.action === "information") { say(data.reply); status(""); recoveryAction(data.next_action); return; }
      if (data.action === "advice" || data.action === "decision") {
        changePlanner(() => nav.setPreferences(data.preferences, data.analysis));
        renderPreferences(); renderOptions(); status("");
        say(data.reply); followups(data.followups);
        if (data.mode === "local_fallback") say(t("对话连接暂不可用，以上比较仍依据当前路线数据。"));
        if (data.route_index != null) {
          changePlanner(() => nav.selectRoute(data.route_index, initial.generation));
        } else if (data.analysis.recommended_index != null) {
          const button = document.createElement("button"); button.type = "button"; button.className = "small-button";
          uiText(button, () => t`采用方案 ${data.analysis.recommended_index + 1}`);
          button.addEventListener("click", () => {
            stop(); active = true;
            if (!nav.selectRoute(data.analysis.recommended_index, initial.generation)) status(t("方案已更新，请重新比较。"));
          });
          el("chat-actions").append(button);
        }
        if (data.context_expired || initial.expired) recoveryAction("refresh");
        else if (!initial.routeCount) confirmation();
        return;
      }
      if (data.action === "select_route") {
        if (!nav.selectRoute(data.route_index, initial.generation)) say(t("方案已更新，请从当前方案重新选择。"));
        return;
      }
      say(data.reply);
      if (data.action === "help") { status(""); helpLink(data.help_topic); return; }
      if (data.action === "clarify_transport") { status(t("请选择输入框下方的出行方式。")); return; }
      if (data.action === "unavailable_route") { status(""); renderOptions(); return; }
      if (data.warnings.length && (data.mode === "local_fallback" || draft.less_crowded)) say(data.warnings.join("\n"));
      if (data.mode === "local_fallback") uiText(el("chat-mode"), () => t("对话连接暂不可用，仍可选择地点与路线"));
      if (!data.recognized) { status(t("也可以使用下方表单选择具体地点。")); return; }
      if (data.mode_requested) pendingComparison = false;
      draft = data.draft;
      changePlanner(() => nav.setPreferences(data.preferences));
      renderPreferences();
      el("chat-preference").hidden = !draft.less_crowded;
      changePlanner(() => {
        nav.setCrowding(draft.less_crowded);
        nav.setMode(draft.travel_mode);
        const current = nav.snapshot();
        for (const field of ["origin", "destination"]) {
          const query = draft[field + "_query"];
          if (query && (!current[field] || current[field].label !== query)) nav.setQuery(field, query);
        }
      });
      syncModeButtons();
      renderOptions();
      const updated = nav.snapshot();
      if (initial.travelMode !== updated.travelMode && updated.origin && updated.destination) {
        changePlanner(() => nav.plan()); return;
      }
      status(t("正在查找具体地点…"));
      await Promise.all(["origin", "destination"].map(field => candidates(field, draft[field + "_query"], request.signal, version)));
      if (version !== revision || request.signal.aborted) return;
      confirmation();
      status(t("请选择候选地点，或继续告诉我缺少的信息。"));
    } catch (error) {
      if (error.name !== "AbortError" && version === revision) {
        status(error.message, true); say(t("本次对话没有完成。可以重新发送，或继续使用下方的地点和路线表单。"));
      }
    } finally {
      if (version === revision) { controller = null; el("chat-send").disabled = false; uiText(el("chat-send"), () => "↑"); }
    }
  }

  el("chat-form").addEventListener("submit", event => { event.preventDefault(); send(el("chat-input").value); });
  el("chat-input").addEventListener("keydown", event => {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
      event.preventDefault(); if (!el("chat-send").disabled) el("chat-form").requestSubmit();
    }
  });
  document.querySelectorAll("[data-prompt]").forEach(button => button.addEventListener("click", () => {
    el("chat-input").value = t(button.dataset.prompt); el("chat-input").focus();
  }));
  el("refresh-journey").addEventListener("click", refreshJourney);
  document.querySelectorAll("[data-assistant-message]").forEach(button => button.addEventListener("click", () => send(button.dataset.assistantMessage, null, false, t(button.dataset.assistantMessage))));
  document.querySelectorAll("[data-clear-preference]").forEach(button => button.addEventListener("click", () => {
    stop(); el(button.dataset.clearPreference).value = ""; el(button.dataset.clearPreference).focus();
  }));
  el("preference-form").addEventListener("input", stop);
  el("preference-form").addEventListener("submit", event => {
    event.preventDefault();
    const value = id => el(id).value === "" ? null : Number(el(id).value);
    send("应用这些出行偏好", {priority:el("preference-priority").value, max_walking_m:value("preference-walking"), max_transfers:value("preference-transfers"), avoid_steps:true}, false, t("应用这些出行偏好"));
  });
  document.addEventListener("nav:expired", () => {
    if (!ownChange) stop();
    renderOptions(); status(t("方案资料已过期，请重新查询后再选择。"));
  });
  el("reset-preferences").addEventListener("click", () => send("重置偏好", null, false, t("重置偏好")));
  function welcome() { say(t("告诉我你想从哪里出发、去哪里，以及你的通行需求。我会帮你确认地点、规划行程。查到路线后，可以问我“哪个换乘少”，或告诉我“接驳最多 500 米”。")); }
  el("clear-chat").addEventListener("click", () => {
    stop(); history = []; coachState = {}; pendingComparison = false; active = false; syncDraft(); syncModeButtons(); renderOptions(); el("chat-messages").replaceChildren(); el("chat-input").value = ""; welcome();
    status(t("对话已清空，当前地点、路线及偏好保留；全部重置请点「新建路线」。"));
  });
  document.addEventListener("nav:change", () => {
    renderOptions();
    if (ownChange) return;
    stop(); syncDraft(); syncModeButtons(); renderOptions();
    if (active) confirmation();
  });
  document.addEventListener("nav:reset", () => {
    stop(); history = []; coachState = {}; lastReviewedContext = null; pendingComparison = false; active = false; syncDraft(); syncModeButtons(); renderOptions(); el("chat-messages").replaceChildren(); el("chat-input").value = ""; welcome();
  });
  document.addEventListener("nav:result", event => {
    if (controller && !ownChange) stop();
    syncDraft(); syncModeButtons(); renderOptions();
    if (!active) return;
    confirmation();
    say(t`已选择方案 ${event.detail.index + 1}：${event.detail.mode}，${event.detail.duration}。${event.detail.count > 1 ? t("你可以点击下方方案，或告诉我想选哪一个。") : t("地图和行程详情已更新。")}`);
    status(t("路线已显示在下方地图中。"));
  });
  document.addEventListener("nav:planned", () => {
    const current = nav.snapshot();
    if (!selectedModel || selectedModel === "local" || !current.contextId || current.expired || lastReviewedContext === current.contextId) return;
    lastReviewedContext = current.contextId;
    send("主动分析刚查到的路线，结合我已表达的需求说明各方案的优点与代价；如有影响选择的关键信息缺失，只问一个必要的问题。", null, true);
  });
  document.addEventListener("nav:loading", () => {
    if (active) status(nav.snapshot().queryScope === "all" ? t("正在比较不同出行方式…") : t("正在查询路线…"));
    const button = el("chat-confirm")?.querySelector("button");
    if (button) { button.disabled = true; uiText(button, () => t("正在规划行程…")); }
  });
  document.addEventListener("nav:error", event => { if (active) { confirmation(); status(event.detail, true); say(t("没有获得新路线：") + event.detail); } });
  nav.api("/api/status").then(data => {
    const picker = el("chat-model"); picker.replaceChildren();
    for (const model of data.chat_models) {
      const option = document.createElement("option"); option.value = model.id;
      uiText(option, () => model.id === "local" ? t("基础助手") : model.label);
      option.title = model.id === "local" ? "" : model.model || model.label; picker.append(option);
    }
    let saved;
    try { saved = localStorage.getItem("london-access-model"); } catch (_) {}
    selectedModel = data.chat_models.some(model => model.id === saved) ? saved : data.default_chat_model;
    picker.value = selectedModel; picker.disabled = false; showModelHelp();
    uiText(el("chat-mode"), () => t("规划行程 · 综合建议 · 调整偏好"));
    uiText(el("tfl-status"), () => data.tfl_configured ? t("站点与交通公告：TfL") : t("TfL 待配置 · Street Manager 待接入"));
  }).catch(() => { uiText(el("chat-mode"), () => t("暂时无法连接对话服务")); });
  el("chat-model").addEventListener("change", () => {
    // Keep route state and conversation history; discard any old model response.
    stop(); selectedModel = el("chat-model").value;
    try { localStorage.setItem("london-access-model", selectedModel); } catch (_) {}
    showModelHelp();
    uiText(el("chat-mode"), () => t("规划行程 · 综合建议 · 调整偏好"));
    status(t("模型已切换，下条消息开始使用；当前行程和对话已保留。"));
  });
  document.querySelectorAll("[data-chat-mode]").forEach(button => button.addEventListener("click", () => {
    stop(); pendingComparison = false; active = true;
    const before = nav.snapshot();
    changePlanner(() => nav.setMode(button.dataset.chatMode));
    syncDraft(); syncModeButtons(); renderOptions();
    const current = nav.snapshot();
    say(t`出行方式已选择${current.modeName}。`);
    if (current.origin && current.destination && (before.travelMode !== current.travelMode || !current.routeCount)) changePlanner(() => nav.plan());
    else confirmation();
  }));
  document.addEventListener('language:change', () => {
    if (controller) stop();
    renderPreferences(false); renderOptions(); showModelHelp();
    if (active) confirmation();
    status(t("语言已切换，下一条回复将使用所选语言。"));
  });
  syncDraft(); syncModeButtons(); renderOptions(); welcome();
})();
