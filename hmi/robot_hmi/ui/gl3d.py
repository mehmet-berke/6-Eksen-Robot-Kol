"""Ekran kartıyla (OpenGL) 3B çizim: dijital ikizin akıcı yolu.

Yazılımsal tarayıcı (raster.py) her karede ~22 bin üçgeni işlemcide piksellere döküyordu; büyük pencerede
5–11 kare/sn kalıyordu. Burada parça mesh'leri ekran kartına bir kez yüklenir, her karede yalnız eklem
dönüşümleri (birkaç matris) gönderilir. Gölgeleme raster.py ile aynı formül (Phong, köşe normalleri, iki
yüzlü), kenar yumuşatma 4x MSAA. Izgara, yol şeridi, iz ve yazılar QPainter ile aynı tuvalde çizilir.

OpenGL yoksa (ekransız test, çok eski sürücü, `ROBOT_HMI_3D=software`) viewer3d yazılımsal yola döner;
bu modül yalnız `available()` True ise kullanılır.
"""
from __future__ import annotations

import math
import os

import numpy as np
from PySide6.QtGui import QMatrix4x4, QSurfaceFormat, QVector3D, QVector4D
from PySide6.QtOpenGL import QOpenGLBuffer, QOpenGLShader, QOpenGLShaderProgram
from PySide6.QtOpenGLWidgets import QOpenGLWidget
from PySide6.QtWidgets import QWidget

GL_TRIANGLES = 0x0004
GL_FLOAT = 0x1406
GL_DEPTH_TEST = 0x0B71
GL_BLEND = 0x0BE2
GL_CULL_FACE = 0x0B44
GL_DEPTH_BUFFER_BIT = 0x0100
GL_SRC_ALPHA = 0x0302
GL_ONE_MINUS_SRC_ALPHA = 0x0303
GL_ONE = 1
GL_LESS = 0x0201
GL_LEQUAL = 0x0203
GL_FALSE, GL_TRUE = 0, 1

NEAR, FAR = 20.0, 12000.0
SAMPLES = 4
STRIDE = 9 * 4                  # konum, normal, renk: 9 float32

VERT = """
attribute highp vec3 a_pos;
attribute highp vec3 a_nrm;
attribute mediump vec3 a_col;
uniform highp mat4 u_mvp;
uniform highp mat4 u_model;
varying highp vec3 v_pos;
varying highp vec3 v_nrm;
varying mediump vec3 v_col;
void main() {
    highp vec4 w = u_model * vec4(a_pos, 1.0);
    v_pos = w.xyz;
    v_nrm = (u_model * vec4(a_nrm, 0.0)).xyz;
    v_col = a_col;
    gl_Position = u_mvp * w;
}
"""

FRAG = """
varying highp vec3 v_pos;
varying highp vec3 v_nrm;
varying mediump vec3 v_col;
uniform highp vec3 u_eye;
uniform highp vec3 u_light;
uniform mediump float u_ambient;
uniform mediump float u_alpha;
uniform mediump float u_flat;
uniform mediump vec4 u_override;
void main() {
    mediump vec3 c = mix(v_col, u_override.rgb, u_override.a);
    mediump float shade = 1.0;
    if (u_flat < 0.5) {
        highp vec3 n = normalize(v_nrm);
        highp vec3 view = normalize(u_eye - v_pos);
        highp float facing = dot(n, view);
        if (facing < 0.0) { n = -n; facing = -facing; }     // ince parçanın arka yüzü: çevir
        highp float diff = clamp(dot(n, u_light), 0.0, 1.0);
        shade = clamp(u_ambient + (1.0 - u_ambient) * diff + pow(facing, 24.0) * 0.25, 0.0, 1.15);
    }
    gl_FragColor = vec4(clamp(c * shade, 0.0, 1.0), u_alpha);
}
"""

_AVAILABLE: dict = {}


def surface_format() -> QSurfaceFormat:
    f = QSurfaceFormat()
    f.setDepthBufferSize(24)
    f.setStencilBufferSize(8)
    f.setSamples(SAMPLES)
    return f


def available() -> bool:
    """Bu makinede çalışan bir OpenGL bağlamı kurulabiliyor mu (bir kez denenir)."""
    if "ok" in _AVAILABLE:
        return _AVAILABLE["ok"]
    ok = False
    if os.environ.get("ROBOT_HMI_3D", "").lower() not in ("software", "cpu", "0", "off"):
        try:
            from PySide6.QtGui import QGuiApplication, QOffscreenSurface, QOpenGLContext
            app = QGuiApplication.instance()
            if app is not None and app.platformName() not in ("offscreen", "minimal"):
                ctx = QOpenGLContext()
                ctx.setFormat(surface_format())
                if ctx.create():
                    surf = QOffscreenSurface()
                    surf.setFormat(ctx.format())
                    surf.create()
                    if surf.isValid() and ctx.makeCurrent(surf):
                        ok = ctx.format().majorVersion() >= 2 or ctx.isOpenGLES()
                        ctx.doneCurrent()
                    surf.destroy()
        except Exception:                        # sürücü / eklenti sorunu: yazılımsal yol
            ok = False
    _AVAILABLE["ok"] = ok
    return ok


def interleave(V, F, colors, normals=None) -> np.ndarray:
    """İndeksli üçgenler -> ekran kartı için düz dizi (3M, 9) float32: konum, normal, renk."""
    V = np.asarray(V, float)
    F = np.asarray(F, int).reshape(-1, 3)
    P = V[F]                                                       # (M,3,3)
    if normals is None:
        n = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
        n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
        N = np.repeat(n[:, None, :], 3, axis=1)
    else:
        N = np.asarray(normals, float).reshape(-1, 3, 3)
    C = np.repeat(np.asarray(colors, float).reshape(-1, 1, 3), 3, axis=1)
    return np.ascontiguousarray(np.concatenate([P, N, C], axis=2).reshape(-1, 9), dtype=np.float32)


def mat4(R=None, t=None) -> QMatrix4x4:
    """Dönme (3x3) ve ötelemeden 4x4 dünya dönüşümü."""
    M = np.eye(4)
    if R is not None:
        M[:3, :3] = R
    if t is not None:
        M[:3, 3] = t
    return QMatrix4x4(*M.reshape(-1).tolist())


def view_proj(eye, basis, fov, aspect) -> QMatrix4x4:
    """Yazılımsal izdüşümle (viewer3d._project) birebir aynı kamera: dikey görüş açısı fov."""
    r, u, f = (np.asarray(x, float) for x in basis)
    V = np.eye(4)
    V[0, :3], V[1, :3], V[2, :3] = r, u, -f
    V[:3, 3] = -V[:3, :3] @ np.asarray(eye, float)
    t = 1.0 / math.tan(fov / 2)
    P = np.zeros((4, 4))
    P[0, 0], P[1, 1] = t / max(aspect, 1e-6), t
    P[2, 2], P[2, 3] = (FAR + NEAR) / (NEAR - FAR), 2 * FAR * NEAR / (NEAR - FAR)
    P[3, 2] = -1.0
    return QMatrix4x4(*(P @ V).reshape(-1).tolist())


class Mesh:
    """Ekran kartındaki bir üçgen kümesi (sabit ya da her karede yeniden doldurulan)."""

    def __init__(self, data: np.ndarray | None = None, dynamic: bool = False):
        self.buf = QOpenGLBuffer(QOpenGLBuffer.VertexBuffer)
        self.buf.create()
        self.buf.setUsagePattern(QOpenGLBuffer.DynamicDraw if dynamic else QOpenGLBuffer.StaticDraw)
        self.count = 0
        if data is not None:
            self.set(data)

    def set(self, data: np.ndarray):
        data = np.ascontiguousarray(data, dtype=np.float32)
        self.buf.bind()
        self.buf.allocate(data.tobytes(), data.nbytes)
        self.buf.release()
        self.count = len(data)

    def destroy(self):
        self.buf.destroy()


class GLCanvas(QOpenGLWidget):
    """Viewer3D'nin içinde, onu tam kaplayan çizim yüzeyi. Fare olayları alttaki Viewer3D'ye geçer;
    çizimi Viewer3D._paint_gl yapar. Bağlam ya da gölgelendirici kurulamazsa viewer yazılımsal yola döner."""

    def __init__(self, viewer: QWidget):
        super().__init__(viewer)
        from PySide6.QtCore import Qt
        self.viewer = viewer
        self.setFormat(surface_format())
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.prog: QOpenGLShaderProgram | None = None
        self.loc: dict = {}
        self._uloc: dict = {}
        self.links: dict = {}                 # parça adı -> Mesh (sabit)
        self.dyn: dict = {}                   # anahtar -> Mesh: gripper / sade model, her karede doldurulur
        self.ws: tuple | None = None          # (kesit kimliği, Mesh hepsi, Mesh güvenli)
        self.failed = False
        self.frames = 0

    def initializeGL(self):
        try:
            p = QOpenGLShaderProgram(self)
            ok = (p.addShaderFromSourceCode(QOpenGLShader.Vertex, VERT)
                  and p.addShaderFromSourceCode(QOpenGLShader.Fragment, FRAG) and p.link())
            if not ok:
                raise RuntimeError(p.log())
            self.prog = p
            self.loc = {n: p.attributeLocation(n) for n in ("a_pos", "a_nrm", "a_col")}
            if min(self.loc.values()) < 0:
                raise RuntimeError("öznitelik yok")
            self.context().aboutToBeDestroyed.connect(self._cleanup)
        except Exception:
            self.failed = True
            from PySide6.QtCore import QTimer
            QTimer.singleShot(0, self.viewer._gl_failed)

    def _cleanup(self):
        self.makeCurrent()
        for m in list(self.links.values()) + list(self.dyn.values()) + list(self.ws[1:] if self.ws else []):
            m.destroy()
        self.links, self.dyn, self.ws = {}, {}, None
        self.doneCurrent()

    def _u(self, name: str, value):
        """Gölgelendirici değişkeni (konum önbellekli; float ayrı çağrıyla: PySide6 aşırı yüklemesi şaşmasın)."""
        loc = self._uloc.get(name)
        if loc is None:
            loc = self._uloc[name] = self.prog.uniformLocation(name)
        if loc < 0:
            return
        if isinstance(value, (int, float)):
            self.prog.setUniformValue1f(loc, float(value))
        else:
            self.prog.setUniformValue(loc, value)

    def dynamic(self, key: str) -> Mesh:
        if key not in self.dyn:
            self.dyn[key] = Mesh(dynamic=True)
        return self.dyn[key]

    def paintGL(self):
        if self.failed or self.prog is None:
            return
        try:
            self.viewer._paint_gl(self)
            self.frames += 1
        except Exception:
            # Çizim hatası güvenlik kancasına (E-STOP) gitmesin: yazılımsal yola geç.
            if os.environ.get("ROBOT_HMI_3D_DEBUG"):
                import traceback
                traceback.print_exc()
            self.failed = True
            from PySide6.QtCore import QTimer
            QTimer.singleShot(0, self.viewer._gl_failed)

    # ---- çizim yardımcıları (beginNativePainting içinde çağrılır) ----
    def begin3d(self, vp: QMatrix4x4, eye, light, ambient):
        f = self.context().functions()
        dpr = self.devicePixelRatioF()
        f.glViewport(0, 0, int(round(self.width() * dpr)), int(round(self.height() * dpr)))
        f.glDisable(GL_CULL_FACE)
        f.glEnable(GL_BLEND)
        f.glBlendFuncSeparate(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA, GL_ONE, GL_ONE_MINUS_SRC_ALPHA)
        p = self.prog
        p.bind()
        self._u("u_mvp", vp)
        self._u("u_eye", QVector3D(*map(float, eye)))
        self._u("u_light", QVector3D(*map(float, light)))
        self._u("u_ambient", float(ambient))
        self._u("u_flat", 0.0)
        self._u("u_override", QVector4D(0, 0, 0, 0))
        self._u("u_alpha", 1.0)
        return f

    def end3d(self, f):
        for n in self.loc.values():
            self.prog.disableAttributeArray(n)
        self.prog.release()
        f.glDisable(GL_DEPTH_TEST)
        f.glDepthMask(GL_TRUE)
        f.glColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE)
        f.glDepthFunc(GL_LESS)

    def draw(self, f, mesh: Mesh, model: QMatrix4x4):
        if mesh is None or mesh.count == 0:
            return
        p = self.prog
        self._u("u_model", model)
        mesh.buf.bind()
        for name, off, size in (("a_pos", 0, 3), ("a_nrm", 12, 3), ("a_col", 24, 3)):
            p.enableAttributeArray(self.loc[name])
            p.setAttributeBuffer(self.loc[name], GL_FLOAT, off, size, STRIDE)
        f.glDrawArrays(GL_TRIANGLES, 0, mesh.count)
        mesh.buf.release()

    def draw_solid(self, f, items, alpha: float, override=None):
        """items: [(Mesh, model)] tek katman. alpha < 1: önce yalnız derinlik, sonra en öndeki yüz boyanır
        (yazılımsal yol gibi tek katman yarı saydam; iç yüzler birbirinin üstüne binmez)."""
        p = self.prog
        self._u("u_override", QVector4D(*(override or (0, 0, 0)), 1.0 if override else 0.0))
        f.glEnable(GL_DEPTH_TEST)
        f.glClear(GL_DEPTH_BUFFER_BIT)
        if alpha < 1.0:
            f.glDepthFunc(GL_LESS)
            f.glColorMask(GL_FALSE, GL_FALSE, GL_FALSE, GL_FALSE)
            for mesh, model in items:
                self.draw(f, mesh, model)
            f.glColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE)
            f.glDepthFunc(GL_LEQUAL)
            f.glDepthMask(GL_FALSE)
        else:
            f.glDepthFunc(GL_LESS)
            f.glDepthMask(GL_TRUE)
        self._u("u_alpha", float(alpha))
        for mesh, model in items:
            self.draw(f, mesh, model)
        f.glDepthMask(GL_TRUE)
        self._u("u_alpha", 1.0)
        self._u("u_override", QVector4D(0, 0, 0, 0))

    def draw_flat(self, f, mesh: Mesh, model: QMatrix4x4, rgba):
        """Gölgesiz, derinliksiz yarı saydam yüzey (çalışma hacmi kesiti)."""
        p = self.prog
        f.glDisable(GL_DEPTH_TEST)
        self._u("u_flat", 1.0)
        self._u("u_override", QVector4D(rgba[0], rgba[1], rgba[2], 1.0))
        self._u("u_alpha", float(rgba[3]))
        self.draw(f, mesh, model)
        self._u("u_flat", 0.0)
        self._u("u_override", QVector4D(0, 0, 0, 0))
        self._u("u_alpha", 1.0)
