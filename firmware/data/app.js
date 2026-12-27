'use strict';

/* ── State ─────────────────────────────────────────── */
const S = {
  ws: null, connected: false, viewerOnly: false,
  fsm: 'BOOT', homed: false, motorsOn: false, speed: 25,
  joints: [0,0,0], j4: 0, grip: 0, gripState: 'N',
  jogActive: {}, jogTimers: {},
  stepSize: 1, jogMode: 'joint',
  wifiMode: 'AP', wifiSSID: 'RobotKol',
  particles: [], animFrame: 0
};

/* ── DOM refs ──────────────────────────────────────── */
const $ = s => document.querySelector(s);
const $$ = s => document.querySelectorAll(s);

/* ── WebSocket ─────────────────────────────────────── */
function wsConnect() {
  const host = location.hostname || '192.168.4.1';
  const url = `ws://${host}:81`;
  S.ws = new WebSocket(url);
  S.ws.onopen = () => {
    S.connected = true;
    updateStatus();
    hbStart();
    toast('Bağlandı', 'info');
  };
  S.ws.onclose = () => {
    S.connected = false;
    S.homed = false;
    S.motorsOn = false;
    updateStatus();
    hbStop();
    setTimeout(wsConnect, 2000);
  };
  S.ws.onerror = () => {};
  S.ws.onmessage = e => parseMsg(e.data);
}

function wsSend(cmd) {
  if (S.ws && S.ws.readyState === 1) S.ws.send(cmd + '\n');
}

/* ── Heartbeat ─────────────────────────────────────── */
let hbInterval = null;
function hbStart() { hbStop(); hbInterval = setInterval(() => wsSend('HB'), 200); }
function hbStop() { if (hbInterval) { clearInterval(hbInterval); hbInterval = null; } }

/* ── Message parser ────────────────────────────────── */
function parseMsg(raw) {
  const lines = raw.split('\n');
  for (const line of lines) {
    const l = line.trim();
    if (!l) continue;
    if (l.startsWith('HELLO')) {
      const m = l.match(/viewer=(\d)/);
      S.viewerOnly = m && m[1] === '1';
      const wm = l.match(/wifi=(\w+)/);
      if (wm) S.wifiMode = wm[1];
      const ss = l.match(/ssid=([^\s]+)/);
      if (ss) S.wifiSSID = ss[1];
      updateViewerOnly();
      updateWifi();
    } else if (l.startsWith('T,')) {
      parseTelemetry(l);
    } else if (l.startsWith('OK ')) {
      // command ack
    } else if (l.startsWith('ERR ')) {
      toast(l, 'error');
    } else if (l.startsWith('ALARM ')) {
      toast('⚠ ' + l, 'error');
      S.fsm = 'FAULT';
      updateStatus();
    } else if (l.startsWith('WARN ')) {
      toast(l, 'info');
    } else if (l.startsWith('BOOT ')) {
      S.fsm = 'NEEDS_HOME';
      S.homed = false;
      updateStatus();
    }
  }
}

function parseTelemetry(line) {
  const p = line.split(',');
  if (p.length < 9) return;
  S.fsm = p[2];
  S.joints = [parseFloat(p[3]), parseFloat(p[4]), parseFloat(p[5])];
  S.motorsOn = p[6] === '1';
  S.homed = p[7] === '1';
  S.speed = parseInt(p[8]);
  // gripper fields
  if (p.length >= 11) {
    S.grip = parseFloat(p[9]);
    S.gripState = p[10];
  }
  // J4 fields
  if (p.length >= 13) {
    S.j4 = parseFloat(p[11]);
  }
  updateTelemetry();
}

/* ── UI Updates ────────────────────────────────────── */
function updateStatus() {
  const dot = $('.status-dot');
  const txt = $('.status-text');
  const fsm = $('.fsm-badge');
  if (S.connected) {
    dot.classList.add('ok');
    txt.textContent = S.viewerOnly ? 'İzleme modu' : 'Bağlı';
  } else {
    dot.classList.remove('ok');
    txt.textContent = 'Bağlantı yok…';
  }
  fsm.textContent = S.fsm;
  fsm.className = 'fsm-badge ' + (S.fsm.includes('FAULT') || S.fsm === 'ESTOP' ? 'fault' : 'ready');
  updateBtnStates();
}

function updateWifi() {
  const badge = $('.wifi-badge');
  badge.textContent = S.wifiMode === 'STA' ? '📶 ' + S.wifiSSID : '📡 AP';
}

function updateViewerOnly() {
  const ov = $('.viewer-only');
  if (S.viewerOnly) {
    ov.style.display = 'block';
    ov.textContent = '👁 İzleme modu — PC bağlı, kontrol devre dışı';
  } else {
    ov.style.display = 'none';
  }
}

function updateTelemetry() {
  // Joint values
  for (let i = 0; i < 3; i++) {
    const el = $(`#j${i+1}-val`);
    if (el) el.textContent = S.joints[i].toFixed(1) + '°';
    const fill = $(`#j${i+1}-fill`);
    if (fill) {
      const pct = Math.abs(S.joints[i]) / 170 * 50;
      fill.style.width = pct + '%';
      fill.style.left = S.joints[i] >= 0 ? '50%' : (50 - pct) + '%';
    }
  }
  // J4
  const j4v = $('#j4-val');
  if (j4v) j4v.textContent = S.j4.toFixed(1) + '°';
  // Gripper
  const gv = $('#grip-val');
  if (gv) gv.textContent = Math.round(S.grip) + '%';
  // Speed
  const sv = $('.speed-val');
  if (sv) sv.textContent = S.speed + '%';
  const sl = $('#speed-slider');
  if (sl && document.activeElement !== sl) sl.value = S.speed;
  // FSM
  updateStatus();
  // Update 3D twin
  if (window.updateRobot3D) window.updateRobot3D(S.joints[0], S.joints[1], S.joints[2], S.j4);
}

function updateBtnStates() {
  const canMove = S.connected && S.homed && S.motorsOn && !S.viewerOnly &&
    !S.fsm.includes('FAULT') && S.fsm !== 'ESTOP';
  $$('.jog-btn').forEach(b => b.disabled = !canMove);
  const motorBtn = $('#btn-motor');
  if (motorBtn) {
    motorBtn.textContent = S.motorsOn ? '🔌 Motorları Kapat' : '⚡ Motorları Aç';
    motorBtn.disabled = !S.connected || S.viewerOnly;
  }
  const homeBtn = $('#btn-home');
  if (homeBtn) homeBtn.disabled = !S.connected || !S.motorsOn || S.viewerOnly;
  const clearBtn = $('#btn-clear');
  if (clearBtn) clearBtn.disabled = !S.connected || S.viewerOnly ||
    (!S.fsm.includes('FAULT') && S.fsm !== 'ESTOP');
}

/* ── Toast ─────────────────────────────────────────── */
let toastTimer = null;
function toast(msg, type) {
  const el = $('.toast');
  el.textContent = msg;
  el.className = 'toast ' + type + ' show';
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove('show'), 3000);
}

/* ── Jog (dead-man touch) ──────────────────────────── */
function jogStart(axis, dir) {
  if (S.viewerOnly || !S.homed || !S.motorsOn) return;
  const key = axis + dir;
  if (S.jogActive[key]) return;
  S.jogActive[key] = true;
  const send = () => {
    if (!S.jogActive[key]) return;
    if (axis <= 3) {
      wsSend(`JOG ${axis} ${dir} 200`);
    } else if (axis === 4) {
      wsSend(`JOG 4 ${dir} 200`);
    }
    S.jogTimers[key] = setTimeout(send, 75);
  };
  send();
  ripple(event);
}

function jogStop(axis, dir) {
  const key = axis + dir;
  S.jogActive[key] = false;
  clearTimeout(S.jogTimers[key]);
  wsSend('STOP');
}

function jogStepBtn(axis, dir) {
  if (S.viewerOnly || !S.homed || !S.motorsOn) return;
  const deg = S.stepSize * dir;
  if (axis <= 3) {
    const target = [...S.joints];
    target[axis-1] += deg;
    wsSend(`MOVEJ ${target[0].toFixed(2)} ${target[1].toFixed(2)} ${target[2].toFixed(2)}`);
  } else if (axis === 4) {
    wsSend(`J4 ${(S.j4 + deg).toFixed(2)}`);
  }
  ripple(event);
}

/* ── E-STOP ────────────────────────────────────────── */
function sendEstop() {
  wsSend('ESTOP');
  wsSend('ESTOP');
  wsSend('ESTOP');
  const btn = $('.estop-btn');
  btn.classList.add('triggered');
  setTimeout(() => btn.classList.remove('triggered'), 1000);
  navigator.vibrate && navigator.vibrate([100, 50, 100]);
}

/* ── Commands ──────────────────────────────────────── */
function toggleMotor() {
  wsSend(S.motorsOn ? 'EN 0' : 'EN 1');
  ripple(event);
}
function sendHome() {
  wsSend('ZERO');
  ripple(event);
}
function sendClear() {
  wsSend('CLEAR');
  ripple(event);
}
function sendSpeed(val) {
  S.speed = parseInt(val);
  wsSend('SPEED ' + S.speed);
  $('.speed-val').textContent = S.speed + '%';
}
function sendGrip(cmd) {
  wsSend(cmd);
  ripple(event);
}
function sendMoveJ() {
  const j1 = parseFloat($('#mj-j1').value) || 0;
  const j2 = parseFloat($('#mj-j2').value) || 0;
  const j3 = parseFloat($('#mj-j3').value) || 0;
  wsSend(`MOVEJ ${j1.toFixed(2)} ${j2.toFixed(2)} ${j3.toFixed(2)}`);
  ripple(event);
}
function setStepSize(sz) {
  S.stepSize = sz;
  $$('.step-opt').forEach(e => e.classList.toggle('active', parseFloat(e.dataset.sz) === sz));
}

/* ── Button ripple effect ──────────────────────────── */
function ripple(e) {
  if (!e || !e.target) return;
  const btn = e.target.closest('.btn,.jog-btn,.grip-btn,.estop-btn');
  if (!btn) return;
  const r = document.createElement('span');
  r.style.cssText = `position:absolute;border-radius:50%;background:rgba(255,255,255,.3);
    width:60px;height:60px;transform:translate(-50%,-50%) scale(0);
    animation:ripple-anim .4s ease-out forwards;pointer-events:none`;
  const rect = btn.getBoundingClientRect();
  const x = (e.touches ? e.touches[0].clientX : e.clientX) - rect.left;
  const y = (e.touches ? e.touches[0].clientY : e.clientY) - rect.top;
  r.style.left = x + 'px';
  r.style.top = y + 'px';
  btn.style.position = 'relative';
  btn.style.overflow = 'hidden';
  btn.appendChild(r);
  setTimeout(() => r.remove(), 400);
}

/* ── Particle system ───────────────────────────────── */
const particleCvs = document.createElement('canvas');
const pCtx = particleCvs.getContext('2d');
particleCvs.className = 'particles';
document.body.prepend(particleCvs);

function resizeParticles() {
  particleCvs.width = window.innerWidth;
  particleCvs.height = window.innerHeight;
}
window.addEventListener('resize', resizeParticles);
resizeParticles();

for (let i = 0; i < 40; i++) {
  S.particles.push({
    x: Math.random() * window.innerWidth,
    y: Math.random() * window.innerHeight,
    vx: (Math.random() - .5) * .3,
    vy: (Math.random() - .5) * .3,
    r: Math.random() * 2 + .5,
    a: Math.random() * .3 + .1
  });
}

function drawParticles() {
  pCtx.clearRect(0, 0, particleCvs.width, particleCvs.height);
  const ps = S.particles;
  for (let i = 0; i < ps.length; i++) {
    const p = ps[i];
    p.x += p.vx; p.y += p.vy;
    if (p.x < 0) p.x = particleCvs.width;
    if (p.x > particleCvs.width) p.x = 0;
    if (p.y < 0) p.y = particleCvs.height;
    if (p.y > particleCvs.height) p.y = 0;
    pCtx.beginPath();
    pCtx.arc(p.x, p.y, p.r, 0, 6.28);
    pCtx.fillStyle = `rgba(68,136,255,${p.a})`;
    pCtx.fill();
    // connections
    for (let j = i + 1; j < ps.length; j++) {
      const dx = ps[j].x - p.x, dy = ps[j].y - p.y;
      const d = dx*dx + dy*dy;
      if (d < 12000) {
        pCtx.beginPath();
        pCtx.moveTo(p.x, p.y);
        pCtx.lineTo(ps[j].x, ps[j].y);
        pCtx.strokeStyle = `rgba(68,136,255,${.08 * (1 - d/12000)})`;
        pCtx.stroke();
      }
    }
  }
  requestAnimationFrame(drawParticles);
}
drawParticles();

/* ── Scroll reveal ─────────────────────────────────── */
const observer = new IntersectionObserver(entries => {
  entries.forEach(e => { if (e.isIntersecting) e.target.classList.add('show'); });
}, { threshold: .15 });
document.addEventListener('DOMContentLoaded', () => {
  $$('.reveal').forEach(el => observer.observe(el));
});

/* ── Ripple CSS ────────────────────────────────────── */
const rippleStyle = document.createElement('style');
rippleStyle.textContent = '@keyframes ripple-anim{to{transform:translate(-50%,-50%) scale(3);opacity:0}}';
document.head.appendChild(rippleStyle);

/* ── Init ──────────────────────────────────────────── */
document.addEventListener('DOMContentLoaded', () => {
  wsConnect();
  // prevent zoom on double tap
  document.addEventListener('dblclick', e => e.preventDefault());
  // E-STOP button
  $('.estop-btn').addEventListener('touchstart', e => { e.preventDefault(); sendEstop(); });
  $('.estop-btn').addEventListener('mousedown', sendEstop);
  // Speed slider
  $('#speed-slider').addEventListener('input', e => sendSpeed(e.target.value));
  // step size buttons
  $$('.step-opt').forEach(b => b.addEventListener('click', () => setStepSize(parseFloat(b.dataset.sz))));
  setStepSize(1);
  // Telemetry request (after short delay for WS setup)
  setTimeout(() => wsSend('TLM 25'), 500);
});

/* prevent pull-to-refresh */
document.body.addEventListener('touchmove', e => {
  if (e.touches.length > 1) e.preventDefault();
}, { passive: false });
