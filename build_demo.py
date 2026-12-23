#!/usr/bin/env python3
"""Build self-contained demo HTML for the robot arm 3D digital twin artifact.

Embeds robot.mesh as base64 and modifies gl3d.js to load from it.
Output: /tmp/robot_demo.html (single file, ~350 KB)
"""
import base64, os, textwrap

REPO = '/home/user/6-Eksen-Robot-Kol'

# --- Read and encode mesh ---
mesh_data = open(os.path.join(REPO, 'firmware/data/robot.mesh'), 'rb').read()
mesh_b64 = base64.b64encode(mesh_data).decode()

# --- Read and patch gl3d.js ---
gl3d_js = open(os.path.join(REPO, 'firmware/data/gl3d.js')).read()
gl3d_js = gl3d_js.replace(
    "const resp = await fetch('/robot.mesh');\n      const buf = await resp.arrayBuffer();",
    "const b64 = document.getElementById('mesh-data').textContent;\n"
    "      const raw = atob(b64);\n"
    "      const buf = new ArrayBuffer(raw.length);\n"
    "      const u8 = new Uint8Array(buf);\n"
    "      for (let i = 0; i < raw.length; i++) u8[i] = raw.charCodeAt(i);"
)

# --- CSS ---
css = r"""
*,*::before,*::after{margin:0;padding:0;box-sizing:border-box}
:root{
  --bg:#0a0a0f;--card:#141420;--border:#1e1e30;
  --text:#e0e0e8;--dim:#888898;
  --accent:#4488cc;--danger:#cc3333;--success:#33aa66;--warn:#cc8833;
}
html,body{height:100%;background:var(--bg);color:var(--text);
  font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;overflow:hidden}
.app{display:flex;flex-direction:column;height:100%}
.topbar{display:flex;align-items:center;gap:12px;padding:8px 16px;
  background:#0d0d14;border-bottom:1px solid var(--border);flex-shrink:0;min-height:48px}
.brand{font-weight:700;font-size:15px;color:var(--accent);letter-spacing:.5px;white-space:nowrap}
.brand span{color:var(--dim);font-weight:400;font-size:12px;margin-left:6px}
.pill{display:inline-flex;align-items:center;gap:5px;padding:3px 10px;border-radius:12px;
  font-size:11px;font-weight:600;text-transform:uppercase;letter-spacing:.5px}
.pill.sim{background:#3344aa30;color:#6688dd;border:1px solid #3344aa50}
.pill.ok{background:#33aa6630;color:#33aa66;border:1px solid #33aa6650}
.speed-bar{display:flex;align-items:center;gap:6px;margin-left:auto}
.speed-bar label{font-size:11px;color:var(--dim)}
.speed-bar input[type=range]{width:100px;accent-color:var(--accent)}
.speed-val{font-size:12px;font-weight:600;min-width:32px}
.btn-estop{background:var(--danger);color:#fff;border:none;padding:6px 16px;border-radius:6px;
  font-weight:700;font-size:13px;cursor:pointer;letter-spacing:.5px;text-transform:uppercase}
.btn-estop:hover{filter:brightness(1.2)}
.btn-estop:active{transform:scale(.97)}
.main{display:flex;flex:1;min-height:0}
.p3d{flex:2;position:relative;min-width:0}
.p3d canvas{width:100%;height:100%;display:block}
.vctrl{position:absolute;bottom:12px;left:12px;display:flex;gap:4px}
.vbtn{background:#14142080;border:1px solid var(--border);color:var(--dim);
  padding:4px 10px;border-radius:4px;font-size:11px;cursor:pointer;backdrop-filter:blur(4px)}
.vbtn:hover,.vbtn.active{color:var(--text);border-color:var(--accent);background:#14142090}
.sim-badge{position:absolute;top:12px;left:50%;transform:translateX(-50%);
  background:#3344aa30;border:1px solid #3344aa50;color:#6688dd;
  padding:4px 14px;border-radius:12px;font-size:11px;font-weight:600;
  letter-spacing:.5px;backdrop-filter:blur(4px)}
.jov{position:absolute;top:12px;right:12px;background:#14142090;
  border:1px solid var(--border);border-radius:8px;padding:10px 14px;backdrop-filter:blur(8px)}
.jrow{display:flex;align-items:center;gap:8px;margin-bottom:4px}
.jrow:last-child{margin-bottom:0}
.jlbl{font-size:11px;color:var(--dim);width:20px}
.jval{font-size:12px;font-weight:600;font-variant-numeric:tabular-nums;min-width:48px;text-align:right}
.jbar{width:60px;height:4px;background:#1e1e30;border-radius:2px;overflow:hidden}
.jfill{height:100%;border-radius:2px;transition:width .15s}
.sidebar{width:280px;flex-shrink:0;border-left:1px solid var(--border);
  display:flex;flex-direction:column;overflow-y:auto;background:var(--bg)}
.card{background:var(--card);border:1px solid var(--border);border-radius:8px;margin:8px;padding:12px}
.card h3{font-size:12px;color:var(--dim);text-transform:uppercase;letter-spacing:.8px;margin-bottom:10px}
.jg{display:grid;grid-template-columns:1fr 1fr;gap:6px}
.jb{background:#1a1a2a;border:1px solid var(--border);color:var(--text);
  padding:10px 6px;border-radius:6px;font-size:12px;cursor:pointer;text-align:center;transition:all .15s}
.jb:hover{border-color:var(--accent);background:#1e1e30}
.jb:active,.jb.on{background:var(--accent);color:#fff;transform:scale(.96)}
.jb .ar{font-size:16px;display:block;margin-bottom:2px}
.gr{display:flex;gap:6px}
.gb{flex:1;background:#1a1a2a;border:1px solid var(--border);color:var(--text);
  padding:8px;border-radius:6px;font-size:11px;cursor:pointer;text-align:center;transition:all .15s}
.gb:hover{border-color:var(--accent)}
.gb:active{background:var(--accent);color:#fff}
.gb.on{background:var(--success);color:#fff;border-color:var(--success)}
.tr{display:flex;justify-content:space-between;padding:3px 0;font-size:12px}
.tr .l{color:var(--dim)}.tr .v{font-weight:600;font-variant-numeric:tabular-nums}
.sbar{display:flex;align-items:center;gap:12px;padding:4px 16px;
  background:#0d0d14;border-top:1px solid var(--border);font-size:11px;color:var(--dim);flex-shrink:0}
.dot{width:6px;height:6px;border-radius:50%;background:var(--success);animation:pulse 2s infinite}
@keyframes pulse{0%,100%{opacity:1}50%{opacity:.4}}
@media(max-width:700px){
  .main{flex-direction:column}
  .sidebar{width:100%;border-left:none;border-top:1px solid var(--border);max-height:40vh}
  .brand span{display:none}
}
"""

# --- Simulation JS ---
sim_js = r"""
(function(){
  const canvas = document.getElementById('robot3d');
  GL3D.init(canvas);
  const joints = [0,0,0,0];
  const jogActive = {};
  const limits = [[-170,170],[-90,90],[-135,135],[-90,90]];

  // Jog
  document.querySelectorAll('.jb').forEach(btn => {
    const j = parseInt(btn.dataset.j), d = parseInt(btn.dataset.d);
    if (isNaN(j)) return;
    const start = () => { jogActive[j] = d; btn.classList.add('on'); };
    const stop = () => { delete jogActive[j]; btn.classList.remove('on'); };
    btn.addEventListener('mousedown', start);
    btn.addEventListener('mouseup', stop);
    btn.addEventListener('mouseleave', stop);
    btn.addEventListener('touchstart', e => { e.preventDefault(); start(); });
    btn.addEventListener('touchend', e => { e.preventDefault(); stop(); });
  });

  // Speed
  const spd = document.getElementById('speed');
  const spdV = document.getElementById('speed-val');
  spd.addEventListener('input', () => {
    spdV.textContent = '%' + spd.value;
    spdV.style.color = parseInt(spd.value) > 50 ? 'var(--warn)' : '';
  });

  // E-STOP
  let estopped = false;
  document.getElementById('estop').addEventListener('click', () => {
    estopped = !estopped;
    const b = document.getElementById('estop');
    if (estopped) { b.textContent = 'CLEAR'; b.style.background = '#cc8833'; for (const k in jogActive) delete jogActive[k]; }
    else { b.textContent = 'E-STOP'; b.style.background = ''; }
  });

  // Gripper
  document.querySelectorAll('.gb').forEach(btn => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('.gb').forEach(b => b.classList.remove('on'));
      btn.classList.add('on');
      const st = btn.dataset.g;
      document.getElementById('t-grip').textContent =
        st === 'open' ? 'Açık' : st === 'hold' ? 'Tutuyor' : st === 'close' ? 'Kapalı' : 'Serbest';
    });
  });

  // Views
  document.querySelectorAll('.vbtn').forEach(btn => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('.vbtn').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
    });
  });

  // FK
  function fk(q1d, q2d, q3d) {
    const H1=162.8, L2=248.2, L3=333.5, LAT=40.9;
    const q1=q1d*Math.PI/180, q2=q2d*Math.PI/180, q3=q3d*Math.PI/180;
    const r = L2*Math.sin(q2) + L3*Math.sin(q2+q3);
    const z = H1 + L2*Math.cos(q2) + L3*Math.cos(q2+q3);
    const x = r*Math.sin(q1) - LAT*Math.cos(q1);
    const y = r*Math.cos(q1) + LAT*Math.sin(q1);
    return [x, z, y];
  }

  // Joint overlay
  const colors = ['#4488cc','#44aa88','#cc8844','#aa44cc'];
  const names = ['J1','J2','J3','J4'];
  function updateOv() {
    const ov = document.getElementById('jov');
    let h = '';
    for (let i = 0; i < 4; i++) {
      const pct = (joints[i] - limits[i][0]) / (limits[i][1] - limits[i][0]) * 100;
      h += '<div class="jrow"><span class="jlbl">' + names[i] + '</span>' +
        '<span class="jval">' + joints[i].toFixed(1) + '\u00b0</span>' +
        '<div class="jbar"><div class="jfill" style="width:' + pct.toFixed(1) + '%;background:' + colors[i] + '"></div></div></div>';
    }
    ov.innerHTML = h;
  }

  // Auto demo animation (sine waves when not jogging)
  let autoDemo = true;
  let autoT = 0;
  for (const ev of ['mousedown','touchstart']) {
    document.addEventListener(ev, () => { autoDemo = false; }, {once: true});
  }

  let last = performance.now();
  function loop() {
    requestAnimationFrame(loop);
    const now = performance.now();
    const dt = (now - last) / 1000;
    last = now;
    if (estopped) { GL3D.update(joints[0],joints[1],joints[2],joints[3]); updateOv(); return; }

    const hasJog = Object.keys(jogActive).length > 0;
    if (hasJog) autoDemo = false;

    if (autoDemo) {
      autoT += dt;
      joints[0] = 45 * Math.sin(autoT * 0.4);
      joints[1] = 30 + 25 * Math.sin(autoT * 0.5);
      joints[2] = -40 + 30 * Math.sin(autoT * 0.65);
      joints[3] = 35 * Math.sin(autoT * 0.8);
    } else {
      const speed = parseInt(spd.value) / 100;
      for (const [j, d] of Object.entries(jogActive)) {
        const rate = j == 0 || j == 3 ? 60 : 30;
        joints[j] = Math.max(limits[j][0], Math.min(limits[j][1], joints[j] + d * rate * speed * dt));
      }
    }

    GL3D.update(joints[0], joints[1], joints[2], joints[3]);

    // Ghost preview: show target 0.8s ahead in auto, or static offset when jogging
    if (autoDemo) {
      const gt = autoT + 0.8;
      GL3D.setGhost(45*Math.sin(gt*0.4), 30+25*Math.sin(gt*0.5), -40+30*Math.sin(gt*0.65), 35*Math.sin(gt*0.8));
    } else if (hasJog) {
      GL3D.setGhost(null);
    }

    document.getElementById('t-j1').textContent = joints[0].toFixed(1) + '\u00b0';
    document.getElementById('t-j2').textContent = joints[1].toFixed(1) + '\u00b0';
    document.getElementById('t-j3').textContent = joints[2].toFixed(1) + '\u00b0';
    document.getElementById('t-j4').textContent = joints[3].toFixed(1) + '\u00b0';
    const tcp = fk(joints[0], joints[1], joints[2]);
    document.getElementById('t-x').textContent = tcp[0].toFixed(1) + ' mm';
    document.getElementById('t-y').textContent = tcp[1].toFixed(1) + ' mm';
    document.getElementById('t-z').textContent = tcp[2].toFixed(1) + ' mm';
    updateOv();
  }
  updateOv();
  loop();
})();
"""

# --- HTML template ---
html = f'''<!DOCTYPE html>
<html lang="tr">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Robot Kol Web Kontrol Demo</title>
<style>{css}</style>
</head>
<body>
<script id="mesh-data" type="text/plain">{mesh_b64}</script>
<div class="app">
  <div class="topbar">
    <div class="brand">Robot Kol <span>v1.15.2</span></div>
    <div class="pill sim">Simülasyon</div>
    <div class="pill ok">Hazır</div>
    <div class="speed-bar">
      <label>Hız</label>
      <input type="range" id="speed" min="10" max="100" value="25">
      <span class="speed-val" id="speed-val">%25</span>
    </div>
    <button class="btn-estop" id="estop">E-STOP</button>
  </div>
  <div class="main">
    <div class="p3d">
      <canvas id="robot3d"></canvas>
      <div class="sim-badge">SİMÜLASYON · komutlar robota gitmiyor</div>
      <div class="jov" id="jov"></div>
      <div class="vctrl">
        <button class="vbtn active" data-view="3d">3B</button>
        <button class="vbtn" data-view="front">Ön</button>
        <button class="vbtn" data-view="side">Yan</button>
        <button class="vbtn" data-view="top">Üst</button>
      </div>
    </div>
    <div class="sidebar">
      <div class="card">
        <h3>Eklem Jog</h3>
        <div class="jg">
          <button class="jb" data-j="0" data-d="1"><span class="ar">\u21ba</span>J1+</button>
          <button class="jb" data-j="0" data-d="-1"><span class="ar">\u21bb</span>J1\u2212</button>
          <button class="jb" data-j="1" data-d="1"><span class="ar">\u2191</span>J2+</button>
          <button class="jb" data-j="1" data-d="-1"><span class="ar">\u2193</span>J2\u2212</button>
          <button class="jb" data-j="2" data-d="1"><span class="ar">\u2191</span>J3+</button>
          <button class="jb" data-j="2" data-d="-1"><span class="ar">\u2193</span>J3\u2212</button>
          <button class="jb" data-j="3" data-d="1"><span class="ar">\u21ba</span>J4+</button>
          <button class="jb" data-j="3" data-d="-1"><span class="ar">\u21bb</span>J4\u2212</button>
        </div>
      </div>
      <div class="card">
        <h3>Gripper</h3>
        <div class="gr">
          <button class="gb" data-g="open">Aç</button>
          <button class="gb" data-g="hold">Tut</button>
          <button class="gb" data-g="close">Kapat</button>
          <button class="gb" data-g="release">Bırak</button>
        </div>
      </div>
      <div class="card">
        <h3>Durum</h3>
        <div class="tr"><span class="l">Mod</span><span class="v">Manuel</span></div>
        <div class="tr"><span class="l">J1</span><span class="v" id="t-j1">0.0\u00b0</span></div>
        <div class="tr"><span class="l">J2</span><span class="v" id="t-j2">0.0\u00b0</span></div>
        <div class="tr"><span class="l">J3</span><span class="v" id="t-j3">0.0\u00b0</span></div>
        <div class="tr"><span class="l">J4</span><span class="v" id="t-j4">0.0\u00b0</span></div>
        <div class="tr"><span class="l">TCP X</span><span class="v" id="t-x">0.0 mm</span></div>
        <div class="tr"><span class="l">TCP Y</span><span class="v" id="t-y">496.3 mm</span></div>
        <div class="tr"><span class="l">TCP Z</span><span class="v" id="t-z">40.9 mm</span></div>
        <div class="tr"><span class="l">Gripper</span><span class="v" id="t-grip">Serbest</span></div>
      </div>
      <div class="card">
        <h3>Program</h3>
        <div style="color:var(--dim);font-size:12px;text-align:center;padding:16px 0;">
          Demo modunda program çalışmaz<br>
          <span style="font-size:11px;opacity:.6">ESP32 Wi-Fi ile bağlanınca aktif</span>
        </div>
      </div>
    </div>
  </div>
  <div class="sbar">
    <span class="dot"></span>
    <span>Simülasyon aktif \u00b7 40 Hz</span>
    <span style="margin-left:auto">Robot Kol Web Kontrol v1.15.2</span>
  </div>
</div>

<script>
{gl3d_js}
</script>
<script>
{sim_js}
</script>
</body>
</html>'''

out = '/tmp/robot_demo.html'
with open(out, 'w') as f:
    f.write(html)

print(f'Demo: {out} ({os.path.getsize(out):,} bytes)')
