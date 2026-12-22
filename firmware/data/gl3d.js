'use strict';
/* Lightweight WebGL 3D robot renderer — fits ESP32 flash
   Loads robot.mesh binary, renders 4-part articulated arm */

const GL3D = (() => {
  let gl, canvas, program;
  let meshParts = [], jointPos = [];
  let camRot = [0.3, -0.5], camDist = 600, camTarget = [0, 200, 0];
  let dragging = false, lastTouch = null;
  let uMVP, uModel, uColor, uLightDir;
  let gridVBO, gridCount = 0;
  const DEG = Math.PI / 180;

  // Robot dimensions (mm)
  const H1 = 162.8, L2 = 248.2, L3 = 333.5, LAT = 40.9;

  /* ── Shaders ──────────────────────────────────────── */
  const VS = `
    attribute vec3 aPos;
    attribute vec3 aNorm;
    uniform mat4 uMVP;
    uniform mat4 uModel;
    varying vec3 vNorm;
    varying vec3 vPos;
    void main(){
      vec4 wp = uModel * vec4(aPos, 1.0);
      vPos = wp.xyz;
      vNorm = mat3(uModel) * aNorm;
      gl_Position = uMVP * vec4(aPos, 1.0);
    }`;
  const FS = `
    precision mediump float;
    varying vec3 vNorm;
    varying vec3 vPos;
    uniform vec3 uColor;
    uniform vec3 uLightDir;
    void main(){
      vec3 n = normalize(vNorm);
      float diff = max(dot(n, uLightDir), 0.0);
      float amb = 0.25;
      vec3 col = uColor * (amb + diff * 0.75);
      // rim
      vec3 viewDir = normalize(-vPos);
      float rim = 1.0 - max(dot(viewDir, n), 0.0);
      col += vec3(0.15, 0.25, 0.4) * pow(rim, 3.0);
      gl_FragColor = vec4(col, 1.0);
    }`;

  /* ── Matrix math (column-major) ───────────────────── */
  function mat4() { const m = new Float32Array(16); m[0]=m[5]=m[10]=m[15]=1; return m; }

  function multiply(a, b) {
    const r = new Float32Array(16);
    for (let i = 0; i < 4; i++)
      for (let j = 0; j < 4; j++) {
        let s = 0;
        for (let k = 0; k < 4; k++) s += a[i+k*4] * b[k+j*4];
        r[i+j*4] = s;
      }
    return r;
  }

  function perspective(fov, aspect, near, far) {
    const f = 1 / Math.tan(fov / 2), nf = 1 / (near - far);
    const m = new Float32Array(16);
    m[0] = f / aspect; m[5] = f; m[10] = (far + near) * nf;
    m[11] = -1; m[14] = 2 * far * near * nf;
    return m;
  }

  function lookAt(eye, center, up) {
    const zx = eye[0]-center[0], zy = eye[1]-center[1], zz = eye[2]-center[2];
    let len = 1/Math.sqrt(zx*zx+zy*zy+zz*zz);
    const fz = [zx*len, zy*len, zz*len];
    const sx = up[1]*fz[2]-up[2]*fz[1], sy = up[2]*fz[0]-up[0]*fz[2], sz = up[0]*fz[1]-up[1]*fz[0];
    len = 1/Math.sqrt(sx*sx+sy*sy+sz*sz);
    const s = [sx*len, sy*len, sz*len];
    const u = [s[1]*fz[2]-s[2]*fz[1], s[2]*fz[0]-s[0]*fz[2], s[0]*fz[1]-s[1]*fz[0]];
    const m = mat4();
    m[0]=s[0];m[1]=u[0];m[2]=fz[0];
    m[4]=s[1];m[5]=u[1];m[6]=fz[1];
    m[8]=s[2];m[9]=u[2];m[10]=fz[2];
    m[12]=-(s[0]*eye[0]+s[1]*eye[1]+s[2]*eye[2]);
    m[13]=-(u[0]*eye[0]+u[1]*eye[1]+u[2]*eye[2]);
    m[14]=-(fz[0]*eye[0]+fz[1]*eye[1]+fz[2]*eye[2]);
    return m;
  }

  function rotateY(m, a) {
    const c=Math.cos(a),s=Math.sin(a),r=mat4();
    r[0]=c;r[2]=-s;r[8]=s;r[10]=c;
    return multiply(m, r);
  }
  function rotateX(m, a) {
    const c=Math.cos(a),s=Math.sin(a),r=mat4();
    r[5]=c;r[6]=s;r[9]=-s;r[10]=c;
    return multiply(m, r);
  }
  function rotateZ(m, a) {
    const c=Math.cos(a),s=Math.sin(a),r=mat4();
    r[0]=c;r[1]=s;r[4]=-s;r[5]=c;
    return multiply(m, r);
  }
  function translate(m, x, y, z) {
    const t=mat4();t[12]=x;t[13]=y;t[14]=z;
    return multiply(m, t);
  }

  /* ── Compile shader ───────────────────────────────── */
  function compileShader(src, type) {
    const s = gl.createShader(type);
    gl.shaderSource(s, src);
    gl.compileShader(s);
    return s;
  }

  /* ── Load mesh binary ─────────────────────────────── */
  async function loadMesh() {
    try {
      const resp = await fetch('/robot.mesh');
      const buf = await resp.arrayBuffer();
      const dv = new DataView(buf);
      let off = 0;
      // magic "RMSH"
      off += 4;
      const nParts = dv.getUint16(off, true); off += 2;
      // joint positions (3 joints × 3 floats)
      for (let i = 0; i < 3; i++) {
        jointPos.push([
          dv.getFloat32(off, true), dv.getFloat32(off+4, true), dv.getFloat32(off+8, true)
        ]);
        off += 12;
      }
      // parts
      for (let p = 0; p < nParts; p++) {
        const nv = dv.getUint16(off, true); off += 2;
        const nf = dv.getUint16(off, true); off += 2;
        // vertices (int16 × 3)
        const verts = new Float32Array(nv * 3);
        for (let i = 0; i < nv * 3; i++) {
          verts[i] = dv.getInt16(off, true); off += 2;
        }
        // normals (int8 × 3)
        const norms = new Float32Array(nv * 3);
        for (let i = 0; i < nv * 3; i++) {
          norms[i] = dv.getInt8(off) / 127.0; off += 1;
        }
        // faces (uint16 × 3)
        const indices = new Uint16Array(nf * 3);
        for (let i = 0; i < nf * 3; i++) {
          indices[i] = dv.getUint16(off, true); off += 2;
        }
        // create buffers
        const vbo = gl.createBuffer();
        gl.bindBuffer(gl.ARRAY_BUFFER, vbo);
        gl.bufferData(gl.ARRAY_BUFFER, verts, gl.STATIC_DRAW);
        const nbo = gl.createBuffer();
        gl.bindBuffer(gl.ARRAY_BUFFER, nbo);
        gl.bufferData(gl.ARRAY_BUFFER, norms, gl.STATIC_DRAW);
        const ibo = gl.createBuffer();
        gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, ibo);
        gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, indices, gl.STATIC_DRAW);
        meshParts.push({ vbo, nbo, ibo, count: nf * 3 });
      }
    } catch (e) {
      console.warn('Mesh yüklenemedi, basit model kullanılıyor');
      buildFallback();
    }
  }

  /* ── Fallback: simple cylinders ───────────────────── */
  function buildFallback() {
    jointPos = [[0, H1, 0], [0, H1, 0], [0, H1 + L2, 0]];
    const cyl = makeCylinder(20, 50, 12);
    for (let i = 0; i < 4; i++) meshParts.push(cyl);
  }

  function makeCylinder(radius, height, seg) {
    const verts = [], norms = [], faces = [];
    for (let i = 0; i <= seg; i++) {
      const a = (i / seg) * Math.PI * 2;
      const nx = Math.cos(a), nz = Math.sin(a);
      verts.push(nx*radius, 0, nz*radius);
      norms.push(nx, 0, nz);
      verts.push(nx*radius, height, nz*radius);
      norms.push(nx, 0, nz);
    }
    for (let i = 0; i < seg; i++) {
      const a = i*2, b = a+1, c = a+2, d = a+3;
      faces.push(a,b,c, b,d,c);
    }
    const vbo = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, vbo);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(verts), gl.STATIC_DRAW);
    const nbo = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, nbo);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(norms), gl.STATIC_DRAW);
    const ibo = gl.createBuffer();
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, ibo);
    gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, new Uint16Array(faces), gl.STATIC_DRAW);
    return { vbo, nbo, ibo, count: faces.length };
  }

  /* ── Grid ─────────────────────────────────────────── */
  function buildGrid() {
    const lines = [];
    const size = 400, step = 50;
    for (let i = -size; i <= size; i += step) {
      lines.push(i, 0, -size, i, 0, size);
      lines.push(-size, 0, i, size, 0, i);
    }
    gridCount = lines.length / 3;
    gridVBO = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, gridVBO);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(lines), gl.STATIC_DRAW);
  }

  /* ── Draw part ────────────────────────────────────── */
  function drawPart(part, modelMat, color) {
    gl.uniformMatrix4fv(uModel, false, modelMat);
    gl.uniform3fv(uColor, color);
    gl.bindBuffer(gl.ARRAY_BUFFER, part.vbo);
    gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 0, 0);
    gl.bindBuffer(gl.ARRAY_BUFFER, part.nbo);
    gl.vertexAttribPointer(1, 3, gl.FLOAT, false, 0, 0);
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, part.ibo);
    gl.drawElements(gl.TRIANGLES, part.count, gl.UNSIGNED_SHORT, 0);
  }

  /* ── Render frame ─────────────────────────────────── */
  let jointAngles = [0, 0, 0, 0]; // j1, j2, j3, j4

  function render() {
    requestAnimationFrame(render);
    if (!gl || meshParts.length === 0) return;

    gl.viewport(0, 0, canvas.width, canvas.height);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    gl.useProgram(program);

    const aspect = canvas.width / canvas.height;
    const proj = perspective(45 * DEG, aspect, 1, 2000);
    const eyeX = camDist * Math.sin(camRot[1]) * Math.cos(camRot[0]);
    const eyeY = camDist * Math.sin(camRot[0]) + camTarget[1];
    const eyeZ = camDist * Math.cos(camRot[1]) * Math.cos(camRot[0]);
    const view = lookAt([eyeX, eyeY, eyeZ], camTarget, [0, 1, 0]);
    const vp = multiply(proj, view);

    gl.uniform3fv(uLightDir, normalize([0.4, 0.8, 0.5]));

    // Grid
    const gridModel = mat4();
    const gridMVP = multiply(vp, gridModel);
    gl.uniformMatrix4fv(uMVP, false, gridMVP);
    gl.uniformMatrix4fv(uModel, false, gridModel);
    gl.uniform3fv(uColor, [0.15, 0.15, 0.25]);
    gl.bindBuffer(gl.ARRAY_BUFFER, gridVBO);
    gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 0, 0);
    gl.disableVertexAttribArray(1);
    gl.vertexAttrib3f(1, 0, 1, 0);
    gl.drawArrays(gl.LINES, 0, gridCount);
    gl.enableVertexAttribArray(1);

    const q1 = jointAngles[0] * DEG;
    const q2 = jointAngles[1] * DEG;
    const q3 = jointAngles[2] * DEG;
    const q4 = jointAngles[3] * DEG;

    const colors = [
      [0.25, 0.3, 0.4],  // base
      [0.3, 0.35, 0.5],  // link1
      [0.2, 0.4, 0.55],  // link2
      [0.15, 0.35, 0.5]  // link3
    ];

    // Part 0: Base (static)
    let m0 = mat4();
    let mvp0 = multiply(vp, m0);
    gl.uniformMatrix4fv(uMVP, false, mvp0);
    drawPart(meshParts[0], m0, colors[0]);

    // Part 1: Link1 — rotates around J1 (Y axis at base)
    let m1 = rotateY(mat4(), q1);
    gl.uniformMatrix4fv(uMVP, false, multiply(vp, m1));
    drawPart(meshParts[1 % meshParts.length], m1, colors[1]);

    // Part 2: Link2 — J1 rotation + translate to J2 + rotate J2 (X axis)
    let m2 = rotateY(mat4(), q1);
    m2 = translate(m2, 0, H1, 0);
    m2 = rotateX(m2, -q2);
    gl.uniformMatrix4fv(uMVP, false, multiply(vp, m2));
    drawPart(meshParts[2 % meshParts.length], m2, colors[2]);

    // Part 3: Link3 — J1 + translate J2 + J2 rot + translate L2 + J3 rot
    let m3 = rotateY(mat4(), q1);
    m3 = translate(m3, 0, H1, 0);
    m3 = rotateX(m3, -q2);
    m3 = translate(m3, 0, L2, 0);
    m3 = rotateX(m3, -q3);
    // J4 roll
    m3 = rotateZ(m3, q4);
    gl.uniformMatrix4fv(uMVP, false, multiply(vp, m3));
    drawPart(meshParts[3 % meshParts.length], m3, colors[3]);

    // TCP marker (small sphere effect)
    let tcpM = rotateY(mat4(), q1);
    tcpM = translate(tcpM, 0, H1, 0);
    tcpM = rotateX(tcpM, -q2);
    tcpM = translate(tcpM, 0, L2, 0);
    tcpM = rotateX(tcpM, -q3);
    tcpM = translate(tcpM, 0, L3, 0);
    // Draw a small point for TCP
    gl.uniformMatrix4fv(uMVP, false, multiply(vp, tcpM));
    gl.uniformMatrix4fv(uModel, false, tcpM);
    gl.uniform3fv(uColor, [0.3, 0.8, 1.0]);
  }

  function normalize(v) {
    const l = Math.sqrt(v[0]*v[0]+v[1]*v[1]+v[2]*v[2]);
    return [v[0]/l, v[1]/l, v[2]/l];
  }

  /* ── Camera interaction ───────────────────────────── */
  function setupInput() {
    canvas.addEventListener('touchstart', e => {
      if (e.touches.length === 1) {
        dragging = true;
        lastTouch = { x: e.touches[0].clientX, y: e.touches[0].clientY };
      }
    }, { passive: true });

    canvas.addEventListener('touchmove', e => {
      if (!dragging || e.touches.length !== 1) return;
      const dx = e.touches[0].clientX - lastTouch.x;
      const dy = e.touches[0].clientY - lastTouch.y;
      camRot[1] += dx * 0.005;
      camRot[0] = Math.max(-1.2, Math.min(1.2, camRot[0] + dy * 0.005));
      lastTouch = { x: e.touches[0].clientX, y: e.touches[0].clientY };
    }, { passive: true });

    canvas.addEventListener('touchend', () => { dragging = false; });

    // pinch zoom
    let lastPinchDist = 0;
    canvas.addEventListener('touchstart', e => {
      if (e.touches.length === 2) {
        const dx = e.touches[0].clientX - e.touches[1].clientX;
        const dy = e.touches[0].clientY - e.touches[1].clientY;
        lastPinchDist = Math.sqrt(dx*dx + dy*dy);
      }
    }, { passive: true });

    canvas.addEventListener('touchmove', e => {
      if (e.touches.length === 2) {
        const dx = e.touches[0].clientX - e.touches[1].clientX;
        const dy = e.touches[0].clientY - e.touches[1].clientY;
        const dist = Math.sqrt(dx*dx + dy*dy);
        camDist *= lastPinchDist / dist;
        camDist = Math.max(200, Math.min(1500, camDist));
        lastPinchDist = dist;
      }
    }, { passive: true });

    // mouse fallback
    canvas.addEventListener('mousedown', e => { dragging = true; lastTouch = {x:e.clientX,y:e.clientY}; });
    canvas.addEventListener('mousemove', e => {
      if (!dragging) return;
      camRot[1] += (e.clientX - lastTouch.x) * 0.005;
      camRot[0] = Math.max(-1.2, Math.min(1.2, camRot[0] + (e.clientY - lastTouch.y) * 0.005));
      lastTouch = {x:e.clientX, y:e.clientY};
    });
    canvas.addEventListener('mouseup', () => { dragging = false; });
    canvas.addEventListener('wheel', e => {
      camDist = Math.max(200, Math.min(1500, camDist + e.deltaY * 0.5));
      e.preventDefault();
    }, { passive: false });
  }

  /* ── Init ─────────────────────────────────────────── */
  async function init(canvasEl) {
    canvas = canvasEl;
    gl = canvas.getContext('webgl', { antialias: true, alpha: false });
    if (!gl) { console.error('WebGL yok'); return; }

    function resize() {
      const dpr = 1; // keep 1 for performance
      canvas.width = canvas.clientWidth * dpr;
      canvas.height = canvas.clientHeight * dpr;
    }
    resize();
    new ResizeObserver(resize).observe(canvas);

    gl.enable(gl.DEPTH_TEST);
    gl.enable(gl.CULL_FACE);
    gl.clearColor(0.03, 0.03, 0.06, 1);

    const vs = compileShader(VS, gl.VERTEX_SHADER);
    const fs = compileShader(FS, gl.FRAGMENT_SHADER);
    program = gl.createProgram();
    gl.attachShader(program, vs);
    gl.attachShader(program, fs);
    gl.bindAttribLocation(program, 0, 'aPos');
    gl.bindAttribLocation(program, 1, 'aNorm');
    gl.linkProgram(program);
    gl.useProgram(program);
    gl.enableVertexAttribArray(0);
    gl.enableVertexAttribArray(1);

    uMVP = gl.getUniformLocation(program, 'uMVP');
    uModel = gl.getUniformLocation(program, 'uModel');
    uColor = gl.getUniformLocation(program, 'uColor');
    uLightDir = gl.getUniformLocation(program, 'uLightDir');

    buildGrid();
    await loadMesh();
    setupInput();
    render();
  }

  /* ── Public API ───────────────────────────────────── */
  return {
    init,
    update(j1, j2, j3, j4) {
      jointAngles = [j1||0, j2||0, j3||0, j4||0];
    }
  };
})();

/* Global hook for app.js */
window.updateRobot3D = (j1, j2, j3, j4) => GL3D.update(j1, j2, j3, j4);
