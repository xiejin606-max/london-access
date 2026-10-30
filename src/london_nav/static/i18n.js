"use strict";

(() => {
  const catalog = {
  "轮椅": "Wheelchair",
  "步行": "Walking",
  "公交 / 地铁": "Bus / Underground",
  "出租车 / 网约车": "Taxi / ride-hail",
  "轮椅出行 · 入口待确认": "Wheelchair route · Confirm entrances",
  "步行路线；如使用轮椅，请选择轮椅模式。": "Walking route; choose wheelchair mode if you use a wheelchair.",
  "无障碍优先 · 公交与地铁换乘": "Accessibility first · Bus and Underground connections",
  "车辆需另行预约 · 上下车位置待确认": "Book a vehicle separately · Confirm pick-up and drop-off",
  "方案已过期 · 请重新查询": "Routes expired · Search again",
  "以下为上次查询结果，请重新查询后再选择。": "These are previous results. Search again before selecting a route.",
  " · 推荐": " · Recommended",
  "查找路线": "Find routes",
  "起终点已选择，等待查询": "Start and destination selected · Ready to search",
  "等待选择起终点": "Select your start and destination",
  "起点": "Start",
  "终点": "Destination",
  "点击地图，设置{0}": "Click the map to set your {0}",
  "可放大地图查看路线；入口与现场条件仍需确认": "Zoom in to view the route; confirm entrances and conditions on site",
  "已选择 · {0}, {1}": "Selected · {0}, {1}",
  "起": "S",
  "终": "D",
  "{0}点：{1}": "{0}: {1}",
  "无法连接本地网站，请确认启动窗口仍在运行。": "Cannot connect to the website. Please check your connection and try again.",
  "网站返回了无法读取的数据，请稍后重试。": "The website returned unreadable data. Please try again.",
  "请求未完成，请稍后重试。": "The request could not be completed. Please try again.",
  "请输入至少两个字符的地点名称，英文地址通常更容易找到。": "Enter at least two characters. An English place name or address may work better.",
  "查询中": "Searching",
  "没有找到伦敦范围内的匹配地点。请尝试英文名称、完整地址，或在地图上选点。": "No matching places in London. Try an English name, full address or a point on the map.",
  "请选择{0}搜索结果，确认具体位置。": "Select a {0} search result to confirm the exact location.",
  "搜索": "Search",
  "未提供": "Not available",
  "{0} 公里": "{0} km",
  "{0} 米": "{0} m",
  "{0} 小时 {1} 分": "{0} hr {1} min",
  "{0} 分钟": "{0} min",
  "行车 ": "Driving ",
  " · 候车待定": " · Vehicle wait unknown",
  " · 出发等待待定": " · Departure wait unknown",
  "含等待 ": "Including wait ",
  "方案 ": "Option ",
  " 次换乘": " transfers",
  " 出发": " departure",
  "{0} 接驳": "{0} connecting distance",
  "避开台阶": "Avoid steps",
  "坡度 ≤ {0}%": "Gradient ≤ {0}%",
  "宽度 ≥ {0} 米": "Width ≥ {0} m",
  "路缘 ≤ {0} 厘米": "Kerb ≤ {0} cm",
  "无障碍优先 · 入口待确认": "Accessibility first · Confirm entrances",
  "{0} 次换乘": "{0} transfers",
  "下车后接驳 {0}": "After alighting: {0}",
  "部分数据待确认，暂无法可靠推荐。": "Some information is unconfirmed, so a reliable recommendation is not available yet.",
  "当前没有符合偏好的推荐方案，以下行程仅供比较。": "No recommended option meets your preferences. These routes are available for comparison.",
  "{0}–{1}（伦敦）": "{0}–{1} (London)",
  "有站点公告": "Station notices available",
  "暂无故障公告": "No disruption notices found",
  "故障状态待确认": "Disruption status unconfirmed",
  "暂无设施详情。": "No facility details available.",
  "电梯与入口位置请向站务人员确认。": "Confirm lift and entrance locations with station staff.",
  "没有人流数据，未按拥挤程度筛选或排序。": "Crowding data is unavailable; routes were not filtered or ranked by crowding.",
  "已排除 {0} 个有明确通行故障的方案。": "Excluded {0} options with confirmed access disruptions.",
  "接驳段来自 TfL，未独立验证沿途路宽、路缘和坡度。": "Connecting sections are from TfL; width, kerbs and gradients have not been independently checked.",
  "路网起点距选点约 {0} 米，终点距选点约 {1} 米。连接段未核实。": "The road-network start is about {0} m from your point and the end is about {1} m away. Connecting sections are unverified.",
  "来源：{0} · {1}（伦敦时间）": "Source: {0} · {1} (London time)",
  "行程已更新 · 入口待确认": "Journey updated · Confirm entrances",
  "方案已显示，但部分站点故障查询失败，请先确认后再出发。": "Routes are displayed, but some station checks failed. Please confirm access before travelling.",
  "行程已显示在地图下方。": "Your journey is shown below the map.",
  "请先从搜索结果或地图中确认起点和终点。": "Confirm a start and destination using search results or the map first.",
  "正在查找…": "Finding routes…",
  "正在查询行程…": "Checking journeys…",
  "正在为你规划行程…": "Planning your journey…",
  "未获得路线 · 请查看提示": "No route returned · Check the message",
  "地点已修改，请重新搜索并选择": "Location edited · Search and select again",
  "已填入示例选点。点击「查找路线」调用真实服务；无障碍入口尚未核实。": "Example points added. Select “Find routes” to query the routing service; accessible entrances are unverified.",
  "搜索后选择地点，或在地图上选点": "Select a search result or choose a point on the map",
  "部分底图未能加载，请检查网络；路线查询仍可使用。": "Some map tiles could not load. Check your connection; route search is still available.",
  "请在伦敦查询范围内选点。": "Choose a point within the London search area.",
  "地图选点 {0}, {1}": "Map point {0}, {1}",
  "地图组件未能加载，请刷新页面；仍可搜索地点并查询文字路线。": "The map could not load. Refresh the page; place search and text directions are still available.",
  "路线服务已配置": "Routing service configured",
  "路线服务待配置 · 请填写 api/.env 并重启": "Routing service needs configuration · Set api/.env and restart",
  "无法读取配置状态": "Could not check configuration",
  "方案 {0}{1} · {2} · {3}{4}{5}": "Option {0}{1} · {2} · {3}{4}{5}",
  "方案 {0}": "Option {0}",
  "方案 {0} · 推荐": "Option {0} · Recommended",
  "浏览器不支持定位，请输入起点。": "Location is not supported in this browser. Enter your starting point.",
  "请允许浏览器读取位置；定位仅用于本次起点选择。": "Allow location access to use your current position as the start of this journey.",
  "当前位置不在伦敦查询范围，请输入起点。": "Your location is outside the London search area. Enter a starting point.",
  "当前位置": "Current location",
  "已选择当前位置，定位精度约 {0} 米。请在地图上确认起点；查找路线时位置会发送给路线服务。": "Current location selected, with accuracy of about {0} m. Check the map; your coordinates will be sent to the routing service when you search.",
  "定位权限未开启，请手动输入起点或允许浏览器定位。": "Location permission is off. Enter a start or allow location access in your browser.",
  "暂时无法定位，请重试或输入起点。": "Location is unavailable. Try again or enter your starting point.",
  "Waterloo Underground Station · TfL 车站": "Waterloo Underground Station · TfL station",
  "已填入公共交通示例，点击查找路线。": "Public transport example added. Select Find routes.",
  "所选模型": "Selected model",
  "{0} 发送后，最近对话、行程草稿、偏好及路线摘要将交给 {1} 理解。": "{0} When you send a message, recent conversation, journey details, preferences and route summaries will be shared with {1}.",
  "你": "You",
  "路线助手": "Journey assistant",
  "综合推荐": "Balanced",
  "少换乘优先": "Fewer transfers first",
  "少走路优先": "Less walking first",
  "用时短优先": "Shortest time first",
  "轮椅适用优先": "Wheelchair suitability first",
  "接驳 / 路程 ≤ {0} 米": "Connecting / route distance ≤ {0} m",
  "换乘 ≤ {0} 次": "Transfers ≤ {0}",
  "确认并比较出行方式": "Confirm and compare transport",
  "确认并规划（人流未核验）": "Confirm and plan (crowding unverified)",
  "确认并规划行程": "Confirm and plan journey",
  "资料已过期，请重新查询": "Information expired · Search again",
  " 查询": " queried",
  "选择方案": "Choose an option",
  "方案已更新，请重新选择。": "Options have changed. Please select again.",
  "查看智能建议": "View suggestions",
  "查看出行方式": "View transport modes",
  "查看方案": "View options",
  "查看定位按钮": "View location button",
  "开始规划": "Start planning",
  "查看行程": "View journey",
  "确认{0} · {1}": "Confirm {0} · {1}",
  "使用英文名称 {0} 搜索。请选择具体位置，地点中心不一定是无障碍入口。": "Searching for {0}. Choose the exact location; a place centre may not be an accessible entrance.",
  "请选择具体位置，地点中心不一定是无障碍入口。": "Choose the exact location; a place centre may not be an accessible entrance.",
  "没有匹配结果。请在对话中补充英文地址，或使用下方地图选点。": "No matches. Add an English address in the chat or select a point on the map.",
  "已确认{0}：{1}": "Confirmed {0}: {1}",
  " 你也可以使用下方地图选点。": " You can also choose a point on the map.",
  "请先搜索并确认起点和终点，再重新查询。": "Search for and confirm your start and destination before searching again.",
  "重新查询路线": "Search routes again",
  "调整偏好": "Adjust preferences",
  "少走路更重要": "Less walking matters more",
  "少换乘更重要": "Fewer transfers matter more",
  "先输入你的出行需求。": "Enter your travel needs first.",
  "正在理解需求并核对当前方案…": "Understanding your needs and checking current options…",
  "规划行程 · 综合建议 · 调整偏好": "Plan journeys · Get advice · Adjust preferences",
  "所选模型暂不可用 · 当前使用基础助手": "Selected model unavailable · Using basic assistant",
  "请确认具体起终点，再比较出行方式。": "Confirm your exact start and destination before comparing transport modes.",
  "智能分析暂不可用，以上为基础建议；路线仍可正常查询。": "Intelligent analysis is unavailable. These are basic suggestions; route search still works.",
  "对话连接暂不可用，以上比较仍依据当前路线数据。": "The chat connection is unavailable. This comparison still uses the current route data.",
  "采用方案 {0}": "Use option {0}",
  "方案已更新，请重新比较。": "Options have changed. Please compare again.",
  "方案已更新，请从当前方案重新选择。": "Options have changed. Please choose from the current results.",
  "请选择输入框下方的出行方式。": "Choose a transport mode below the message box.",
  "对话连接暂不可用，仍可选择地点与路线": "Chat connection unavailable · Place and route selection still available",
  "也可以使用下方表单选择具体地点。": "You can also choose exact locations using the form below.",
  "正在查找具体地点…": "Finding exact locations…",
  "请选择候选地点，或继续告诉我缺少的信息。": "Choose a matching place or tell me the missing details.",
  "本次对话没有完成。可以重新发送，或继续使用下方的地点和路线表单。": "This conversation request did not complete. Try sending again or use the place and route form below.",
  "方案资料已过期，请重新查询后再选择。": "Route information has expired. Search again before selecting.",
  "告诉我你想从哪里出发、去哪里，以及你的通行需求。我会帮你确认地点、规划行程。查到路线后，可以问我“哪个换乘少”，或告诉我“接驳最多 500 米”。": "Tell me where you are starting, where you want to go and your access needs. I will help you confirm locations and plan your journey. After searching, ask “Which option has fewer transfers?” or say “Limit connecting distance to 500 metres.”",
  "对话已清空，当前地点、路线及偏好保留；全部重置请点「新建路线」。": "Conversation cleared. Locations, routes and preferences are kept; choose New journey to reset everything.",
  "你可以点击下方方案，或告诉我想选哪一个。": "Choose an option below or tell me which one you prefer.",
  "地图和行程详情已更新。": "The map and journey details are updated.",
  "已选择方案 {0}：{1}，{2}。{3}": "Selected option {0}: {1}, {2}. {3}",
  "路线已显示在下方地图中。": "The route is shown on the map below.",
  "正在比较不同出行方式…": "Comparing transport modes…",
  "正在查询路线…": "Searching for routes…",
  "正在规划行程…": "Planning your journey…",
  "没有获得新路线：": "No new route returned: ",
  "基础助手": "Basic assistant",
  "站点与交通公告：TfL": "Station and travel notices: TfL",
  "TfL 待配置 · Street Manager 待接入": "TfL needs configuration · Street Manager not connected",
  "暂时无法连接对话服务": "Chat service unavailable",
  "模型已切换，下条消息开始使用；当前行程和对话已保留。": "Model switched for your next message. Your journey and conversation are kept.",
  "出行方式已选择{0}。": "Transport mode selected: {0}.",
  "London Access · 无障碍出行": "London Access · Accessible journeys",
  "跳到路线规划": "Skip to route planner",
  "新建路线": "New journey",
  "你的出行": "Your journeys",
  "对话规划": "Plan in chat",
  "无障碍出行": "Accessible journeys",
  "数据与使用说明": "Data and guidance",
  "伦敦无障碍出行": "Accessible London travel",
  "这次，你想去哪里？": "Where would you like to go?",
  "从出门到抵达，一起规划每一段。": "Plan every part of your journey, together.",
  "说说你的行程": "Tell us about your journey",
  "规划行程 · 切换方式 · 选择方案": "Plan journeys · Change transport · Choose options",
  "清空对话": "Clear chat",
  "重置偏好": "Reset preferences",
  "优先考虑": "Prioritise",
  "少换乘": "Fewer transfers",
  "少走路": "Less walking",
  "用时短": "Shortest time",
  "轮椅适用": "Wheelchair suitability",
  "接驳 / 路程上限（米）": "Maximum connecting / route distance (m)",
  "清除": "Clear",
  "换乘上限（次）": "Maximum transfers",
  "应用偏好": "Apply preferences",
  "人少偏好已记录，但没有人流数据可核验，当前不会据此排序或绕行。": "Your quieter-route preference is saved. Crowding data is unavailable, so it will not affect ranking or routing.",
  "输入出行需求": "Enter your travel needs",
  "选择对话模型": "Choose a chat model",
  "正在加载…": "Loading…",
  "出行方式": "Transport mode",
  "行程说明": "Journey details",
  "注意事项": "Things to check",
  "重新查询": "Search again",
  "综合分析": "Analyse options",
  "比较出行方式": "Compare transport modes",
  "哪个适合轮椅": "Best for a wheelchair",
  "推荐理由": "Why this route?",
  "请选择准确地点。实时人流与施工信息暂不可用。": "Choose exact locations. Live crowding and roadworks information is not yet available.",
  "规划行程": "Plan your journey",
  "搜索并选择具体地点": "Search and select an exact location",
  "地点中心不一定是无障碍入口": "A place centre may not be an accessible entrance",
  "◎ 使用当前位置作为起点": "◎ Use my current location as start",
  "在地图上选点": "Choose on the map",
  "地图选点": "Map selection",
  "选择起点": "Choose start",
  "选择终点": "Choose destination",
  "轮椅通行条件": "Wheelchair access requirements",
  "避开台阶和渡轮": "Avoid steps and ferries",
  "最大坡度": "Maximum gradient",
  "服务默认设置": "Service default",
  "最小通道宽度": "Minimum passage width",
  "0.7 米": "0.7 m",
  "0.8 米": "0.8 m",
  "0.9 米": "0.9 m",
  "1.0 米": "1.0 m",
  "1.2 米": "1.2 m",
  "最大路缘高度": "Maximum kerb height",
  "3 厘米": "3 cm",
  "6 厘米": "6 cm",
  "10 厘米": "10 cm",
  "坡度、宽度和路缘条件仅用于轮椅模式。": "Gradient, width and kerb settings apply to wheelchair mode only.",
  "路线地图": "Journey map",
  "选择起终点后查看路线": "Select your start and destination to see routes",
  "回到伦敦": "Back to London",
  "试一试": "Try a journey",
  "查询结果": "Search results",
  "你的路线方案": "Your route options",
  "下载路线 GeoJSON": "Download route GeoJSON",
  "路线距离": "Route distance",
  "预计用时": "Estimated time",
  "路线模式": "Transport mode",
  "通行提示与数据范围": "Access notes and data coverage",
  "出发前需要确认": "Check before you travel",
  "查看分段指引": "Step-by-step directions",
  "由路线服务提供，英文": "Provided by the routing service, in English",
  "数据来源与使用说明": "Data sources and guidance",
  "路线有据可查": "Routes with sources",
  "由 openrouteservice 基于 OpenStreetMap 计算，提供路线与距离信息。": "Routes and distances calculated by openrouteservice using OpenStreetMap.",
  "正在检查配置…": "Checking configuration…",
  "站点设施与故障": "Station facilities and disruptions",
  "查看站点设施与交通公告。施工、人流及入口信息可能不完整。": "View station facilities and travel notices. Roadworks, crowding and entrance information may be incomplete.",
  "TfL / Street Manager · 后续接入": "TfL / Street Manager · Planned integration",
  "地图信息可能不完整。请确认无障碍入口及最后一段通行条件。": "Map information may be incomplete. Confirm accessible entrances and the final part of your journey.",
  "· 查询范围为伦敦周边边界框": "· Searches cover the London bounding area",
  "用对话或表单规划伦敦轮椅路线，查看真实路线和未核实的信息。": "Plan London wheelchair journeys through conversation or a form, with sourced routes and clear information gaps.",
  "London Access 首页": "London Access home",
  "展开导航": "Open navigation",
  "路线对话": "Journey conversation",
  "确认行程地点": "Confirm journey locations",
  "不限": "No limit",
  "清除距离上限": "Clear distance limit",
  "清除换乘上限": "Clear transfer limit",
  "例如：我想从特拉法加广场去大英博物馆，找一条无障碍、尽量不拥挤的路线": "For example: from Trafalgar Square to British Museum, using an accessible route with fewer crowds",
  "发送出行需求": "Send travel request",
  "对话出行方式": "Chat transport modes",
  "对话路线方案": "Chat route options",
  "对话示例": "Conversation examples",
  "路线规划": "Route planner",
  "输入地点，如 King's Cross": "Enter a place, e.g. King's Cross",
  "搜索起点": "Search starting point",
  "起点搜索结果": "Starting point search results",
  "输入地点，如 British Museum": "Enter a place, e.g. British Museum",
  "搜索终点": "Search destination",
  "终点搜索结果": "Destination search results",
  "伦敦路线地图": "London journey map",
  "路线结果": "Route results",
  "当前行程怎么走": "Explain my current journey",
  "当前方案有什么风险": "What should I check on this journey?",
  "帮我综合分析当前方案": "Help me analyse the current options",
  "应用这些出行偏好": "Apply these travel preferences",
  "界面语言": "Interface language",
  "语言已切换，下一条回复将使用所选语言。": "Language changed. Your next reply will use the selected language.",
  "哪个方案更适合轮椅": "Which option is best for a wheelchair?",
  "优先少换乘": "Prefer fewer transfers",
  "为什么推荐这条路线": "Why do you recommend this route?"
};
  let language = 'zh-CN';
  try { if (localStorage.getItem('london-access-language') === 'en') language = 'en'; } catch (_) {}
  const bindings = new WeakMap();
  const serverEnglish = new Map(), serverChinese = new Map();
  class LocalizedText extends String {
    constructor(zh,en) { super(language === 'en' ? en : zh); this.zh=zh; this.en=en; }
  }
  const translate = value => {
    if (value instanceof LocalizedText) return language === 'en' ? value.en : value.zh;
    const text = String(value ?? '');
    return language === 'en' ? (serverEnglish.get(text) ?? text) : (serverChinese.get(text) ?? text);
  };
  function t(input, ...values) {
    const key = Array.isArray(input) ? input.map((part, index) => part + (index < values.length ? `{${index}}` : '')).join('') : input;
    if (!Object.hasOwn(catalog, key)) return values.length ? key.replace(/\{(\d+)\}/g, (_, index) => String(values[Number(index)])) : key;
    const format = (template, locale) => template.replace(/\{(\d+)\}/g, (_, index) => {
      const value=values[Number(index)];
      return value instanceof LocalizedText ? value[locale] : String(value);
    });
    const zh=values.length ? format(key, 'zh') : key;
    const en=values.length ? format(catalog[key], 'en') : catalog[key];
    serverEnglish.set(zh,en); serverChinese.set(en,zh);
    return new LocalizedText(zh,en);
  }
  function text(element, render) {
    bindings.set(element, render);
    element.setAttribute("data-localized-text", "");
    element.textContent = translate(render());
  }
  function refresh() {
    document.documentElement.lang = language;
    document.querySelectorAll('[data-i18n]').forEach(element => {
      if (!bindings.has(element)) element.textContent = t(element.dataset.i18n);
    });
    for (const attr of ['aria-label','placeholder','title','content']) {
      document.querySelectorAll(`[data-i18n-${attr}]`).forEach(element => element.setAttribute(attr, t(element.getAttribute('data-i18n-'+attr))));
    }
    document.querySelectorAll("[data-localized-text]").forEach(element => {
      const render = bindings.get(element);
      if (render) element.textContent = translate(render());
    });
    document.getElementById('language-select').value = language;
  }
  window.i18n = {
    t, text, translate,
    get language() { return language; },
    get locale() { return language === 'en' ? 'en-GB' : 'zh-CN'; },
    labels: entries => new Proxy(entries, {get:(target,key)=>t(target[key])}),
    register(pairs) {
      for (const [zh,en] of Object.entries(pairs || {})) if (typeof en === 'string') {
        serverEnglish.set(zh,en); serverChinese.set(en,zh);
      }
      // Bound the session cache; active route pairs are registered again at each switch.
      while (serverEnglish.size > 4000) {
        const first=serverEnglish.keys().next().value;
        serverChinese.delete(serverEnglish.get(first)); serverEnglish.delete(first);
      }
    },
    refresh,
    setLanguage(next) {
      if (!['zh-CN','en'].includes(next) || next === language) return;
      language=next;
      try { localStorage.setItem('london-access-language',next); } catch (_) {}
      refresh();
      document.dispatchEvent(new CustomEvent('language:change'));
    },
  };
  window.t=t;
  window.uiText=text;
  document.getElementById('language-select').addEventListener('change', event => window.i18n.setLanguage(event.target.value));
  refresh();
})();
