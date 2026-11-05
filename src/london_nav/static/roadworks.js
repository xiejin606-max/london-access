"use strict";

(() => {
  let map, api, layer, data, routeReport, controller, sequence=0, timer, debounce;
  const get=id=>document.getElementById(id);
  const colors={high:'#b54839',medium:'#b27721',info:'#64748b'};
  const phaseLabel=value=>({active:t('进行中'),planned:t('计划'),scheduled:t('计划时段 · 未确认开工'),overdue:t('结束时间待更新'),unknown:t('时间待确认')})[value] || '';
  const date=value=>value ? new Date(value).toLocaleString(i18n.locale,{timeZone:'Europe/London',month:'short',day:'numeric',hour:'2-digit',minute:'2-digit',hour12:false}) : t('未提供');
  const eventDate=(item,edge)=>item[edge+'_date_only'] || date(item[edge]);
  const text=(tag,value,className)=>{const el=document.createElement(tag);el.textContent=i18n.translate(value);if(className)el.className=className;return el;};

  function popup(item) {
    const el=document.createElement('div');el.className='roadworks-popup';
    el.append(text('strong',item.street),text('p',t(item.label)),text('p',phaseLabel(item.phase)),text('p',item.detail));
    if(item.start || item.end) el.append(text('p',`${eventDate(item,'start')} → ${eventDate(item,'end')}`));
    el.append(text('p',t`记录更新：${date(item.updated_at)}（伦敦）`));
    if(item.authority) el.append(text('p',item.authority));
    el.append(text('p',`Street Manager · ${item.reference || ''}`));
    return el;
  }

  function draw() {
    layer?.remove();layer=null;
    const enabled=get('roadworks-toggle').checked;
    get('roadworks-legend').hidden=!enabled;
    if(!enabled) {get('roadworks-status').textContent=t('道路动态已隐藏');return;}
    if(!data) return;
    if(['unavailable','initializing','disabled'].includes(data.status)) {
      get('roadworks-status').textContent=i18n.translate(data.note || t('道路动态暂时无法更新，请重新检查后再出发。'));
      return;
    }
    const count=data.total ?? data.features?.length ?? 0;
    get('roadworks-status').textContent=[t`${count} 处道路事件`,data.last_received_at && t`最近收到 ${date(data.last_received_at)}`,
      data.truncated ? t('放大地图查看更多') : data.status==='stale' ? t('更新可能过期') : data.status==='partial' ? t('部分数据待确认') : ''].filter(Boolean).join(' · ');
    get('roadworks-status').title=i18n.translate(data.note || '');
    if(!map || !window.L) return;
    const selected=new Set((routeReport?.impacts || []).map(item=>item.id));
    layer=L.geoJSON(data,{
      style:feature=>({color:colors[feature.properties.severity] || colors.info,
        weight:selected.has(feature.properties.id)?6:3,opacity:feature.properties.phase==='planned'?.55:.85,
        dashArray:feature.properties.phase==='planned'?'5 5':null,fillOpacity:.14}),
      pointToLayer:(feature,latlng)=>L.circleMarker(latlng,{radius:selected.has(feature.properties.id)?9:6,
        color:colors[feature.properties.severity] || colors.info,weight:2,fillOpacity:feature.properties.phase==='planned'?.25:.75}),
      onEachFeature:(feature,target)=>target.bindPopup(popup(feature.properties))
    }).addTo(map);
  }

  function renderRoute(report) {
    routeReport=report;
    const root=get('roadworks-route'); if(!root)return;
    root.replaceChildren();root.hidden=!report;
    if(!report) {draw();return;}
    const heading=text('h3',t('沿途道路动态'));
    const summary=text('p',report.summary,'roadworks-summary');
    root.append(heading,summary);
    const details=document.createElement('details');
    details.open=report.high_count>0;
    details.append(text('summary',t('查看道路信息')));
    for(const item of report.impacts || []) {
      const row=document.createElement('div');row.className='roadwork-detail';
      const title=text('strong',`${item.street} · ${i18n.translate(t(item.label))}`);
      const badge=text('span',phaseLabel(item.phase),`roadwork-badge ${item.severity}`);
      row.append(title,badge,text('p',t`距路线约 ${item.distance_m} 米`),text('p',item.detail));
      if(item.start || item.end) row.append(text('p',`${eventDate(item,'start')} → ${eventDate(item,'end')}`));
      if(item.segment_mode==='access_point')row.append(text('p',t('所选上下车地点附近 · 实际停靠点和接驳通道待确认')));
      details.append(row);
    }
    details.append(text('p',report.note,'roadwork-note'));
    if(report.impacts?.length) details.append(text('p',t('位置邻近不等于路线被阻断；请确认具体人行道、临时通道和入口。'),'roadwork-note'));
    details.append(text('p',`Street Manager · DfT · ${date(report.checked_at)}`,'roadwork-note'));
    root.append(details);draw();
  }

  async function refresh() {
    if(!api || !get('roadworks-toggle').checked)return;
    controller?.abort();controller=new AbortController();const current=++sequence;
    const bounds=map?.getBounds().toBBoxString();
    try {
      const result=await api('/api/roadworks'+(bounds?'?bbox='+encodeURIComponent(bounds):''),{signal:controller.signal});
      if(current!==sequence)return;
      data=result;draw();
      // Map polling never changes the chosen route or triggers provider/model requests.
      if(routeReport && result.last_received_at && result.last_received_at!==routeReport.last_received_at) {
        get('roadworks-recheck').hidden=false;
      }
    } catch(error) {
      if(current!==sequence || error.name==='AbortError')return;
      data={status:'unavailable',note:t('道路动态暂时无法更新，请重新检查后再出发。')};draw();
    }
  }

  function connect(value,request) {
    map=value;api=request;
    get('roadworks-toggle').addEventListener('change',()=>{
      ++sequence;controller?.abort();draw();if(get('roadworks-toggle').checked)refresh();
    });
    get('roadworks-refresh').addEventListener('click',refresh);
    map?.on('moveend',()=>{clearTimeout(debounce);debounce=setTimeout(refresh,350);});
    document.addEventListener('visibilitychange',()=>{if(!document.hidden)refresh();});
    clearInterval(timer);timer=setInterval(()=>{if(!document.hidden)refresh();},60000);
    get('roadworks-recheck').addEventListener('click',()=>document.getElementById('route-form').requestSubmit());
    refresh();
  }
  document.addEventListener('language:change',()=>renderRoute(routeReport));
  document.addEventListener('nav:change',()=>{renderRoute(null);get('roadworks-recheck').hidden=true;});
  document.addEventListener('nav:result',()=>{get('roadworks-recheck').hidden=true;});
  window.roadworksUi={connect,renderRoute,refresh};
})();
