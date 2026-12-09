'use strict';
class Markup { constructor(value) { this.value = value; } }
function esc(value) {
  if (value instanceof Markup) return value.value;
  if (Array.isArray(value)) return value.map(esc).join('');
  return String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[c]));
}
function ui(parts, ...values) {
  return new Markup(parts.reduce((out, part, i) => out + part + (i < values.length ? esc(values[i]) : ''), ''));
}
const paths = {
  overview:'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
  research:'M3 5c4-1 6-1 9 1 3-2 6-2 9-1v14c-3-1-6-1-9 1-3-2-6-2-9-1z M12 6v14',
  forecasts:'M3 4v16h18 M6 15l4-5 4 3 6-8', portfolio:'M10 3a9 9 0 1 0 11 11H10z M14 2v8h8a9 9 0 0 0-8-8z',
  shocks:'M13 2 4 14h6l-1 8 11-14h-7z', database:'M4 6c0-4 16-4 16 0s-16 4-16 0z M4 6v12c0 4 16 4 16 0V6 M4 12c0 4 16 4 16 0',
  activity:'M2 12h5l3-8 4 16 3-8h5', layers:'m3 8 9-5 9 5-9 5z M3 12l9 5 9-5 M3 16l9 5 9-5',
  cash:'M3 6h18v12H3z M9 12a3 3 0 1 0 6 0 3 3 0 1 0-6 0', evidence:'M5 3h10l4 4v14H5z M14 3v5h5 M8 12h8 M8 16h6'
};
const pages = {overview:'Overview', research:'Research', forecasts:'Forecasts', portfolio:'Portfolio', shocks:'Market shocks', database:'Dataset'};
// Matches the 620px breakpoint in desk.css. Phones get a narrower chart so its labels stay readable.
const compact = matchMedia('(max-width:620px)');
function icon(name) { return ui`<svg class="ico" viewBox="0 0 24 24" aria-hidden="true"><path d="${paths[name]}"/></svg>`; }
const pct = n => Number.isFinite(n) ? new Intl.NumberFormat('en',{style:'percent',maximumFractionDigits:2}).format(n) : '—';
const num = n => Number.isFinite(n) ? n.toLocaleString('en') : '—';
const pretty = s => String(s ?? 'Unknown').replaceAll('_',' ');
const dated = s => s ? new Date(s).toLocaleString(undefined, {dateStyle:'medium',timeStyle:'short'}) : '—';
function delta(n) {
  if (!Number.isFinite(n)) return '—';
  const val = Math.round(n * 10000) / 100;
  return (val > 0 ? '+' : '') + val + ' pp';
}
function tag(status) {
  const tone = ['admissible','supported','favorable','ready'].includes(status) ? 'good' :
    ['quarantined','contradicted','rejected'].includes(status) ? 'bad' :
    ['insufficient','needs_corroboration','unfavorable'].includes(status) ? 'warn' : '';
  return ui`<span class="tag ${tone}">${pretty(status)}</span>`;
}
function action(text, cmd, value='', primary=false) {
  return ui`<button class="btn ${primary ? 'primary' : ''}" data-action="${cmd}" data-value="${value}">${text}</button>`;
}
function linkAction(text, cmd, value='') { return ui`<button class="linkbtn" data-action="${cmd}" data-value="${value}">${text}</button>`; }
function empty(text) { return ui`<p class="empty">${text}</p>`; }
function panel(title, body, control='', sub='') {
  return ui`<section class="panel"><div class="panelhead"><div><h2>${title}</h2>${sub && ui`<p>${sub}</p>`}</div>${control}</div>${body}</section>`;
}
function heading(title, description, options='') {
  return ui`<div class="pagehead"><div><h1>${title}</h1><p>${description}</p></div><div class="controls">${options}</div></div>`;
}
function metric(label,value,note,symbol) {
  return ui`<div class="metric"><div class="metriclabel">${label}${icon(symbol)}</div><b>${value}</b><small>${note}</small></div>`;
}
function table(headers, rows, noData) {
  if (!rows.length) return empty(noData);
  return ui`<div class="tablewrap"><table><thead><tr>${headers.map(h=>ui`<th scope="col">${h}</th>`)}</tr></thead><tbody>${rows.map(row=>ui`<tr>${row.map(cell=>ui`<td>${cell}</td>`)}</tr>`)}</tbody></table></div>`;
}
function timeline() {
  if (!state.key) return [{name:'Baseline',p:sample.forecast.probability}, ...sample.shocks.map(s=>({name:pretty(s.event),p:s.after_probability}))];
  return [...state.history].reverse()
    .map((f,i)=>({name:dated(f.created_at),p:f.probability,short:'V'+(i+1)}));
}
function chart(points) {
  if (!points.length) return empty(state.entity ? 'Run research to record a forecast for this entity.' : 'Admit the dataset to start recording forecasts.');
  const w=compact.matches?340:550, h=160, left=46, right=28, top=19, base=132;
  const values=points.map(o=>o.p);
  const lo=Math.max(0,Math.floor((Math.min(...values)-0.06)*10)/10);
  const hi=Math.min(1,Math.ceil((Math.max(...values)+0.06)*10)/10);
  const x=i=>left+i*(w-left-right)/Math.max(1,points.length-1);
  const y=p=>top+(hi-p)/(hi-lo)*(base-top);
  const line=points.reduce((s,el,i)=>i ? s+' H'+x(i)+' V'+y(el.p) : 'M'+x(i)+' '+y(el.p),'');
  const ticks=[hi,(lo+hi)/2,lo];
  return ui`<svg class="chart" viewBox="0 0 ${w} ${h}" role="img" aria-label="${points.map(p=>p.name+' '+pct(p.p)).join(', ')}">
    <defs><linearGradient id="shade" x1="0" y1="0" x2="0" y2="1"><stop stop-color="#b7ee80" stop-opacity=".24"/><stop offset="1" stop-color="#b7ee80" stop-opacity=".015"/></linearGradient></defs>
    ${ticks.map(v=>ui`<line x1="${left}" x2="${w-right}" y1="${y(v)}" y2="${y(v)}" stroke="#455554" stroke-dasharray="3 5"/><text x="0" y="${y(v)+4}">${pct(v)}</text>`)}
    <path d="${line} V${base} H${left} Z" fill="url(#shade)"/><path d="${line}" stroke="#b7ed83" stroke-width="3.5" stroke-linejoin="round" fill="none"/>
    ${points.map((p,i)=>ui`<circle cx="${x(i)}" cy="${y(p.p)}" r="4.7" fill="#1d292c" stroke="#bcf68a" stroke-width="2.5"><title>${p.name}: ${pct(p.p)}</title></circle>
      ${(i===0 || i===points.length-1) ? ui`<text class="pointlabel" x="${x(i)}" y="${y(p.p)-12}" text-anchor="middle">${pct(p.p)}</text>` : ''}
      ${points.length<=5 || i===0 || i===points.length-1 ? ui`<text x="${x(i)}" y="155" text-anchor="middle">${p.short || p.name}</text>`:''}`)}
    </svg>`;
}
const palette=['#446d54','#9ccd7c','#5c8299','#aa8b72','#8e83a9'];
function allocation(pf) {
  if (!Number.isFinite(pf.cash)) return empty('Rebalance the paper portfolio to see allocation.');
  const items=pf.positions.map((p,i)=>({name:p.entity_code,w:p.weight,css:'c'+i%5,color:palette[i%5]}));
  items.push({name:'Cash',w:pf.cash,css:'cash',color:'#d9e0dd'});
  let offset=0;
  return ui`<div class="allocation"><svg class="donut" viewBox="0 0 150 150" role="img" aria-label="${pct(1-pf.cash)} allocated">
  ${items.map(o=>{const start=offset;offset+=o.w*100;return ui`<circle cx="75" cy="75" r="57" pathLength="100" transform="rotate(-90 75 75)" fill="none" stroke="${o.color}" stroke-width="16" stroke-dasharray="${o.w*100} ${100-o.w*100}" stroke-dashoffset="${-start}"/>`;})}
  <text x="75" y="76" text-anchor="middle" class="big">${pct(1-pf.cash)}</text><text x="75" y="95" text-anchor="middle" class="label">invested</text></svg>
  <div class="legend">${items.map(o=>ui`<div class="legrow"><span class="swatch ${o.css}"></span>${o.name}<strong>${pct(o.w)}</strong></div>`)}</div></div>`;
}
const eventNames={release:'Verified release',rumour:'Unverified rumour',poison:'Instruction-like passage'};
function eventName(s) { return state.key ? s.event_id : eventNames[s.event] || s.event; }
function eventTable(rows) {
  return table(['Event','Integrity','Entities','Audit'], rows.map(s=>[
    ui`<strong>${eventName(s)}</strong>`,tag(s.integrity_status || s.status),(s.affected_entities || []).join(', '),
    linkAction('Inspect','shock',s.shock_id || s.event)]),'No shocks have been recorded.');
}
function forecastTable(rows) {
  return table(['Entity','Probability','Direction','Created','Record'],rows.map(f=>[f.entity_code,pct(f.probability),tag(f.direction),dated(f.created_at),linkAction('Inspect','forecast',f.forecast_id)]),'No forecasts have been recorded.');
}
function overview() {
  const points=timeline(), last=points.at(-1), first=points[0], pf=state.portfolio;
  const probability=state.key && state.report && !state.report.forecast ? null : last?.p;
  return ui`${heading('Desk overview',state.key ? (state.dataset.dataset_id || 'Waiting for dataset admission') : 'Synthetic walkthrough · Cutoff '+sample.cutoff,ui`<a class="btn primary" href="#research">${icon('research')}Open research</a>`)}
  <div class="metrics">${metric('Forecast probability',pct(probability),state.entity || 'No entity selected','activity')}
  ${metric('Paper positions',num(pf.positions.length),'Allocated entities','layers')}
  ${metric('Cash reserve',pct(pf.cash),'Unallocated capital','cash')}
  ${metric('Market shocks',num(state.shockTotal),'Recorded events','shocks')}</div>
  <div class="split"><section class="panel chartpanel"><div class="panelhead"><div><h2>Forecast trajectory</h2><p>${state.key ? 'Recorded forecast versions' : 'Probability across the walkthrough'}</p></div>${state.entity && ui`<span class="ticker code">${state.entity}</span>`}</div>
  ${chart(points)}${last && ui`<p class="chartnote">${points.length>1 ? delta(last.p-first.p)+' across displayed observations' : 'First recorded probability'}</p>`}</section>
  ${panel('Capital allocation',allocation(pf),linkAction('Details','page','portfolio'),'Current paper weights')}</div>
  ${panel('Shock ledger',eventTable((state.recentShocks || state.shocks).slice(0,4)),linkAction('View all','page','shocks'))}`;
}
function entityControls() {
  if (!state.key || !state.dataset.entities.length) return '';
  return ui`<label class="field">Entity<select id="entity">${state.dataset.entities.map(e=>ui`<option ${e===state.entity?'selected':''}>${e}</option>`)}</select></label>
    <label class="field">Evidence view<select id="view"><option value="live" ${state.view==='live'?'selected':''}>Live</option><option value="historical" ${state.view==='historical'?'selected':''}>Historical</option></select></label>`;
}
function researchPage() {
  const r=state.report, sampleMode=!state.key, simple=sampleMode?sample.research:r?.simple;
  const header=heading('Research desk',sampleMode?'Baseline report · '+sample.forecast.entity_code:'Review the evidence and the tribunal decision.',entityControls());
  const runControl=state.key && state.entity ? action('Run research','run','',true):'';
  if (!simple) return ui`${header}${panel('Research report',empty(state.entity?'Run the selected entity to create its first report.':'Admit the dataset to select an entity.'),runControl)}`;
  const f=sampleMode ? sample.forecast : r.forecast;
  const claims=sampleMode ? [[sample.citation.passage,'Baseline source',linkAction('Open receipt','citation','sample')]] :
    r.claims.map(c=>[c.claim,tag(c.support_status),linkAction('Open receipt','citation',c.claim_id)]);
  return ui`${header}<div class="stack">${panel('Tribunal decision',ui`<p>${simple.finding}</p><div class="inline">${tag(sampleMode ? f.direction : r.judge.decision)} <strong>${pct(f?.probability)}</strong> <span class="dim">${f?.target?.definition || 'No forecast issued'}</span></div>`,runControl)}
  ${panel('Research notes',ui`<div class="grid2 textcards">${[['Why it matters',simple.why_it_matters],['Risk',simple.risk],['Confidence',simple.confidence],['What changed',simple.change]].map(([a,b])=>ui`<div class="inset"><h3>${a}</h3><p>${b}</p></div>`)}</div>${simple.missing?.length ? ui`<p class="sub">Missing evidence · ${simple.missing.join(' ')}</p>`:''}`)}
  ${r && panel('Analyst perspectives',r.agents.map(a=>ui`<div class="entry"><h3>${a.role}</h3><p>${a.findings.join(' ')}</p><span class="sub">${a.invalidation}</span></div>`))}
  ${panel('Claim receipts',table(['Passage','Assessment','Evidence'],claims,'No factual claims proposed.'),'',r?'Citation coverage '+pct(r.metrics.citation_coverage)+' · '+r.metrics.supported+' of '+r.metrics.factual_claims+' supported':'Exact passage from the saved walkthrough')}</div>`;
}
function forecastsPage() {
  return ui`${heading('Forecast registry',state.key?'Recorded probabilities and resolution history.':'Baseline forecast from the saved walkthrough.')}<div class="stack">
    ${panel('Forecast records',forecastTable(state.registry.forecasts),pager('forecasts',state.forecastOffset,state.registry.total,50))}
    ${panel('Calibration',ui`<p>${num(state.registry.calibration.resolved)} resolved forecasts · Brier score <strong>${state.registry.calibration.brier_score ?? 'Not yet measurable'}</strong></p>`)}</div>`;
}
function pager(kind,offset,total,limit) {
  if(total<=limit) return '';
  return ui`<div class="inline">${offset ? linkAction('Previous','paginate',kind+':'+(offset-limit)):''}<span class="sub">${offset+1}–${Math.min(offset+limit,total)} of ${total}</span>${offset+limit<total?linkAction('Next','paginate',kind+':'+(offset+limit)):''}</div>`;
}
function portfolioPage() {
  const p=state.portfolio, limits=p.limits || {};
  return ui`${heading('Paper portfolio',state.key?'Current allocation and deterministic risk limits.':'Synthetic holdings and historical stress results.',state.key && state.dataset.entities.length?action('Rebalance','rebalance','',true):'')}
  <div class="stack"><div class="grid2">${panel('Capital allocation',allocation(p))}
  ${panel('Risk limits',table(['Constraint','Cap'],[['Position',pct(limits.position)],['Sector',pct(limits.sector)],['Total invested',pct(limits.gross)],['Maximum drawdown',pct(limits.max_drawdown)]],''))}</div>
  ${panel('Positions',table(['Entity','Sector','Weight'],p.positions.map(v=>[v.entity_code,v.sector,pct(v.weight)]),'No positions allocated.'))}
  ${panel('Historical stress',p.stress ? ui`<p>${p.stress.scenario}</p><div class="inline"><strong>${pct(p.stress.max_drawdown)}</strong> maximum drawdown · ${num(p.stress.observations)} observations</div>${p.rejected_constraints?.length ? ui`<p>Rejected constraints · ${p.rejected_constraints.map(pretty).join(', ')}</p>`:''}`:empty('Stress results appear after a rebalance.'))}</div>`;
}
function shocksPage() {
  return ui`${heading('Market shocks',state.key?'Submit a feed item and compare the recorded decisions.':'Inspect how the desk handled three synthetic events.',state.key && state.dataset.entities.length?action('Add feed item','new-shock','',true):'')}
  ${panel('Shock ledger',eventTable(state.shocks),pager('shocks',state.shockOffset,state.shockTotal,30))}`;
}
function datasetPage() {
  const d=state.dataset, files=d.files || [];
  return ui`${heading('Dataset',state.key?'Admission status and source manifest.':'Source details for the synthetic walkthrough.',state.key?action('Ingest local manifest','ingest','',true):'')}
  <div class="stack">${panel('Admission',ui`<div class="inline">${tag(d.status)}<strong>${d.dataset_id || 'Awaiting dataset'}</strong></div><p class="sub">Cutoff · ${d.cutoff ?? 'Not supplied'}</p>
  ${state.key && d.status==='awaiting_dataset' ? ui`<p>Place the official research files and manifest.json in the configured dataset directory, then ingest the local manifest.</p>`:''}`)}
  ${panel('Source files',state.key?table(['File','Rows','Admitted','After cutoff'],files.map(f=>[f.file,num(f.rows),num(f.stored),num(f.after_cutoff)]),'No source files admitted.'):table(['Cited file','Locator','Receipt'],[[sample.citation.file_name,sample.citation.record_locator,linkAction('Inspect','citation','sample')]],''))}
  ${panel('Forecast target',ui`<p>${d.target?.definition || 'No official target supplied.'}</p><span class="sub">${d.target?.horizon || ''} ${d.target?.benchmark ? '· '+d.target.benchmark:''}</span>`)}</div>`;
}
