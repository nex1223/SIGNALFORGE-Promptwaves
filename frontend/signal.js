'use strict';
// Motion for the walkthrough: the overview's signal-path figure, the three-event trial and the
// before/after gauges in shock dialogs. The markup already shows every final state, so reduced
// motion, a missing canvas or a script failure still leave complete content on screen.
const still = matchMedia('(prefers-reduced-motion: reduce)');
const finePointer = matchMedia('(hover: hover) and (pointer: fine)');
const easeOut = t => 1 - (1 - t) ** 3;
let figure = null, trialWatch = null, trialTimers = [], trialPlayed = false;

const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const unit = a => { const l = Math.hypot(...a); return [a[0] / l, a[1] / l, a[2] / l]; };
const mix = (a, b, t) => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t];
const segment = (a, b, n) => Array.from({length: n + 1}, (_, i) => mix(a, b, i / n));
const curve = (a, c, b, n) => Array.from({length: n + 1}, (_, i) => mix(mix(a, c, i / n), mix(c, b, i / n), i / n));

// The scene, in world units. A glass prism splits the source passage into the three analyst
// readings; a Judge gate recombines them into one forecast line. Depth carries the Forensic beam
// behind the others, because it inspects what the advocates pass over.
const FLOOR = -2.4;
const TRI = [90, 210, 330].map(d => [-1.5 + 1.4 * Math.cos(d * Math.PI / 180), 0.1 + 1.4 * Math.sin(d * Math.PI / 180)]);
const VERTS = [...TRI.map(([x, y]) => [x, y, 1.05]), ...TRI.map(([x, y]) => [x, y, -1.05])];
const FACES = [[0, 1, 2], [3, 5, 4], [0, 3, 4, 1], [1, 4, 5, 2], [2, 5, 3, 0]];
const EDGES = [[0, 1], [1, 2], [2, 0], [3, 4], [4, 5], [5, 3], [0, 3], [1, 4], [2, 5]];
const CENTRE = [0, 1, 2].map(i => VERTS.reduce((s, v) => s + v[i], 0) / VERTS.length);
const onFace = (a, b, t, z) => [TRI[a][0] + (TRI[b][0] - TRI[a][0]) * t, TRI[a][1] + (TRI[b][1] - TRI[a][1]) * t, z];
const SOURCE = [-6.4, -0.55, 0], ENTRY = onFace(0, 1, 0.56, 0), JUDGE = [3.1, 0, 0], FORECAST = [5.9, 0, 0];
const BEAMS = {
  bull: {exit: onFace(0, 2, 0.32, 0.35), bend: [1.0, 2.3, 1.1]},
  bear: {exit: onFace(0, 2, 0.74, 0.2), bend: [1.1, -2.1, 0.9]},
  forensic: {exit: onFace(0, 2, 0.52, -0.45), bend: [0.8, 0.3, -3.2]},
};
const PATHS = {in: segment(SOURCE, ENTRY, 28), out: segment(JUDGE, FORECAST, 28)};
for (const [name, beam] of Object.entries(BEAMS)) PATHS[name] = [...segment(ENTRY, beam.exit, 5), ...curve(beam.exit, beam.bend, JUDGE, 30).slice(1)];
const GATE = [[0.85, 0.85], [0.85, -0.85], [-0.85, -0.85], [-0.85, 0.85]].map(([y, z]) => [JUDGE[0], y, z]);
const FLOOR_DOTS = [];
for (let x = -8; x <= 8; x += 0.5) for (let z = -6; z <= 6; z += 0.5) FLOOR_DOTS.push([x, FLOOR, z]);

function signalFigure(canvas) {
  const ctx = canvas.getContext('2d');
  if (!ctx) { canvas.hidden = true; return null; }
  const css = getComputedStyle(document.documentElement);
  const tone = Object.fromEntries(['fg', 'soft', 'dim', 'lav', 'accent', 'bad', 'page'].map(k => [k, css.getPropertyValue('--' + k).trim()]));
  const beamTone = {in: tone.fg, bull: tone.fg, bear: tone.lav, forensic: tone.dim, out: tone.accent};
  const {passage, probability, entity} = canvas.dataset;
  const pointer = {x: 0, y: 0, tx: 0, ty: 0};
  let w = 0, h = 0, dpr = 1, frame = null, raf = 0, visible = false, last = 0, clock = 0, cycle = 0, flash = 0, pulses = [];

  // The camera is framed once per size from its resting pose; the gentle sway and pointer
  // parallax then move it without re-zooming, so the scene never breathes in and out.
  // Wide frames look along the beams from the front; square phone frames swing round so depth,
  // not width, carries the path from source to forecast.
  function pose() { return w / h >= 1.4 ? {yaw: 0.86, pitch: 0.3} : {yaw: 0.95, pitch: 0.34}; }
  function camera(yaw, pitch) {
    const target = [-0.35, -0.2, 0], r = 11;
    const eye = [target[0] + r * Math.sin(yaw) * Math.cos(pitch), target[1] + r * Math.sin(pitch), target[2] + r * Math.cos(yaw) * Math.cos(pitch)];
    const f = unit(sub(target, eye)), right = unit(cross(f, [0, 1, 0])), up = cross(right, f);
    return {eye, raw: p => { const d = sub(p, eye), z = dot(d, f); return [dot(d, right) / z, -dot(d, up) / z, z]; }};
  }
  function framing() {
    const {yaw, pitch} = pose(), cam = camera(yaw, pitch);
    // The point under the forecast reserves room for the probability figure drawn below it.
    const pts = [SOURCE, FORECAST, [FORECAST[0], FORECAST[1] - 1.9, FORECAST[2]], ...VERTS, ...GATE, ...Object.values(BEAMS).map(b => b.bend)].map(cam.raw);
    const xs = pts.map(p => p[0]), ys = pts.map(p => p[1]);
    const padX = Math.max(22, w * 0.05), padTop = Math.max(40, h * 0.12), padBottom = Math.max(16, h * 0.04);
    const scale = Math.min((w - 2 * padX) / (Math.max(...xs) - Math.min(...xs)), (h - padTop - padBottom) / (Math.max(...ys) - Math.min(...ys)));
    return {scale, ox: padX - Math.min(...xs) * scale + (w - 2 * padX - (Math.max(...xs) - Math.min(...xs)) * scale) / 2,
      oy: padTop - Math.min(...ys) * scale + (h - padTop - padBottom - (Math.max(...ys) - Math.min(...ys)) * scale) / 2};
  }

  function spawn(path, color, then, stopAt = 1) {
    pulses.push({path, color, then, stopAt, u: 0, life: 1, speed: path === 'in' || path === 'out' ? 0.95 : 0.7});
  }
  // One source passage every few seconds: three readings leave the prism, the Forensic reading of
  // every third passage is flagged and dies before the gate, and the Judge releases one forecast pulse.
  function launch() {
    const flagged = ++cycle % 3 === 0;
    spawn('in', tone.fg, () => {
      spawn('bull', tone.fg, () => { flash = 1; spawn('out', tone.accent); });
      spawn('bear', tone.lav);
      spawn('forensic', flagged ? tone.bad : tone.soft, null, flagged ? 0.58 : 1);
    });
  }
  function update(dt) {
    clock += dt;
    if (clock >= 2.6 || !cycle) { clock = 0; launch(); }
    flash = Math.max(0, flash - dt * 1.6);
    pointer.x += (pointer.tx - pointer.x) * Math.min(1, dt * 3);
    pointer.y += (pointer.ty - pointer.y) * Math.min(1, dt * 3);
    for (const p of pulses) {
      if (p.u < p.stopAt) p.u = Math.min(p.stopAt, p.u + p.speed * dt);
      else if (p.stopAt < 1) p.life -= dt * 1.8;
      if (p.u >= 1) { p.life = 0; p.then?.(); }
    }
    pulses = pulses.filter(p => p.life > 0);
  }

  function draw() {
    if (!w || !h) return;
    const t = performance.now() / 1000, moving = !still.matches;
    const base = pose();
    const cam = camera(base.yaw + (moving ? 0.06 * Math.sin(t / 7) + 0.1 * pointer.x : 0), base.pitch + (moving ? 0.025 * Math.sin(t / 11) - 0.05 * pointer.y : 0));
    const project = p => { const [x, y, z] = cam.raw(p); return [frame.ox + x * frame.scale, frame.oy + y * frame.scale, z]; };
    const small = w < 520;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);

    // Drafting floor: dots and a coarse grid, faded towards the edges by a radial mask.
    ctx.fillStyle = tone.lav;
    for (const d of FLOOR_DOTS) {
      const [x, y, z] = project(d);
      ctx.globalAlpha = Math.max(0, 0.55 - z / 40);
      ctx.fillRect(x - 0.6, y - 0.6, 1.2, 1.2);
    }
    ctx.globalAlpha = 0.16; ctx.strokeStyle = tone.lav; ctx.lineWidth = 1; ctx.beginPath();
    for (let x = -8; x <= 8; x += 2) { const a = project([x, FLOOR, -6]), b = project([x, FLOOR, 6]); ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]); }
    for (let z = -6; z <= 6; z += 2) { const a = project([-8, FLOOR, z]), b = project([8, FLOOR, z]); ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]); }
    ctx.stroke();
    const centre = project([0, FLOOR, 0]);
    const fade = ctx.createRadialGradient(centre[0], centre[1], 0, centre[0], centre[1], Math.max(w, h) * 0.62);
    fade.addColorStop(0, '#000'); fade.addColorStop(0.55, 'rgba(0,0,0,.6)'); fade.addColorStop(1, 'rgba(0,0,0,0)');
    ctx.globalAlpha = 1; ctx.globalCompositeOperation = 'destination-in'; ctx.fillStyle = fade; ctx.fillRect(0, 0, w, h);
    ctx.globalCompositeOperation = 'source-over';

    // Dimension lines: drops from the source, the gate and the forecast, and the forecast's floor trace.
    ctx.setLineDash([2, 4]); ctx.strokeStyle = tone.lav; ctx.globalAlpha = 0.45; ctx.beginPath();
    for (const p of [SOURCE, JUDGE, FORECAST]) { const a = project(p), b = project([p[0], FLOOR, p[2]]); ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]); }
    ctx.stroke(); ctx.setLineDash([]);
    stroke([[JUDGE[0], FLOOR, 0], [FORECAST[0], FLOOR, 0]].map(project), tone.accent, 0.3, 1);

    const pts = VERTS.map(project);
    const facing = FACES.map(f => {
      const mid = f.reduce((s, i) => s.map((v, k) => v + VERTS[i][k] / f.length), [0, 0, 0]);
      return dot(sub(mid, CENTRE), sub(cam.eye, mid)) > 0;
    });
    const edgeSeen = EDGES.map(([a, b]) => FACES.some((f, i) => facing[i] && f.includes(a) && f.includes(b)));
    ctx.setLineDash([3, 4]);
    EDGES.forEach(([a, b], i) => { if (!edgeSeen[i]) stroke([pts[a], pts[b]], tone.lav, 0.35, 1); });
    ctx.setLineDash([]);

    const projected = Object.fromEntries(Object.entries(PATHS).map(([k, path]) => [k, path.map(project)]));
    stroke(projected.in, tone.fg, 0.6, 1);
    stroke(projected.bull, beamTone.bull, 0.7, 1);
    stroke(projected.bear, beamTone.bear, 0.75, 1);
    ctx.setLineDash([2, 3]); stroke(projected.forensic, tone.soft, 0.6, 1); ctx.setLineDash([]);
    stroke(projected.out, tone.accent, 0.14, 7);
    stroke(projected.out, tone.accent, 1, 1.6);

    // Glass faces in front of the beams, then the visible edges.
    FACES.forEach((f, i) => {
      if (!facing[i]) return;
      ctx.beginPath(); f.forEach((v, k) => ctx[k ? 'lineTo' : 'moveTo'](pts[v][0], pts[v][1])); ctx.closePath();
      ctx.globalAlpha = f.length === 3 ? 0.07 : 0.05; ctx.fillStyle = tone.lav; ctx.fill();
    });
    EDGES.forEach(([a, b], i) => { if (edgeSeen[i]) stroke([pts[a], pts[b]], tone.fg, 0.85, 1); });

    const gate = GATE.map(project);
    stroke([...gate, gate[0]], tone.fg, 0.55 + 0.45 * flash, 1 + flash);
    const inner = GATE.map(([x, y, z]) => project([x + 0.12, y * 0.82, z * 0.82]));
    stroke([...inner, inner[0]], tone.lav, 0.4, 1);

    const shown = moving ? pulses : ['in', 'bull', 'bear', 'forensic', 'out'].map(path => ({path, u: 0.62, life: 1, color: path === 'out' ? tone.accent : beamTone[path]}));
    for (const p of shown) {
      const line = projected[p.path], head = p.u * (line.length - 1), tail = Math.max(0, head - 6);
      for (let i = Math.floor(tail); i < head; i++) {
        const a = line[i], b = line[Math.min(i + 1, line.length - 1)], k = Math.min(1, head - i);
        ctx.globalAlpha = p.life * ((i - tail) / (head - tail || 1)) * 0.95;
        ctx.strokeStyle = p.color; ctx.lineWidth = 2;
        ctx.beginPath(); ctx.moveTo(a[0], a[1]); ctx.lineTo(a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k); ctx.stroke();
      }
      const at = line[Math.min(line.length - 1, Math.round(head))];
      ctx.globalAlpha = p.life; ctx.fillStyle = p.color; ctx.fillRect(at[0] - 2, at[1] - 2, 4, 4);
    }

    const [sx, sy] = project(SOURCE), [fx, fy] = project(FORECAST), [gx, gy] = project(GATE[3]);
    ctx.globalAlpha = 1; ctx.fillStyle = tone.page; ctx.strokeStyle = tone.fg; ctx.lineWidth = 1;
    ctx.fillRect(sx - 3.5, sy - 3.5, 7, 7); ctx.strokeRect(sx - 3.5, sy - 3.5, 7, 7);
    ctx.globalAlpha = 0.22; ctx.fillStyle = tone.accent; ctx.fillRect(fx - 9, fy - 9, 18, 18);
    ctx.globalAlpha = 1; ctx.fillRect(fx - 4, fy - 4, 8, 8);

    const mono = small ? 9.5 : 10.5;
    label(sx, sy, 'Source', -1, mono);
    if (passage) text(sx - 4, sy + (small ? 24 : 32), '“' + passage + '”', `italic 400 ${small ? 15 : 19}px "Instrument Serif", Georgia, serif`, tone.soft, 'left');
    for (const [name, t, dir] of [['Bull', 0.4, -1], ['Bear', 0.5, 1], ['Forensic', 0.42, -1]]) {
      const [x, y] = projected[name.toLowerCase()][Math.round(t * (PATHS[name.toLowerCase()].length - 1))];
      label(x, y, name, dir, mono);
    }
    label(gx, gy, 'Judge', 1, mono, 'left', 18);
    label(fx, fy, 'Forecast' + (entity ? ' · ' + entity : ''), 1, mono, 'right', 22);
    if (probability) text(fx + 6, fy + (small ? 66 : 80), probability, `italic 400 ${small ? 32 : 44}px "Instrument Serif", Georgia, serif`, tone.accent, 'right');
    ctx.globalAlpha = 1;
  }
  // Labels sit on a plate of the page colour so beams and edges never run through the lettering.
  function plate(x, top, width, height) {
    ctx.globalAlpha = 0.78; ctx.fillStyle = tone.page; ctx.fillRect(x - 4, top - 2, width + 8, height + 4);
  }
  function stroke(points, color, alpha, width) {
    ctx.globalAlpha = alpha; ctx.strokeStyle = color; ctx.lineWidth = width;
    ctx.beginPath(); points.forEach((p, i) => ctx[i ? 'lineTo' : 'moveTo'](p[0], p[1])); ctx.stroke();
  }
  function text(x, y, value, font, color, align) {
    ctx.font = font; ctx.textAlign = 'left'; ctx.letterSpacing = '0px';
    const m = ctx.measureText(value), width = m.width;
    const left = Math.max(4, Math.min(w - 4 - width, align === 'right' ? x - width : x));
    plate(left, y - m.actualBoundingBoxAscent, width, m.actualBoundingBoxAscent + m.actualBoundingBoxDescent);
    ctx.globalAlpha = 1; ctx.fillStyle = color; ctx.fillText(value, left, y);
  }
  // A drafting callout: a short leader from the point, then an uppercase mono label.
  function label(x, y, value, dir, size, align = 'left', lead = 16) {
    const ty = y + dir * lead, caps = value.toUpperCase();
    ctx.globalAlpha = 0.6; ctx.strokeStyle = tone.lav; ctx.lineWidth = 1;
    ctx.beginPath(); ctx.moveTo(x, y + dir * 6); ctx.lineTo(x, ty); ctx.stroke();
    ctx.font = `500 ${size}px "IBM Plex Mono", Consolas, monospace`; ctx.letterSpacing = '0.16em'; ctx.textAlign = 'left';
    const width = ctx.measureText(caps).width;
    const left = Math.max(4, Math.min(w - 4 - width, align === 'right' ? x + 6 - width : x - 6));
    const base = ty + (dir < 0 ? -5 : size + 4);
    plate(left, base - size, width, size + 2);
    ctx.globalAlpha = 1; ctx.fillStyle = tone.soft; ctx.fillText(caps, left, base);
  }

  function resize() {
    const box = canvas.getBoundingClientRect();
    dpr = Math.min(2, devicePixelRatio || 1); w = box.width; h = box.height;
    canvas.width = Math.round(w * dpr); canvas.height = Math.round(h * dpr);
    frame = framing(); draw();
  }
  const running = () => visible && !document.hidden && !still.matches;
  function tick(now) {
    raf = 0;
    update(Math.min(0.05, (now - last) / 1000)); last = now; draw();
    if (running()) raf = requestAnimationFrame(tick);
  }
  function schedule() {
    if (running() && !raf) { last = performance.now(); raf = requestAnimationFrame(tick); }
    else if (!running()) { cancelAnimationFrame(raf); raf = 0; draw(); }
  }
  function onPointer(event) {
    pointer.tx = event.clientX / innerWidth * 2 - 1;
    pointer.ty = event.clientY / innerHeight * 2 - 1;
  }
  // Moving the window to a screen with another pixel density changes no CSS size, so the
  // ResizeObserver stays silent. A query for the current density notices instead.
  let density = null;
  function watchDensity() {
    density?.removeEventListener('change', onDensity);
    density = matchMedia(`(resolution: ${devicePixelRatio || 1}dppx)`);
    density.addEventListener('change', onDensity);
  }
  function onDensity() { resize(); watchDensity(); }
  watchDensity();
  const sizes = new ResizeObserver(resize);
  const view = new IntersectionObserver(([entry]) => { visible = entry.isIntersecting; schedule(); });
  sizes.observe(canvas); view.observe(canvas);
  document.addEventListener('visibilitychange', schedule);
  still.addEventListener('change', schedule);
  if (finePointer.matches) addEventListener('pointermove', onPointer, {passive: true});
  document.fonts?.ready.then(() => { if (!running()) draw(); });
  return {stop() {
    cancelAnimationFrame(raf); sizes.disconnect(); view.disconnect();
    density.removeEventListener('change', onDensity);
    document.removeEventListener('visibilitychange', schedule);
    still.removeEventListener('change', schedule);
    removeEventListener('pointermove', onPointer);
  }};
}

// Counts a percentage from data-from to data-to. Whole points only, so the figure never flickers
// through fractions on its way down.
function tween(el) {
  const from = Number(el.dataset.from), to = Number(el.dataset.to), start = performance.now();
  const step = now => {
    const t = Math.min(1, (now - start) / 900);
    el.textContent = pct(t < 1 ? Math.round((from + (to - from) * easeOut(t)) * 100) / 100 : to);
    if (t < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

// Autoplay waits until the visitor scrolls. A page that is only loaded, as by a screenshot tool,
// keeps the finished trial on screen.
let scrolled = false;
for (const type of ['wheel', 'touchmove', 'keydown']) addEventListener(type, () => { scrolled = true; }, {once: true, passive: true});

// Resets the trial to its opening frame: wires empty, gates closed, results dimmed.
function armTrial(list) {
  list.querySelectorAll('.event').forEach(row => row.classList.remove('go'));
  list.classList.add('armed');
}

function playTrial(list) {
  trialTimers.forEach(clearTimeout); trialTimers = [];
  trialPlayed = true;
  armTrial(list);
  // Commit the armed state first, or the first row would skip straight to its end state.
  list.getBoundingClientRect();
  [...list.querySelectorAll('.event')].forEach((row, i) => trialTimers.push(setTimeout(() => {
    row.classList.add('go');
    // The earlier figure appears only once its row starts, so a paused frame never shows a wrong result.
    row.querySelectorAll('.count[data-from]').forEach(el => {
      el.textContent = pct(Number(el.dataset.from));
      trialTimers.push(setTimeout(() => tween(el), 1100));
    });
  }, 250 + i * 2100)));
}

function replayTrial() {
  const list = document.querySelector('.trial');
  if (!list) return;
  list.scrollIntoView({behavior: still.matches ? 'auto' : 'smooth', block: 'center'});
  if (!still.matches) playTrial(list);
}

// Gauges in dialogs drain from the earlier probability to the recorded one.
function animateGauges(root) {
  if (still.matches) return;
  root.querySelectorAll('svg.rule[data-from]').forEach(svg => {
    const fill = svg.querySelector('.fill'), to = Number(fill.getAttribute('width')) / 100, from = Number(svg.dataset.from);
    if (!(to > 0) || !Number.isFinite(from) || from === to) return;
    fill.style.transform = `scaleX(${from / to})`;
    fill.getBoundingClientRect();
    requestAnimationFrame(() => { fill.style.transition = 'transform 1.1s cubic-bezier(.2,.7,.2,1) .25s'; fill.style.transform = 'scaleX(1)'; });
  });
}

function mountSignal(root) {
  figure?.stop(); figure = null;
  trialWatch?.disconnect(); trialWatch = null;
  trialTimers.forEach(clearTimeout); trialTimers = [];
  const canvas = root.querySelector('canvas.signal');
  if (canvas) figure = signalFigure(canvas);
  const list = root.querySelector('.trial');
  if (!list || still.matches || trialPlayed) return;
  // Arm as the trial's top edge scrolls in, so the reset happens at the margin; play once it is well in view.
  trialWatch = new IntersectionObserver(([entry]) => {
    if (!scrolled) return;
    if (entry.intersectionRatio >= 0.4) { trialWatch.disconnect(); trialWatch = null; playTrial(list); }
    else if (entry.isIntersecting) armTrial(list);
  }, {threshold: [0, 0.4]});
  trialWatch.observe(list);
}
