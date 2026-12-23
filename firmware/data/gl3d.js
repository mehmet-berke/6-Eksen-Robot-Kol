'use strict';
/* WebGL 3D robot renderer — Phong shading, per-vertex material colors
   Matches desktop HMI quality. Loads robot.mesh (RMS2 format). */

const GL3D = (() => {
  let gl, canvas, program;
  let meshParts = [], jointPos = [];
  let camRot = [0.31, -0.96], camDist = 520, camTarget = [0, 200, 0];
  let dragging = false, lastTouch = null;
  let uMVP, uModel, uLightDir;
  let gridVBO, gridCount = 0;
  let envelopeVBO, envelopeCount = 0;
  let axesVBO;
  let ghostTarget = null; // {j1,j2,j3,j4} or null
  const DEG = Math.PI / 180;

  const H1 = 162.8, L2 = 248.2, L3 = 333.5, LAT = 40.9;

  // Desktop-matching material palette: [body, joint, motor] per part
  const C_JOINT = [0.32, 0.56, 0.80];
  const C_MOTOR = [0.21, 0.22, 0.25];
  const PALETTE = [
    [[0.25, 0.28, 0.32], C_JOINT, C_MOTOR], // base
    [[0.78, 0.81, 0.85], C_JOINT, C_MOTOR], // link1
    [[0.70, 0.74, 0.79], C_JOINT, C_MOTOR], // link2
    [[0.70, 0.74, 0.79], C_JOINT, C_MOTOR], // link3
  ];

  /* ── Shaders (Phong, two-sided normals, per-vertex color) ── */
  const VS = `
    attribute vec3 aPos;
    attribute vec3 aNorm;
    attribute vec3 aCol;
    uniform mat4 uMVP;
    uniform mat4 uModel;
    varying vec3 vNorm;
    varying vec3 vPos;
    varying vec3 vCol;
    void main(){
      vec4 wp = uModel * vec4(aPos, 1.0);
      vPos = wp.xyz;
      vNorm = mat3(uModel) * aNorm;
      vCol = aCol;
      gl_Position = uMVP * vec4(aPos, 1.0);
    }`;
  const FS = `
    precision mediump float;
    varying vec3 vNorm;
    varying vec3 vPos;
    varying vec3 vCol;
    uniform vec3 uLightDir;
    uniform float uAlpha;
    void main(){
      vec3 n = normalize(vNorm);
      if(!gl_FrontFacing) n = -n;
      float diff = max(dot(n, uLightDir), 0.0);
      vec3 col = vCol * (0.38 + diff * 0.62);
      vec3 viewDir = normalize(-vPos);
      vec3 h = normalize(uLightDir + viewDir);
      float spec = pow(max(dot(n, h), 0.0), 24.0) * 0.25;
      col += vec3(spec);
      gl_FragColor = vec4(col, uAlpha);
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

  /* ── Load mesh binary (RMS2 format with materials) ── */
  async function loadMesh() {
    try {
      const resp = await fetch('/robot.mesh');
      const buf = await resp.arrayBuffer();
      const dv = new DataView(buf);
      let off = 0;
      // magic: 'RMSH' (v1) or 'RMS2' (v2 with materials)
      const magic = String.fromCharCode(dv.getUint8(0), dv.getUint8(1), dv.getUint8(2), dv.getUint8(3));
      const hasMaterials = (magic === 'RMS2');
      off += 4;
      const nParts = dv.getUint16(off, true); off += 2;
      // joint positions (3 joints × 3 floats)
      for (let i = 0; i < 3; i++) {
        jointPos.push([
          dv.getFloat32(off, true), dv.getFloat32(off+4, true), dv.getFloat32(off+8, true)
        ]);
        off += 12;
      }
      for (let p = 0; p < nParts; p++) {
        const nv = dv.getUint16(off, true); off += 2;
        const nf = dv.getUint16(off, true); off += 2;
        // vertices (int16 × 3)
        const rawVerts = new Int16Array(nv * 3);
        for (let i = 0; i < nv * 3; i++) { rawVerts[i] = dv.getInt16(off, true); off += 2; }
        // normals (int8 × 3)
        const rawNorms = new Int8Array(nv * 3);
        for (let i = 0; i < nv * 3; i++) { rawNorms[i] = dv.getInt8(off); off += 1; }
        // face indices (uint16 × 3)
        const indices = new Uint16Array(nf * 3);
        for (let i = 0; i < nf * 3; i++) { indices[i] = dv.getUint16(off, true); off += 2; }
        // materials (uint8 per face, only in RMS2)
        const mats = new Uint8Array(nf);
        if (hasMaterials) {
          for (let i = 0; i < nf; i++) { mats[i] = dv.getUint8(off); off += 1; }
        }
        // de-index: expand to flat arrays with per-vertex color from material
        const pal = PALETTE[p] || PALETTE[0];
        const count = nf * 3;
        const verts = new Float32Array(count * 3);
        const norms = new Float32Array(count * 3);
        const cols = new Float32Array(count * 3);
        for (let f = 0; f < nf; f++) {
          const col = pal[Math.min(mats[f], 2)];
          for (let v = 0; v < 3; v++) {
            const si = indices[f * 3 + v];
            const di = f * 3 + v;
            verts[di*3]   = rawVerts[si*3];
            verts[di*3+1] = rawVerts[si*3+1];
            verts[di*3+2] = rawVerts[si*3+2];
            norms[di*3]   = rawNorms[si*3] / 127.0;
            norms[di*3+1] = rawNorms[si*3+1] / 127.0;
            norms[di*3+2] = rawNorms[si*3+2] / 127.0;
            cols[di*3]   = col[0];
            cols[di*3+1] = col[1];
            cols[di*3+2] = col[2];
          }
        }
        const vbo = gl.createBuffer();
        gl.bindBuffer(gl.ARRAY_BUFFER, vbo);
        gl.bufferData(gl.ARRAY_BUFFER, verts, gl.STATIC_DRAW);
        const nbo = gl.createBuffer();
        gl.bindBuffer(gl.ARRAY_BUFFER, nbo);
        gl.bufferData(gl.ARRAY_BUFFER, norms, gl.STATIC_DRAW);
        const cbo = gl.createBuffer();
        gl.bindBuffer(gl.ARRAY_BUFFER, cbo);
        gl.bufferData(gl.ARRAY_BUFFER, cols, gl.STATIC_DRAW);
        meshParts.push({ vbo, nbo, cbo, count });
      }
    } catch (e) {
      console.warn('Mesh yüklenemedi, basit model kullanılıyor');
      buildFallback();
    }
  }

  /* ── Fallback: simple cylinders ───────────────────── */
  function buildFallback() {
    jointPos = [[0, H1, 0], [0, H1, 0], [0, H1 + L2, 0]];
    const cols = [[0.25,0.28,0.32],[0.78,0.81,0.85],[0.70,0.74,0.79],[0.70,0.74,0.79]];
    for (let i = 0; i < 4; i++) meshParts.push(makeCylinder(20, 50, 12, cols[i]));
  }

  function makeCylinder(radius, height, seg, col) {
    const verts = [], norms = [], colors = [];
    for (let i = 0; i < seg; i++) {
      const a0 = (i / seg) * Math.PI * 2, a1 = ((i+1) / seg) * Math.PI * 2;
      const pts = [
        [Math.cos(a0)*radius, 0, Math.sin(a0)*radius],
        [Math.cos(a0)*radius, height, Math.sin(a0)*radius],
        [Math.cos(a1)*radius, 0, Math.sin(a1)*radius],
        [Math.cos(a0)*radius, height, Math.sin(a0)*radius],
        [Math.cos(a1)*radius, height, Math.sin(a1)*radius],
        [Math.cos(a1)*radius, 0, Math.sin(a1)*radius],
      ];
      for (const p of pts) {
        verts.push(p[0], p[1], p[2]);
        const nx = p[0]/radius, nz = p[2]/radius;
        norms.push(nx, 0, nz);
        colors.push(col[0], col[1], col[2]);
      }
    }
    const vbo = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, vbo);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(verts), gl.STATIC_DRAW);
    const nbo = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, nbo);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(norms), gl.STATIC_DRAW);
    const cbo = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, cbo);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(colors), gl.STATIC_DRAW);
    return { vbo, nbo, cbo, count: verts.length / 3 };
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

  /* ── Work envelope arc ────────────────────────────── */
  function buildEnvelope() {
    const reach = L2 + L3; // max reach ~582 mm
    const pts = [];
    const seg = 64;
    for (let i = 0; i <= seg; i++) {
      const a = (i / seg) * Math.PI; // 0 to 180 degrees
      const y = H1 + reach * Math.cos(a);
      const z = reach * Math.sin(a);
      pts.push(0, y, z);
    }
    envelopeCount = pts.length / 3;
    envelopeVBO = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, envelopeVBO);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(pts), gl.STATIC_DRAW);
  }

  /* ── TCP axes triad ──────────────────────────────── */
  function buildAxes() {
    const L = 40;
    const lines = [
      0,0,0, L,0,0,  // X red
      0,0,0, 0,L,0,  // Y green
      0,0,0, 0,0,L,  // Z blue
    ];
    axesVBO = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, axesVBO);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(lines), gl.STATIC_DRAW);
  }

  /* ── FK: compute TCP transform ───────────────────── */
  function computeTCPMatrix(q1, q2, q3, q4) {
    let m = rotateY(mat4(), q1);
    m = translate(m, 0, H1, 0);
    m = rotateX(m, -q2);
    m = translate(m, 0, L2, 0);
    m = rotateX(m, -q3);
    m = rotateZ(m, q4);
    m = translate(m, 0, L3, 0);
    return m;
  }

  /* ── Draw part (de-indexed, drawArrays) ───────────── */
  function drawPart(part, modelMat) {
    gl.uniformMatrix4fv(uModel, false, modelMat);
    gl.bindBuffer(gl.ARRAY_BUFFER, part.vbo);
    gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 0, 0);
    gl.bindBuffer(gl.ARRAY_BUFFER, part.nbo);
    gl.vertexAttribPointer(1, 3, gl.FLOAT, false, 0, 0);
    gl.bindBuffer(gl.ARRAY_BUFFER, part.cbo);
    gl.vertexAttribPointer(2, 3, gl.FLOAT, false, 0, 0);
    gl.drawArrays(gl.TRIANGLES, 0, part.count);
  }

  /* ── Render frame ─────────────────────────────────── */
  let jointAngles = [0, 0, 0, 0];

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

    // Light from above-front-right for well-lit top surfaces
    gl.uniform3fv(uLightDir, normalize([0.3, 0.65, 0.5]));
    const uAlphaLoc = gl.getUniformLocation(program, 'uAlpha');
    gl.uniform1f(uAlphaLoc, 1.0);

    // Grid — disable color attrib, use constant
    const gridModel = mat4();
    gl.uniformMatrix4fv(uMVP, false, multiply(vp, gridModel));
    gl.uniformMatrix4fv(uModel, false, gridModel);
    gl.bindBuffer(gl.ARRAY_BUFFER, gridVBO);
    gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 0, 0);
    gl.disableVertexAttribArray(1);
    gl.disableVertexAttribArray(2);
    gl.vertexAttrib3f(1, 0, 1, 0);
    gl.vertexAttrib3f(2, 0.22, 0.22, 0.35);
    gl.drawArrays(gl.LINES, 0, gridCount);
    gl.enableVertexAttribArray(1);
    gl.enableVertexAttribArray(2);

    const q1 = jointAngles[0] * DEG;
    const q2 = jointAngles[1] * DEG;
    const q3 = jointAngles[2] * DEG;
    const q4 = jointAngles[3] * DEG;

    // Part 0: Base (static)
    let m0 = mat4();
    gl.uniformMatrix4fv(uMVP, false, multiply(vp, m0));
    drawPart(meshParts[0], m0);

    // Part 1: Link1 — J1 rotation
    let m1 = rotateY(mat4(), q1);
    gl.uniformMatrix4fv(uMVP, false, multiply(vp, m1));
    drawPart(meshParts[1 % meshParts.length], m1);

    // Part 2: Link2 — J1 + translate to J2 + J2 rotation
    let m2 = rotateY(mat4(), q1);
    m2 = translate(m2, 0, H1, 0);
    m2 = rotateX(m2, -q2);
    gl.uniformMatrix4fv(uMVP, false, multiply(vp, m2));
    drawPart(meshParts[2 % meshParts.length], m2);

    // Part 3: Link3 — J1 + J2 + translate L2 + J3 + J4 roll
    let m3 = rotateY(mat4(), q1);
    m3 = translate(m3, 0, H1, 0);
    m3 = rotateX(m3, -q2);
    m3 = translate(m3, 0, L2, 0);
    m3 = rotateX(m3, -q3);
    m3 = rotateZ(m3, q4);
    gl.uniformMatrix4fv(uMVP, false, multiply(vp, m3));
    drawPart(meshParts[3 % meshParts.length], m3);

    // ── Work envelope arc (blue, in J1 plane) ──
    if (envelopeVBO) {
      gl.enable(gl.BLEND);
      gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
      gl.uniform1f(uAlphaLoc, 0.18);
      const em = rotateY(mat4(), q1);
      gl.uniformMatrix4fv(uMVP, false, multiply(vp, em));
      gl.uniformMatrix4fv(uModel, false, em);
      gl.bindBuffer(gl.ARRAY_BUFFER, envelopeVBO);
      gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 0, 0);
      gl.disableVertexAttribArray(1);
      gl.disableVertexAttribArray(2);
      gl.vertexAttrib3f(1, 0, 0, 1);
      gl.vertexAttrib3f(2, 0.25, 0.50, 0.85);
      gl.lineWidth(2);
      gl.drawArrays(gl.LINE_STRIP, 0, envelopeCount);
      // filled envelope (draw as triangle fan from shoulder)
      const fillPts = [0, H1, 0];
      for (let i = 0; i <= 64; i++) {
        const a = (i / 64) * Math.PI;
        fillPts.push(0, H1 + (L2+L3)*Math.cos(a), (L2+L3)*Math.sin(a));
      }
      const fillBuf = gl.createBuffer();
      gl.bindBuffer(gl.ARRAY_BUFFER, fillBuf);
      gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(fillPts), gl.DYNAMIC_DRAW);
      gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 0, 0);
      gl.vertexAttrib3f(2, 0.15, 0.30, 0.55);
      gl.uniform1f(uAlphaLoc, 0.07);
      gl.drawArrays(gl.TRIANGLE_FAN, 0, fillPts.length / 3);
      gl.deleteBuffer(fillBuf);
      gl.uniform1f(uAlphaLoc, 1.0);
      gl.enableVertexAttribArray(1);
      gl.enableVertexAttribArray(2);
      gl.disable(gl.BLEND);
    }

    // ── TCP axes triad ──
    if (axesVBO) {
      const tcpM = computeTCPMatrix(q1, q2, q3, q4);
      gl.uniformMatrix4fv(uMVP, false, multiply(vp, tcpM));
      gl.uniformMatrix4fv(uModel, false, tcpM);
      gl.bindBuffer(gl.ARRAY_BUFFER, axesVBO);
      gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 0, 0);
      gl.disableVertexAttribArray(1);
      gl.disableVertexAttribArray(2);
      gl.vertexAttrib3f(1, 0, 1, 0);
      gl.lineWidth(2);
      // X axis - red
      gl.vertexAttrib3f(2, 0.9, 0.2, 0.15);
      gl.drawArrays(gl.LINES, 0, 2);
      // Y axis - green
      gl.vertexAttrib3f(2, 0.2, 0.85, 0.3);
      gl.drawArrays(gl.LINES, 2, 2);
      // Z axis - blue
      gl.vertexAttrib3f(2, 0.2, 0.4, 0.95);
      gl.drawArrays(gl.LINES, 4, 2);
      gl.enableVertexAttribArray(1);
      gl.enableVertexAttribArray(2);
    }

    // ── Ghost preview (transparent green robot at target) ──
    if (ghostTarget && meshParts.length >= 4) {
      gl.enable(gl.BLEND);
      gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
      gl.depthMask(false);
      gl.uniform1f(uAlphaLoc, 0.25);
      const gq1 = ghostTarget.j1 * DEG;
      const gq2 = ghostTarget.j2 * DEG;
      const gq3 = ghostTarget.j3 * DEG;
      const gq4 = (ghostTarget.j4 || 0) * DEG;

      function drawGhostPart(part, modelMat) {
        gl.uniformMatrix4fv(uMVP, false, multiply(vp, modelMat));
        gl.uniformMatrix4fv(uModel, false, modelMat);
        gl.bindBuffer(gl.ARRAY_BUFFER, part.vbo);
        gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 0, 0);
        gl.bindBuffer(gl.ARRAY_BUFFER, part.nbo);
        gl.vertexAttribPointer(1, 3, gl.FLOAT, false, 0, 0);
        gl.disableVertexAttribArray(2);
        gl.vertexAttrib3f(2, 0.35, 0.80, 0.55);
        gl.drawArrays(gl.TRIANGLES, 0, part.count);
        gl.enableVertexAttribArray(2);
      }

      drawGhostPart(meshParts[0], mat4());

      let gm1 = rotateY(mat4(), gq1);
      drawGhostPart(meshParts[1 % meshParts.length], gm1);

      let gm2 = rotateY(mat4(), gq1);
      gm2 = translate(gm2, 0, H1, 0);
      gm2 = rotateX(gm2, -gq2);
      drawGhostPart(meshParts[2 % meshParts.length], gm2);

      let gm3 = rotateY(mat4(), gq1);
      gm3 = translate(gm3, 0, H1, 0);
      gm3 = rotateX(gm3, -gq2);
      gm3 = translate(gm3, 0, L2, 0);
      gm3 = rotateX(gm3, -gq3);
      gm3 = rotateZ(gm3, gq4);
      drawGhostPart(meshParts[3 % meshParts.length], gm3);

      gl.depthMask(true);
      gl.uniform1f(uAlphaLoc, 1.0);
      gl.disable(gl.BLEND);
    }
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
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      canvas.width = canvas.clientWidth * dpr;
      canvas.height = canvas.clientHeight * dpr;
    }
    resize();
    new ResizeObserver(resize).observe(canvas);

    gl.enable(gl.DEPTH_TEST);
    gl.clearColor(0.08, 0.08, 0.12, 1);

    const vs = compileShader(VS, gl.VERTEX_SHADER);
    const fs = compileShader(FS, gl.FRAGMENT_SHADER);
    program = gl.createProgram();
    gl.attachShader(program, vs);
    gl.attachShader(program, fs);
    gl.bindAttribLocation(program, 0, 'aPos');
    gl.bindAttribLocation(program, 1, 'aNorm');
    gl.bindAttribLocation(program, 2, 'aCol');
    gl.linkProgram(program);
    gl.useProgram(program);
    gl.enableVertexAttribArray(0);
    gl.enableVertexAttribArray(1);
    gl.enableVertexAttribArray(2);

    uMVP = gl.getUniformLocation(program, 'uMVP');
    uModel = gl.getUniformLocation(program, 'uModel');
    uLightDir = gl.getUniformLocation(program, 'uLightDir');
    const uAlpha = gl.getUniformLocation(program, 'uAlpha');
    gl.uniform1f(uAlpha, 1.0);

    buildGrid();
    buildEnvelope();
    buildAxes();
    await loadMesh();
    setupInput();
    render();
  }

  return {
    init,
    update(j1, j2, j3, j4) {
      jointAngles = [j1||0, j2||0, j3||0, j4||0];
    },
    setGhost(j1, j2, j3, j4) {
      if (j1 == null) { ghostTarget = null; return; }
      ghostTarget = {j1: j1||0, j2: j2||0, j3: j3||0, j4: j4||0};
    }
  };
})();

window.updateRobot3D = (j1, j2, j3, j4) => GL3D.update(j1, j2, j3, j4);
