const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {JSDOM} = require('jsdom');
const root = path.resolve(__dirname, '../../src/london_nav/static');
function page() {
  const dom=new JSDOM(fs.readFileSync(path.join(root,'index.html'),'utf8'), {url:'http://localhost',runScripts:'outside-only',pretendToBeVisual:true});
  const w=dom.window; w.eval(fs.readFileSync(path.join(root,'i18n.js'),'utf8'));
  if(fs.existsSync(path.join(root,'roadworks.js'))) w.eval(fs.readFileSync(path.join(root,'roadworks.js'),'utf8'));
  return dom;
}
function report(street='<img src=x onerror=alert(1)>') {
  return {status:'ok',summary:'路线附近有道路事件',note:'范围有限',checked_at:'2026-11-05T18:00:00Z',
    impacts:[{id:'one',street,label:'人行道封闭 / 改道',detail:'需确认替代路线',phase:'active',severity:'high',distance_m:12,updated_at:'2026-11-05T17:00:00Z'}]};
}
test('roadwork details use safe text and switch language without losing facts',()=>{
  const dom=page(),w=dom.window;
  assert.ok(w.roadworksUi,'Roadworks UI is available');
  w.roadworksUi.renderRoute(report());
  assert.equal(w.document.querySelectorAll('#roadworks-route img').length,0);
  assert.match(w.document.getElementById('roadworks-route').textContent,/<img/);
  w.i18n.setLanguage('en');
  assert.match(w.document.getElementById('roadworks-route').textContent,/Footway closure/);
  w.roadworksUi.renderRoute(null);
  assert.equal(w.document.getElementById('roadworks-route').hidden,true);
  dom.window.close();
});
test('late map responses cannot replace a newer viewport; errors remove old markers',async()=>{
  const dom=page(),w=dom.window,pending=[];
  assert.ok(w.roadworksUi);
  const polygons=[];
  w.L={geoJSON(data,options){const layer={remove(){layer.removed=true;},addTo(){polygons.push(data);return layer;}};return layer;}};
  const map={on(){},getBounds(){return {toBBoxString(){return '-0.2,51.4,0,51.6';}}}};
  w.roadworksUi.connect(map,()=>new Promise((resolve,reject)=>pending.push({resolve,reject})));
  const second=w.roadworksUi.refresh();
  pending[1].resolve({status:'ok',features:[],total:2,checked_at:'2026-11-05T18:00:00Z'}); await second;
  pending[0].resolve({status:'ok',features:[],total:99,checked_at:'2026-11-05T17:00:00Z'});
  await new Promise(resolve=>setImmediate(resolve));
  assert.doesNotMatch(w.document.getElementById('roadworks-status').textContent,/99/);
  const third=w.roadworksUi.refresh(); pending[2].reject(new Error('network')); await third;
  assert.match(w.document.getElementById('roadworks-status').textContent,/无法更新/);
  dom.window.close();
});
test('map visibility can be switched off while route evidence stays available',async()=>{
  const dom=page(),w=dom.window; assert.ok(w.roadworksUi);
  w.roadworksUi.connect(null,async()=>({status:'ok',features:[],total:0}));
  w.roadworksUi.renderRoute(report('CHURCH STREET'));
  const toggle=w.document.getElementById('roadworks-toggle');toggle.checked=false;
  toggle.dispatchEvent(new w.Event('change'));
  assert.equal(w.document.getElementById('roadworks-route').hidden,false);
  assert.match(w.document.getElementById('roadworks-route').textContent,/CHURCH STREET/);
  dom.window.close();
});
test('date-only events retain date precision and stale source has a visible warning',async()=>{
  const dom=page(),w=dom.window;assert.ok(w.roadworksUi);
  const r=report('CHURCH STREET');r.impacts[0].end='2026-07-06T23:00:00Z';r.impacts[0].end_date_only='2026-07-06';
  w.roadworksUi.renderRoute(r);
  assert.match(w.document.getElementById('roadworks-route').textContent,/2026-07-06/);
  let complete;
  w.roadworksUi.connect(null,()=>new Promise(resolve=>complete=resolve));
  complete({status:'stale',features:[],total:0,last_received_at:'2026-10-01T12:00:00Z'});
  await new Promise(resolve=>setImmediate(resolve));
  assert.match(w.document.getElementById('roadworks-status').textContent,/更新可能过期/);
  dom.window.close();
});
