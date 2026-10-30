const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { JSDOM } = require('jsdom');
const root = path.resolve(__dirname, '../../src/london_nav/static');
async function page(saved) {
  const dom = new JSDOM(fs.readFileSync(path.join(root, 'index.html'), 'utf8'), {url:'http://localhost/', runScripts:'outside-only', pretendToBeVisual:true});
  const w = dom.window;
  w.matchMedia = () => ({matches:false});
  w.HTMLElement.prototype.scrollIntoView = () => {};
  w.fetch = async () => ({ok:true, json:async () => ({chat_models:[{id:'local', label:'基础助手'}],default_chat_model:'local',ors_configured:true,tfl_configured:true})});
  if (saved) w.localStorage.setItem('london-access-language',saved);
  for (const file of ['i18n.js','app.js','chat.js']) {
    const source = path.join(root,file);
    if (fs.existsSync(source)) w.eval(fs.readFileSync(source,'utf8'));
  }
  await new Promise(resolve=>setImmediate(resolve));
  return dom;
}
function switchTo(w, language) {
  const picker = w.document.getElementById('language-select');
  assert.ok(picker, 'The website needs a language control');
  picker.value=language;
  picker.dispatchEvent(new w.Event('change'));
}
test('switching translates controls and keeps the current draft and conversation', async () => {
  const dom = await page(); const w=dom.window; const d=w.document;
  const welcome=d.querySelector('.chat-message p').textContent;
  d.getElementById('chat-input').value='大英博物馆';
  w.navigationUi.selectPlace('origin',{id:'test',label:'大英博物馆',lat:51.5194,lon:-0.1269});
  switchTo(w,'en');
  assert.equal(d.documentElement.lang,'en');
  assert.equal(d.getElementById('travel-mode').selectedOptions[0].textContent,'Wheelchair');
  assert.equal(d.getElementById('plan-label').textContent,'Find routes');
  assert.match(d.getElementById('chat-input').placeholder,/from/i);
  assert.equal(d.getElementById('chat-input').value,'大英博物馆');
  assert.equal(d.getElementById('origin-input').value,'大英博物馆');
  assert.equal(d.querySelector('.chat-message p').textContent,welcome);
  switchTo(w,'zh-CN');
  assert.equal(d.getElementById('plan-label').textContent,'查找路线');
  assert.equal(w.navigationUi.snapshot().origin.label,'大英博物馆');
  dom.window.close();
});
test('saved English preference applies at load and requests use it', async () => {
  const dom=await page('en'); const w=dom.window;
  assert.equal(w.document.documentElement.lang,'en');
  assert.match(w.document.querySelector('h1').textContent,/where/i);
  assert.doesNotMatch(w.document.querySelector('.chat-message p').textContent,/[\u3400-\u9fff]/);
  let language;
  w.fetch=async (_, options)=>{language=new w.Headers(options.headers).get('X-Language');return {ok:true,json:async()=>({ok:true})};};
  await w.navigationUi.api('/api/status');
  assert.equal(language,'en');
  switchTo(w,'zh-CN');
  assert.equal(w.localStorage.getItem('london-access-language'),'zh-CN');
  dom.window.close();
});
test('invalid saved language falls back to Chinese', async () => {
  const dom=await page('invalid');
  assert.equal(dom.window.document.documentElement.lang,'zh-CN');
  dom.window.close();
});
function routeFixture() {
  return {context_id:'test-context',context_expires_at:new Date(Date.now()+600000).toISOString(),queried_at:'2026-10-30T12:00:00Z',source:{name:'Test routes'},limitations:['入口待确认'],translations:{'入口待确认':'Confirm entrances','全程轮椅':'Wheelchair throughout'},analysis:{recommended_index:0},routes:[0,1].map(index=>({travel_mode:'wheelchair',distance_m:1234+index,duration_s:700,applied_constraints:{avoid_steps:true},recommendation:'全程轮椅',limitations:[],instructions:[],station_checks:[],start_offset_m:5,end_offset_m:8}))};
}
async function plan(w, result, index=0) {
  w.navigationUi.selectPlace('origin',{id:'origin',label:'Waterloo',lat:51.5033,lon:-0.1148});
  w.navigationUi.selectPlace('destination',{id:'destination',label:'British Museum',lat:51.5194,lon:-0.1269});
  w.fetch=async()=>({ok:true,json:async()=>result});
  const completed=new Promise(resolve=>w.document.addEventListener('nav:result',resolve,{once:true}));
  w.navigationUi.plan();
  await completed;
  if(index) w.navigationUi.selectRoute(index,w.navigationUi.snapshot().generation);
}
test('switching preserves the selected route and its expiration, without another request', async () => {
  const dom=await page(); const w=dom.window; const d=w.document;
  const result=routeFixture();
  await plan(w,result,1);
  const before=w.navigationUi.snapshot();
  let calls=0;w.fetch=async()=>{calls++;throw new Error('Must not re-query');};
  switchTo(w,'en');
  assert.equal(w.navigationUi.snapshot().selectedIndex,1);
  assert.equal(w.navigationUi.snapshot().contextId,before.contextId);
  assert.equal(d.getElementById('recommendation').textContent,'Wheelchair throughout');
  assert.equal(d.querySelector('#limitations li').textContent,'Confirm entrances');
  assert.match(d.getElementById('distance').textContent,/km/);
  assert.equal(calls,0);
  w.navigationUi.expireRoute();
  switchTo(w,'zh-CN');
  assert.equal(w.navigationUi.snapshot().expired,true);
  assert.ok([...d.querySelectorAll('#route-options button')].every(b=>b.disabled));
  assert.match(d.getElementById('recommendation').textContent,/重新查询/);
  assert.equal(calls,0);
  dom.window.close();
});
test('english routes switch back to Chinese while provider text remains unchanged', async () => {
  const dom=await page('en');const w=dom.window,d=w.document;
  const result=routeFixture();result.routes[0].recommendation='Wheelchair throughout';
  result.routes[0].legs=[{title:'Wheelchair throughout',detail:'Wheelchair throughout',duration_s:300,distance_m:100}];
  result.routes[0].station_checks=[{name:'中文车站',checked:true,facilities:['Confirm entrances'],disruptions:['现场公告：出口关闭']}];
  await plan(w,result);
  switchTo(w,'zh-CN');
  assert.equal(d.getElementById('recommendation').textContent,'全程轮椅');
  assert.equal(d.querySelector('.journey-legs h3').textContent,'全程轮椅');
  assert.match(d.getElementById('station-evidence').textContent,/入口待确认/);
  assert.match(d.getElementById('station-evidence').textContent,/现场公告：出口关闭/);
  dom.window.close();
});
test('changing language discards in-flight chat replies and preserves history', async () => {
  const dom=await page();const w=dom.window,d=w.document;
  let resolve;
  w.fetch=()=>new Promise(done=>{resolve=done;});
  d.getElementById('chat-input').value='from Waterloo to British Museum';
  d.getElementById('chat-form').dispatchEvent(new w.Event('submit',{cancelable:true}));
  assert.equal(d.getElementById('chat-send').disabled,true);
  switchTo(w,'en');
  resolve({ok:true,json:async()=>({reply:'迟到的回复',action:'help',help_topic:'planning'})});
  await new Promise(done=>setImmediate(done));
  assert.equal(d.getElementById('chat-send').disabled,false);
  assert.doesNotMatch(d.getElementById('chat-messages').textContent,/迟到的回复/);
  assert.match(d.getElementById('chat-messages').textContent,/from Waterloo/);
  dom.window.close();
});

test('English UI never translates a typed Chinese message matching a UI label', async () => {
  const dom=await page('en');const w=dom.window,d=w.document;
  w.fetch=()=>new Promise(()=>{});
  d.getElementById('chat-input').value='少走路';
  d.getElementById('chat-form').dispatchEvent(new w.Event('submit',{cancelable:true}));
  assert.equal(d.querySelector('.chat-message.user p').textContent,'少走路');
  switchTo(w,'zh-CN');
  assert.equal(d.querySelector('.chat-message.user p').textContent,'少走路');
  dom.window.close();
});
test('language switching preserves unapplied preference editor values', async () => {
  const dom=await page();const w=dom.window,d=w.document;
  d.getElementById('preference-walking').value='250';
  d.getElementById('preference-transfers').value='1';
  d.getElementById('preference-priority').value='fastest';
  switchTo(w,'en');
  assert.equal(d.getElementById('preference-walking').value,'250');
  assert.equal(d.getElementById('preference-transfers').value,'1');
  assert.equal(d.getElementById('preference-priority').value,'fastest');
  assert.equal(w.navigationUi.snapshot().preferences.priority,'balanced');
  dom.window.close();
});
test('translated templates preserve a raw place name identical to a UI phrase', async () => {
  const dom=await page('en');const w=dom.window;
  const label=w.i18n.t('起点');
  const message=w.i18n.t(['已确认','：',''],label,'起点');
  assert.equal(String(message),'Confirmed Start: 起点');
  dom.window.close();
});
test('completed place choices and their warnings survive a language switch', async () => {
  const dom=await page();const w=dom.window,d=w.document;
  const preferences={priority:'balanced',max_walking_m:null,max_transfers:null,avoid_steps:true};
  w.fetch=async url=>({ok:true,json:async()=>url==='/api/chat' ? {action:'update',mode:'local',recognized:true,reply:'确认地点',warnings:[],preferences,draft:{origin_query:'Waterloo',destination_query:'British Museum',travel_mode:'wheelchair',less_crowded:false}} : {places:[{id:url,label:url.includes('Waterloo')?'Waterloo':'British Museum',lat:51.51,lon:-0.12}],warnings:['搜索信息暂缺'],translations:{'搜索信息暂缺':'Search information unavailable.'}}});
  d.getElementById('chat-input').value='from Waterloo to British Museum';
  d.getElementById('chat-form').dispatchEvent(new w.Event('submit',{cancelable:true}));
  await new Promise(done=>setImmediate(done));
  assert.equal(d.querySelectorAll('.chat-choices button').length,2);
  switchTo(w,'en');
  assert.equal(d.querySelectorAll('.chat-choices button').length,2);
  assert.match(d.querySelector('.chat-candidate-note').textContent,/Search information unavailable/);
  d.querySelector('.chat-choices button').click();
  assert.equal(w.navigationUi.snapshot().origin.label,'Waterloo');
  dom.window.close();
});
