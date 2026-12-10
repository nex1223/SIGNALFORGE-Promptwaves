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
const pages = {overview:'Overview', research:'Research', forecasts:'Forecasts', portfolio:'Portfolio', shocks:'Market shocks', database:'Dataset'};
// Matches the 620px breakpoint in desk.css. Phones get a narrower chart so its labels stay readable.
const compact = matchMedia('(max-width:620px)');
const pct = n => Number.isFinite(n) ? new Intl.NumberFormat('en',{style:'percent',maximumFractionDigits:2}).format(n) : '—';
const num = n => Number.isFinite(n) ? n.toLocaleString('en') : '—';
const pretty = s => String(s ?? 'Unknown').replaceAll('_',' ');
const dated = s => s ? new Date(s).toLocaleString(undefined, {dateStyle:'medium',timeStyle:'short'}) : '—';
function delta(n) {
  if (!Number.isFinite(n)) return '—';
  const val = Math.round(n * 10000) / 100;
  return (val > 0 ? '+' : val < 0 ? '−' : '') + Math.abs(val) + ' pp';
}
// A hairline filled to a share of its width. The width is SVG geometry because the CSP forbids style attributes.
// With an earlier share, signal.js drains or fills the line from that value once it is on screen.
function rule(share, tone='', from=null) {
  const width = Math.min(1, Math.max(0, share)) * 100;
  return ui`<svg class="rule ${tone}" ${Number.isFinite(from) ? ui`data-from="${from}"` : ''} viewBox="0 0 100 2" preserveAspectRatio="none" aria-hidden="true"><rect class="track" width="100" height="2"/><rect class="fill" width="${width}" height="2"/></svg>`;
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
  return ui`<div class="pagehead"><div><div class="kicker ${state.key ? 'live' : ''}">${state.key ? 'Local desk' : 'Synthetic walkthrough'}</div><h1>${title}</h1><p>${description}</p></div><div class="controls">${options}</div></div>`;
}
function metric(label, value, note, share) {
  return ui`<div class="metric"><div class="metriclabel">${label}</div><b>${value}</b><small>${note}</small>${Number.isFinite(share) ? rule(share) : ''}</div>`;
}
// Phones restack tables of three or more columns into labelled rows. The explicit roles keep the
// table semantics that some browsers drop once CSS changes a table's display.
function table(headers, rows, noData) {
  if (!rows.length) return empty(noData);
  return ui`<div class="tablewrap"><table role="table" class="${headers.length>2?'wide':''}"><thead role="rowgroup"><tr role="row">${headers.map(h=>ui`<th scope="col" role="columnheader">${h}</th>`)}</tr></thead><tbody role="rowgroup">${rows.map(row=>ui`<tr role="row">${row.map((cell,i)=>ui`<td role="cell" data-label="${headers[i]}">${cell}</td>`)}</tr>`)}</tbody></table></div>`;
}
function timeline() {
  if (!state.key) return [{name:'Baseline',p:sample.forecast.probability}, ...sample.shocks.map(s=>({name:pretty(s.event),p:s.after_probability}))];
  return [...state.history].reverse()
    .map((f,i)=>({name:dated(f.created_at),p:f.probability,short:'V'+(i+1)}));
}
function chart(points) {
  if (!points.length) return empty(state.entity ? 'Run research to record a forecast for this entity.' : 'Admit the dataset to start recording forecasts.');
  const w=compact.matches?340:600, h=compact.matches?210:230, left=44, right=compact.matches?26:34, top=42, base=h-40;
  const values=points.map(o=>o.p);
  const lo=Math.max(0,Math.floor((Math.min(...values)-0.06)*10)/10);
  const hi=Math.min(1,Math.ceil((Math.max(...values)+0.06)*10)/10);
  const x=i=>left+i*(w-left-right)/Math.max(1,points.length-1);
  const y=p=>top+(hi-p)/(hi-lo)*(base-top);
  const line=points.reduce((s,el,i)=>i ? s+' H'+x(i)+' V'+y(el.p) : 'M'+x(i)+' '+y(el.p),'');
  const ticks=[hi,(lo+hi)/2,lo], last=points.length-1;
  // A fall into the last point arrives as a vertical segment above it, so that value is labelled below the point.
  const below=i=>i===last && i>0 && points[i-1].p>points[i].p;
  return ui`<svg class="chart" viewBox="0 0 ${w} ${h}" role="img" aria-label="${points.map(p=>p.name+' '+pct(p.p)).join(', ')}">
    <defs><linearGradient id="shade" x1="0" y1="0" x2="0" y2="1"><stop class="shade-top"/><stop class="shade-end" offset="1"/></linearGradient></defs>
    ${ticks.map(v=>ui`<line class="grid" x1="${left}" x2="${w-right}" y1="${y(v)}" y2="${y(v)}"/><text class="axis" x="0" y="${y(v)+4}">${pct(v)}</text>`)}
    ${points.map((p,i)=>below(i) ? '' : ui`<line class="drop" x1="${x(i)}" x2="${x(i)}" y1="${y(p.p)}" y2="${base}"/>`)}
    <path d="${line} V${base} H${left} Z" fill="url(#shade)"/><path class="line" d="${line}"/>
    ${points.map((p,i)=>ui`<circle class="dot ${i===last?'now':''}" cx="${x(i)}" cy="${y(p.p)}" r="4.5"><title>${p.name}: ${pct(p.p)}</title></circle>
      ${(i===0 || i===last) ? ui`<text class="value ${i===last?'now':''}" x="${x(i)}" y="${below(i) ? y(p.p)+32 : y(p.p)-15}" text-anchor="middle">${pct(p.p)}</text>` : ''}
      ${points.length<=5 || i===0 || i===last ? ui`<text class="xlabel" x="${x(i)}" y="${h-12}" text-anchor="middle">${p.short || p.name}</text>`:''}`)}
    </svg>`;
}
function allocation(pf) {
  if (!Number.isFinite(pf.cash)) return empty('Rebalance the paper portfolio to see allocation.');
  const rows=[...pf.positions.map(p=>[p.entity_code,p.weight,'']),['Cash',pf.cash,'quiet']];
  return ui`<div class="allocation"><p class="invested"><b>${pct(1-pf.cash)}</b>invested</p>${rule(1-pf.cash,'thick')}
  <div class="legend">${rows.map(([name,weight,tone])=>ui`<div class="legrow"><span>${name}</span>${rule(weight,tone)}<strong>${pct(weight)}</strong></div>`)}</div></div>`;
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
// The walkthrough's opening: the product's claim beside the signal-path figure that signal.js draws.
function hero() {
  const f=sample.forecast;
  return ui`<div class="pagehead hero"><div class="herocopy"><div class="kicker">Synthetic walkthrough</div>
    <h1>Only <em>verified</em> evidence moves the forecast.</h1>
    <p class="lede">SignalForge is a paper research desk. Bull, Bear and Forensic analysts read the same sources, every claim must match its exact source sentence, and a Judge turns what survives into a recorded probability. Rumours wait for corroboration. Text that tries to give the desk orders is quarantined.</p>
    <div class="controls">${action('Play the three events','replay','',true)}<a class="btn" href="#research">Open research</a></div>
    <ul class="facts"><li>No external calls</li><li>Append-only ledger</li><li>Paper trading only</li></ul></div>
    <figure class="figure"><canvas class="signal" role="img" data-passage="${sample.citation.passage}" data-probability="${pct(f.probability)}" data-entity="${f.entity_code}"
      aria-label="${'The source passage “'+sample.citation.passage+'” passes through a prism into Bull, Bear and Forensic readings. A Judge gate combines the verified readings into the '+f.entity_code+' baseline forecast of '+pct(f.probability)+'.'}"></canvas>
      <figcaption><b>Fig. 1</b>Baseline research on ${f.entity_code}: one source passage, three readings, one ruling.</figcaption></figure></div>`;
}
const gateNotes={admissible:'Matched an approved reference by ID, entity and exact text.'};
// Each saved event as a ruled row whose bottom hairline is its wire through the integrity gate.
function trial() {
  return panel('Three events, one gate',ui`<ol class="trial">${sample.shocks.map((s,i)=>{
    const moved=s.after_probability!==s.before_probability;
    return ui`<li class="event ${s.event} ${moved?'':'held'}"><span class="idx">${String(i+1).padStart(2,'0')}</span>
      <div class="ev-what"><span class="ev-name">${eventNames[s.event] || s.event}</span><q class="ev-quote">${s.passage}</q></div>
      <div class="ev-gate">${tag(s.status)}<p>${s.reasons?.[0] || gateNotes[s.status] || ''}</p></div>
      <div class="ev-effect"><b>${moved ? ui`${pct(s.before_probability)}<span class="arrow">→</span>` : ''}<span class="count" ${moved ? ui`data-from="${s.before_probability}" data-to="${s.after_probability}"` : ''}>${pct(s.after_probability)}</span></b>
        <p>${moved ? 'New forecast version for '+s.affected_entities.join(', ') : 'Forecast unchanged'}</p>${linkAction('Inspect','shock',s.event)}</div>
      <span class="wire" aria-hidden="true"><i class="in"></i><i class="out"></i></span></li>`;
  })}</ol>`,'','A verified release, an unverified rumour and a passage that tries to give the desk orders. Each meets the same integrity gate before it can touch the forecast.');
}
function overview() {
  const points=timeline(), last=points.at(-1), first=points[0], pf=state.portfolio;
  const probability=state.key && state.report && !state.report.forecast ? null : last?.p;
  return ui`${state.key ? heading('Desk overview',state.dataset.dataset_id || 'Waiting for dataset admission',ui`<a class="btn primary" href="#research">Open research</a>`) : ui`${hero()}${trial()}`}
  <div class="metrics">${metric('Forecast probability',pct(probability),state.entity || 'No entity selected',probability)}
  ${metric('Paper positions',num(pf.positions.length),'Allocated entities')}
  ${metric('Cash reserve',pct(pf.cash),'Unallocated capital',pf.cash)}
  ${metric('Market shocks',num(state.shockTotal),'Recorded events')}</div>
  <div class="split"><section class="panel chartpanel"><div class="panelhead"><div><h2>Forecast trajectory</h2><p>${state.key ? 'Recorded forecast versions' : 'Probability across the walkthrough'}</p></div>${state.entity && ui`<span class="ticker">${state.entity}</span>`}</div>
  ${chart(points)}${last && ui`<p class="chartnote">${points.length>1 ? delta(last.p-first.p)+' across displayed observations' : 'First recorded probability'}</p>`}</section>
  ${panel('Capital allocation',allocation(pf),linkAction('Details','page','portfolio'),'Current paper weights')}</div>
  ${state.key ? panel('Shock ledger',eventTable(state.recentShocks.slice(0,4)),linkAction('View all','page','shocks')) : ''}`;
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
  return ui`${header}<div class="stack">${panel('Tribunal decision',ui`<p class="finding">${simple.finding}</p><div class="inline">${tag(sampleMode ? f.direction : r.judge.decision)} <strong>${pct(f?.probability)}</strong> <span class="dim">${f?.target?.definition || 'No forecast issued'}</span></div>${Number.isFinite(f?.probability) ? rule(f.probability) : ''}`,runControl)}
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
  <div class="stack">${panel('Admission',ui`<div class="inline">${tag(d.status)}<strong>${d.dataset_id || 'No dataset admitted'}</strong></div><p class="sub">Cutoff · ${d.cutoff ?? 'Not supplied'}</p>
  ${state.key && d.status==='awaiting_dataset' ? ui`<p>Place the official research files and manifest.json in the configured dataset directory, then ingest the local manifest.</p>`:''}`)}
  ${panel('Source files',state.key?table(['File','Rows','Admitted','After cutoff'],files.map(f=>[f.file,num(f.rows),num(f.stored),num(f.after_cutoff)]),'No source files admitted.'):table(['Cited file','Locator','Receipt'],[[sample.citation.file_name,sample.citation.record_locator,linkAction('Inspect','citation','sample')]],''))}
  ${panel('Forecast target',ui`<p>${d.target?.definition || 'No official target supplied.'}</p><span class="sub">${d.target?.horizon || ''} ${d.target?.benchmark ? '· '+d.target.benchmark:''}</span>`)}</div>`;
}
