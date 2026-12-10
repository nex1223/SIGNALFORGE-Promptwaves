'use strict';
const $ = selector => document.querySelector(selector);
let sample, state, busy = false, notificationTimer;
const renderers = {overview, research:researchPage, forecasts:forecastsPage, portfolio:portfolioPage, shocks:shocksPage, database:datasetPage};
const modal = $('#dialog');
const part = encodeURIComponent;
function page() {
  const id=location.hash.slice(1);
  return Object.hasOwn(pages,id) ? id : 'overview';
}
function sampleState() {
  return {key:'',entity:sample.forecast.entity_code,view:'live',report:null,
    dataset:{status:'synthetic sample',dataset_id:sample.dataset,cutoff:sample.cutoff,entities:[sample.forecast.entity_code],target:sample.forecast.target},
    registry:{forecasts:[sample.forecast],total:1,calibration:{resolved:0,brier_score:null}},
    portfolio:sample.paper_portfolio,shocks:[...sample.shocks].reverse(),shockTotal:sample.shocks.length,forecastOffset:0,shockOffset:0};
}
function render() {
  const id=page();
  const nav=$('#navigation');
  nav.innerHTML=Object.entries(pages).map(([key,title],i)=>ui`<a href="#${key}" class="navlink ${key===id?'active':''}" ${key===id?'aria-current=page':''}><span class="idx">${String(i+1).padStart(2,'0')}</span>${title}</a>`.value).join('');
  const current=nav.querySelector('.active');
  // On phones the nav is a sideways-scrolling strip; centre the current tab without scrolling the page.
  if(current && nav.scrollWidth>nav.clientWidth) nav.scrollLeft+=current.getBoundingClientRect().left-nav.getBoundingClientRect().left-(nav.clientWidth-current.offsetWidth)/2;
  $('#crumb').textContent=pages[id];
  $('#mode').textContent=state.key ? 'Connected' : 'Sample data';
  $('#mode').classList.toggle('live',Boolean(state.key));
  $('#connect').textContent=state.key ? 'Disconnect' : 'Connect desk';
  $('#content').innerHTML=renderers[id]().value;
  mountSignal($('#content'));
  $('#content').setAttribute('aria-busy',String(busy));
  document.title=pages[id]+' · SignalForge';
}
function notify(message) {
  const notice=$('#notice'); notice.textContent=message; notice.hidden=false;
  clearTimeout(notificationTimer); notificationTimer=setTimeout(()=>{notice.hidden=true;},6500);
}
function dialog(title, content) {
  $('#dialog-title').textContent=title;
  $('#dialog-body').innerHTML=ui`<div class="dialogbody">${content}</div>`.value;
  if (!modal.open) modal.showModal();
  animateGauges($('#dialog-body'));
}
function fail(message) {
  const feedback=modal.open && $('#dialog-body .error');
  if(feedback) feedback.textContent=message; else notify(message);
}
async function api(path, {method='GET',body,key=state.key}={}) {
  const headers={'X-Desk-Key':key};
  if(body!==undefined) headers['Content-Type']='application/json';
  let response;
  try{response=await fetch('/api/v1/'+path,{method,headers,body:body===undefined?undefined:JSON.stringify(body),cache:'no-store',credentials:'omit',redirect:'error'});}
  catch{throw new Error('The desk could not be reached. Check that the local server is still running, then retry.');}
  let data=null;
  try{data=await response.json();}catch{if(response.ok)throw new Error('The desk sent an unreadable response. Retry.');}
  if(!response.ok) throw new Error((data?.error || 'Request failed with status '+response.status+'.')+(data?.request_id?' · '+data.request_id:''));
  return data;
}
async function readEntity(key,entity,view) {
  if (!entity) return {report:null,history:[]};
  const query=new URLSearchParams({entity_code:entity,view});
  const [report,records]=await Promise.all([api('research?'+query,{key}),api('forecasts?limit=10&'+query,{key})]);
  return {report,history:records.forecasts};
}
async function loadLive(key,preferred='',view='live') {
  // One request tries the key first, so a mistyped key counts once towards the desk's failed-key pause, not four times.
  const dataset=await api('dataset/status',{key});
  const [registry,portfolio,events]=await Promise.all([api('forecasts?limit=50',{key}),
    api('portfolio/current',{key}), api('shocks?limit=30',{key})]);
  const entity=dataset.entities.includes(preferred)?preferred:(dataset.entities[0] || '');
  return {key,dataset,registry,portfolio,shocks:events.shocks,recentShocks:events.shocks,shockTotal:events.total,entity,view,
    ...await readEntity(key,entity,view),forecastOffset:0,shockOffset:0};
}
function connectDialog() {
  dialog('Connect your desk',ui`<form class="form" id="key-form"><p class="sub">Enter the key from the local SignalForge server. It stays in memory for this tab.</p>
  <label>Desk key<input type="password" name="key" autocomplete="off" autofocus required></label>
  <p role="alert" class="error"></p><button class="btn primary">Connect</button></form>`);
}
function showReceipt(docs) {
  dialog('Evidence receipt',docs.map(doc=>ui`<article class="entry"><h3>${doc.file_name}</h3><span class="sub">${doc.record_locator}</span>
    <blockquote>${doc.passage}</blockquote>${doc.trust_status?tag(doc.trust_status):''}<p class="sub">Source hash<br><code>${doc.content_hash}</code></p></article>`));
}
function showForecast(f) {
  dialog('Forecast record',ui`<p class="inline"><strong>${f.entity_code} · ${pct(f.probability)}</strong>${tag(f.direction)}</p>
    ${table(['Field','Value'],[['Target',f.target.definition],['Horizon',f.target.horizon],['Benchmark',f.target.benchmark],
    ['Created',dated(f.created_at)],['Model',f.model_version],['Forecast ID',f.forecast_id],['Evidence snapshot',f.evidence_snapshot_id],
    ['Previous forecast',f.prior_forecast_id || 'First version'],['Status',f.resolution?'Resolved':f.status],
    ['Resolved outcome',f.resolution?.outcome ?? '—']], '')}<p class="sub">${f.calibration}</p>`);
}
function shockForm() {
  dialog('Add a feed item',ui`<form class="form" id="shock-form"><label>Entity<select name="entity">${state.dataset.entities.map(e=>ui`<option ${e===state.entity?'selected':''}>${e}</option>`)}</select></label>
    <label>Event ID<input name="event" placeholder="Unique judge event ID" maxlength="180" required></label>
    <label>Exact passage<textarea name="passage" maxlength="12000" required></textarea></label>
    <label>Approved reference ID (optional)<input name="reference" maxlength="180"></label>
    <p class="sub">Submitting records the event, reruns affected research and evaluates paper allocations.</p>
    <p class="error" role="alert"></p><button class="btn primary">Submit for analysis</button></form>`);
}
function showShock(s) {
  if(!state.key) {
    dialog(eventName(s),ui`<p>${tag(s.status)}</p>${s.passage ? ui`<blockquote class="${s.status==='quarantined'?'struck':''}">${s.passage}</blockquote>`:''}
      <p>${s.reasons?.[0] || gateNotes[s.status] || ''}</p><div class="shift">${table(['Entity','Before','After','Change'],[[sample.forecast.entity_code,pct(s.before_probability),pct(s.after_probability),delta(s.after_probability-s.before_probability)]],'')}</div>
      ${rule(s.after_probability,'thick',s.before_probability)}<p class="sub">Affected entities · ${s.affected_entities.join(', ')}</p><p>Forecast version ${s.forecast_changed?'updated':'preserved'}.</p>
      <span class="sub">Walkthrough audit ID</span><code class="block">${s.audit_id}</code>`);return;
  }
  const rows=Object.entries(s.changes).map(([entity,c])=>[entity,pct(c.before.forecast?.probability),pct(c.after.forecast?.probability),delta(c.probability_delta)]);
  dialog(s.event_id,ui`<p>${tag(s.integrity_status)}</p><p>${s.integrity_reasons.join(' ') || 'Matched an approved release.'}</p><div class="shift">${table(['Entity','Before','After','Change'],rows,'No affected entities.')}</div>
    ${Object.entries(s.changes).map(([entity,c])=>{
      const before=c.before.forecast?.probability, after=c.after.forecast?.probability;
      return ui`<div class="entry"><strong>${entity}</strong>${Number.isFinite(after) ? rule(after,'thick',before) : ''}<p>${c.after.simple.change}</p><p class="sub">${c.after.judge.rationale}</p></div>`;
    })}
    <p>Paper cash · ${pct(s.portfolio_before.cash)} before / ${pct(s.portfolio_after.cash)} after</p>
    ${s.evidence_ids.map((eid,i)=>ui`<p>${linkAction('Open event passage '+(i+1),'document',eid)}</p>`)}
    ${linkAction('Open audit receipt','audit',s.audit_id)}`);
}
async function commands(cmd,value) {
  switch(cmd) {
    case 'page': location.hash=value; return;
    case 'replay': replayTrial(); return;
    case 'run':
      await api('research/'+part(state.entity)+'/run?view='+part(state.view),{method:'POST'});
      state=await loadLive(state.key,state.entity,state.view);notify('Research report ready.');break;
    case 'ingest':
      await api('dataset/ingest',{method:'POST'});state=await loadLive(state.key,state.entity,state.view);notify('Dataset admitted.');break;
    case 'rebalance':
      state.portfolio=await api('portfolio/rebalance',{method:'POST'});notify('Paper rebalance recorded.');break;
    case 'citation':
      showReceipt(state.key?(await api('evidence/'+part(value))).passages:[sample.citation]);return;
    case 'forecast':showForecast(state.key?await api('forecasts/'+part(value)):sample.forecast);return;
    case 'new-shock':shockForm();return;
    case 'shock':showShock(state.key?await api('shocks/'+part(value)):sample.shocks.find(s=>s.event===value));return;
    case 'document':showReceipt([await api('documents/'+part(value))]);return;
    case 'audit': {
      const receipt=await api('audit/'+part(value));
      dialog('Audit receipt',table(['Field','Value'],[['Action',receipt.action],['Recorded',dated(receipt.recorded_at)],
        ['Audit ID',receipt.audit_id],['Request ID',receipt.request_id]],''));return;
    }
    case 'paginate': {
      const [name,offset]=value.split(':'); const n=Number(offset);
      if(name==='forecasts'){state.registry=await api('forecasts?limit=50&offset='+n);state.forecastOffset=n;}
      else{const entries=await api('shocks?limit=30&offset='+n);state.shocks=entries.shocks;state.shockTotal=entries.total;state.shockOffset=n;}
      break;
    }
  }
  render();
}
async function execute(task, control) {
  if(busy) return;
  busy=true; if(control) control.disabled=true;
  $('#content').setAttribute('aria-busy','true');
  try { await task(); }
  catch(error){fail(error.message || 'Could not complete request.');}
  finally{busy=false;if(control)control.disabled=false;$('#content').setAttribute('aria-busy','false');}
}
document.addEventListener('click',event=>{
  const trigger=event.target.closest('[data-action]');
  if(trigger) execute(()=>commands(trigger.dataset.action,trigger.dataset.value),trigger);
});
$('#connect').addEventListener('click',()=>{
  if(busy || !sample) return;
  if(state.key){state=sampleState();render();notify('Disconnected. Showing the synthetic walkthrough.');}else connectDialog();
});
document.querySelector('.skip').addEventListener('click',event=>{event.preventDefault();$('#content').focus();});
modal.querySelector('.close').addEventListener('click',()=>modal.close());
modal.addEventListener('close',()=>{if(!modal.open)$('#dialog-body').replaceChildren();});
document.addEventListener('submit',event=>{
  const form=event.target;
  if(!['key-form','shock-form'].includes(form.id)) return;
  event.preventDefault();const data=new FormData(form);
  execute(async()=>{
    if(form.id==='key-form'){
      // The key travels in an HTTP header, which carries printable ASCII only (the launcher enforces the same).
      const key=String(data.get('key')).trim();
      if(!/^[!-~]+$/.test(key))throw new Error('A desk key uses printable ASCII characters without spaces.');
      const next=await loadLive(key);
      if(!modal.open || !form.isConnected)return;
      state=next;modal.close();render();notify('Connected to the local research desk.');
    } else {
      const body={entity_code:data.get('entity'),event_id:data.get('event'),passage:data.get('passage'),reference_id:data.get('reference') || null};
      const result=await api('shocks',{method:'POST',body});
      modal.close();state=await loadLive(state.key,body.entity_code,state.view);render();showShock(result);
    }
  },event.submitter);
});
document.addEventListener('change',event=>{
  if(!['entity','view'].includes(event.target.id) || !state.key)return;
  const entity=$('#entity').value,view=$('#view').value;
  execute(async()=>{try{Object.assign(state,await readEntity(state.key,entity,view),{entity,view});}finally{render();}},event.target);
});
window.addEventListener('hashchange',()=>{if(state){render();window.scrollTo(0,0);$('#content').focus({preventScroll:true});}});
compact.addEventListener('change',()=>{if(state)render();});
(async()=>{
  try{
    const response=await fetch('/desk-sample.json',{credentials:'omit'});
    if(!response.ok)throw new Error();
    sample=await response.json();state=sampleState();render();
  }catch{ $('#content').textContent='The saved walkthrough could not be loaded. Reload the desk to retry.';$('#content').setAttribute('aria-busy','false');}
})();
