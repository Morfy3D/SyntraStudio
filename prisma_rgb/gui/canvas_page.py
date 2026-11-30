"""Tela Canvas: layout dos dispositivos sobre uma imagem compartilhada (efeitos, vídeo/GIF, tela)."""

from __future__ import annotations

import time
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QMovie, QPainter, QPen
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QSlider, QVBoxLayout, QWidget

from ..canvas import SHAPES, SOURCES, effect_color, led_positions
from ..color import RGB
from ..games import GAMES, install_gsi, gsi_installed, uninstall_gsi
from .pages import page_base, section
from .widgets import ChipGroup, ColorButton, ThemedWidget, button, label

if TYPE_CHECKING:
    from .app import MainWindow

GRID_W, GRID_H = 96, 54  # resolução da imagem amostrada (leve e suficiente para LEDs)


def image_to_grid(img: QImage) -> list[list[RGB]]:
    small = img.scaled(GRID_W, GRID_H, Qt.IgnoreAspectRatio, Qt.SmoothTransformation).convertToFormat(QImage.Format_RGB32)
    rows = []
    for y in range(GRID_H):
        row = []
        for x in range(GRID_W):
            c = small.pixel(x, y)
            row.append(RGB((c >> 16) & 255, (c >> 8) & 255, c & 255))
        rows.append(row)
    return rows


class CanvasFeed:
    """Alimenta o canvas com vídeo/GIF ou a tela (roda na thread da interface)."""

    def __init__(self, win: "MainWindow") -> None:
        self.win = win
        self.movie: QMovie | None = None
        self.player = None
        self.sink = None
        self._last = 0.0
        self.error = ""
        self.screen_timer = QTimer(win, interval=100)  # ~10 quadros/s: leve
        self.screen_timer.timeout.connect(self._grab_screen)

    @property
    def canvas(self):
        return self.win.manager.canvas

    def stop(self) -> None:
        self.screen_timer.stop()
        if self.movie is not None:
            self.movie.stop()
            self.movie = None
        if self.player is not None:
            self.player.stop()
            self.player = None
        self.canvas.set_image(None)

    def apply(self) -> None:
        """Liga a fonte escolhida (e desliga as outras)."""
        self.stop()
        self.error = ""
        src = self.canvas.source
        if src == "screen":
            self.screen_timer.start()
        elif src == "media":
            path = self.canvas.config.get("media", "")
            if not path or not Path(path).exists():
                self.error = "Escolha um vídeo ou GIF."
                return
            if Path(path).suffix.lower() in (".gif", ".webp", ".apng", ".png"):
                self.movie = QMovie(path)
                self.movie.frameChanged.connect(lambda *_: self._frame(self.movie.currentImage()))
                self.movie.start()
            else:
                try:
                    from PySide6.QtMultimedia import QMediaPlayer, QVideoSink
                except ImportError:
                    self.error = "Este computador não tem suporte a vídeo; use um GIF."
                    return
                self.player = QMediaPlayer(self.win)
                self.sink = QVideoSink(self.win)
                self.player.setVideoSink(self.sink)
                self.player.setLoops(QMediaPlayer.Infinite)
                self.sink.videoFrameChanged.connect(lambda f: self._frame(f.toImage()))
                self.player.setSource(QUrl.fromLocalFile(path))
                self.player.play()

    def _frame(self, img: QImage) -> None:
        now = time.monotonic()
        if img.isNull() or now - self._last < 1 / 30:
            return
        self._last = now
        self.canvas.set_image(image_to_grid(img))

    def _grab_screen(self) -> None:
        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            self._frame(screen.grabWindow(0).toImage())


class CanvasView(QWidget, ThemedWidget):
    """Prévia 16:9 do canvas com os retângulos das zonas (arrastar move; canto redimensiona)."""

    def __init__(self, page: "CanvasPage") -> None:
        super().__init__()
        self.page = page
        self.win = page.win
        self.selected: tuple[str, int] | None = None
        self._drag = None
        self.setMinimumHeight(360)
        self.setMouseTracking(True)
        self.setAccessibleName("Layout do canvas: arraste os dispositivos; o canto inferior direito redimensiona")

    def heightForWidth(self, w: int) -> int:  # noqa: N802
        return int(w * 9 / 16)

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True

    def sizeHint(self) -> QSize:
        return QSize(800, 450)

    def _area(self) -> QRectF:
        w = self.width() - 2
        h = min(self.height() - 2, w * 9 / 16)
        return QRectF(1, 1, h * 16 / 9, h)

    def _rect_px(self, r: dict) -> QRectF:
        a = self._area()
        return QRectF(a.left() + r["x"] * a.width(), a.top() + r["y"] * a.height(), r["w"] * a.width(), r["h"] * a.height())

    def _zones(self):
        cv = self.win.manager.canvas
        for d in self.win.devices:
            for zi, z in enumerate(d.zones):
                r = cv.rect(d.id, zi)
                if r is not None and z.led_count:
                    yield d, zi, z, r

    def paintEvent(self, _ev) -> None:
        p = self.palette_
        g = QPainter(self)
        g.setRenderHint(QPainter.Antialiasing)
        a = self._area()
        cv = self.win.manager.canvas
        t = time.monotonic() - self.win._t0
        # fundo: a própria imagem do canvas, em baixa resolução
        cols, rows = 48, 27
        cw, ch = a.width() / cols, a.height() / rows
        g.setPen(Qt.NoPen)
        g_s = self.win.manager.config.global_settings
        c1 = RGB.from_hex(g_s.colors[0]) if g_s.colors else RGB(255, 255, 255)
        c2 = RGB.from_hex(g_s.colors[1]) if len(g_s.colors) > 1 else RGB(0, 0, 0)
        for yy in range(rows):
            for xx in range(cols):
                x, y = (xx + .5) / cols, (yy + .5) / rows
                c = cv._pixel(x, y) if cv.source in ("media", "screen") else effect_color(cv.source, x, y, t, c1, c2, g_s.speed)
                q = QColor(c.r, c.g, c.b)
                q.setAlphaF(.35)
                g.setBrush(q)
                g.drawRect(QRectF(a.left() + xx * cw, a.top() + yy * ch, cw + .5, ch + .5))
        g.setPen(QPen(QColor(p.line), 1))
        g.setBrush(Qt.NoBrush)
        g.drawRoundedRect(a, 10, 10)
        f = QFont(self.font())
        f.setPixelSize(11)
        g.setFont(f)
        for d, zi, z, r in self._zones():
            rp = self._rect_px(r)
            sel = self.selected == (d.id, zi)
            g.setPen(QPen(QColor(p.amber if sel else p.text), 2 if sel else 1, Qt.SolidLine if sel else Qt.DashLine))
            g.setBrush(QColor(0, 0, 0, 60))
            g.drawRoundedRect(rp, 6, 6)
            frame = self.win.frames.get(d.id, {}).get(zi, [])
            for i, (x, y) in enumerate(led_positions(r, z.led_count, z.matrix)):
                c = frame[i] if i < len(frame) else RGB(0, 0, 0)
                g.setPen(Qt.NoPen)
                g.setBrush(QColor(c.r, c.g, c.b))
                g.drawEllipse(QPointF(a.left() + x * a.width(), a.top() + y * a.height()), 2.5, 2.5)
            name = self.page.zone_name(d, zi)
            g.setPen(QColor(p.text))
            width = max(rp.width(), 60)
            name = g.fontMetrics().elidedText(name, Qt.ElideRight, int(width))
            g.drawText(QRectF(rp.left(), rp.top() - 16, width, 14), Qt.AlignLeft | Qt.AlignVCenter, name)
            if sel:  # alça de redimensionar
                g.setBrush(QColor(p.amber))
                g.drawRect(QRectF(rp.right() - 5, rp.bottom() - 5, 10, 10))
        g.end()

    def _hit(self, pos):
        for d, zi, z, r in reversed(list(self._zones())):
            rp = self._rect_px(r)
            if QRectF(rp.right() - 8, rp.bottom() - 8, 16, 16).contains(pos) and self.selected == (d.id, zi):
                return d, zi, r, "resize"
            if rp.adjusted(-4, -4, 4, 4).contains(pos):
                return d, zi, r, "move"
        return None

    def mousePressEvent(self, ev) -> None:
        hit = self._hit(ev.position())
        if hit is None:
            self.selected = None
            self.page.select(None)
            self.update()
            return
        d, zi, r, kind = hit
        self.selected = (d.id, zi)
        self._drag = (kind, ev.position(), dict(r), d.id, zi)
        self.page.select((d, zi))
        self.update()

    def mouseMoveEvent(self, ev) -> None:
        if self._drag is None:
            hit = self._hit(ev.position())
            self.setCursor(Qt.SizeFDiagCursor if hit and hit[3] == "resize" else Qt.SizeAllCursor if hit else Qt.ArrowCursor)
            return
        kind, start, r0, dev_id, zi = self._drag
        a = self._area()
        dx = (ev.position().x() - start.x()) / a.width()
        dy = (ev.position().y() - start.y()) / a.height()
        r = dict(r0)
        if kind == "move":
            r["x"] = min(1 - r["w"], max(0.0, r0["x"] + dx))
            r["y"] = min(1 - r["h"], max(0.0, r0["y"] + dy))
        else:
            r["w"] = min(1 - r["x"], max(.03, r0["w"] + dx))
            r["h"] = min(1 - r["y"], max(.03, r0["h"] + dy))
        self.win.manager.canvas.set_rect(dev_id, zi, r)
        self.update()

    def mouseReleaseEvent(self, _ev) -> None:
        if self._drag is not None:
            self._drag = None
            self.win._save_timer.start()


class GameRow(QWidget):
    """Uma linha da lista de jogos: nome, o que ela faz, estado e o botão de instalar."""

    def __init__(self, page: "CanvasPage", info) -> None:
        super().__init__()
        self.setObjectName("clear")
        self.page = page
        self.info = info
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 8, 0, 8)
        lay.setSpacing(14)
        col = QVBoxLayout()
        col.setSpacing(3)
        col.addWidget(label(info.name, "field"))
        col.addWidget(label(info.note, "small", wrap=True))
        self.status = label("", "small")
        col.addWidget(self.status)
        lay.addLayout(col, 1)
        self.action = button("", "primary")
        self.action.setFixedWidth(118)
        self.action.clicked.connect(self._toggle)
        lay.addWidget(self.action, 0, Qt.AlignVCenter)
        self.refresh()

    # -- estado -------------------------------------------------------------
    def installed(self) -> bool:
        if self.info.kind == "gsi":
            return gsi_installed(self.info.id)
        return self.page.win.games.enabled(self.info.id)

    def refresh(self) -> None:
        svc = self.page.win.games
        on = svc.enabled(self.info.id) and self.installed()
        snap = svc.snapshot()
        self.action.setText(("Remover" if self.info.kind == "gsi" else "Desativar") if on
                            else ("Instalar" if self.info.kind == "gsi" else "Ativar"))
        if not on:
            self.status.setText(self.info.install_hint)
            return
        if snap.active == self.info.id:
            extra = f" ({snap.chroma_app})" if self.info.id == "chroma" and snap.chroma_app else ""
            self.status.setText("Recebendo dados do jogo agora" + extra)
        elif self.info.id in snap.running:
            self.status.setText("Jogo aberto, esperando a partida começar.")
        elif self.info.id == "chroma":
            self.status.setText("Ativo. Esperando algum jogo com Chroma abrir."
                                if snap.chroma_ok else (snap.error or "Porta ocupada."))
        else:
            self.status.setText("Instalado. Abra o jogo para a luz reagir.")

    # -- ações --------------------------------------------------------------
    def _toggle(self) -> None:
        svc = self.page.win.games
        gid = self.info.id
        on = svc.enabled(gid) and self.installed()
        if self.info.kind != "gsi":
            svc.set_enabled(gid, not on)
            self.page.win.toast(f"{self.info.name}: {'desativado' if on else 'ativado'}")
        elif on:
            ok, msg = uninstall_gsi(gid)
            svc.set_enabled(gid, False)
            self.page.win.toast(msg if ok else f"Não deu para remover: {msg}")
        else:
            ok, msg = install_gsi(gid)
            svc.set_enabled(gid, ok)
            self.page.win.toast(f"{self.info.name}: {msg}")
        self.page.win._save_timer.start()
        self.page.refresh_games()


class CanvasPage(QWidget):
    def __init__(self, win: "MainWindow") -> None:
        super().__init__()
        self.win = win
        use = button("Usar em todos os dispositivos", "primary")
        use.clicked.connect(self._use_all)
        page, lay = page_base(label("Canvas", "h1"), "Uma imagem passa por trás do seu setup e cada LED pega a cor do ponto "
                                                       "onde está. Posicione os dispositivos e escolha o que passa no canvas.", [use])
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(page)

        src, sl = section("O que passa no canvas")
        self.source = ChipGroup(SOURCES, win.manager.canvas.source)
        self.source.changed.connect(self._source)
        sl.addWidget(self.source)
        media = QHBoxLayout()
        self.pick = button("Escolher vídeo ou GIF…")
        self.pick.clicked.connect(self._pick_media)
        media.addWidget(self.pick)
        self.media_name = label("", "muted")
        media.addWidget(self.media_name, 1)
        sl.addLayout(media)
        opts = QHBoxLayout()
        recent = lambda: win.prefs.recent_colors
        pal = lambda: win.palette
        g = win.manager.config.global_settings
        cs = list(g.colors) + ["#5FE1FF", "#B14DFF"]
        self.c1 = ColorButton(cs[0], "Primeira cor", recent, pal)
        self.c2 = ColorButton(cs[1], "Segunda cor", recent, pal)
        for i, b in enumerate((self.c1, self.c2)):
            b.committed.connect(lambda c, i=i: self._color(i, c))
            opts.addWidget(b)
        opts.addSpacing(16)
        opts.addWidget(label("Velocidade", "field"))
        self.speed = QSlider(Qt.Horizontal)
        self.speed.setRange(1, 40)
        self.speed.setValue(int(g.speed * 10))
        self.speed.setMaximumWidth(260)
        self.speed.setAccessibleName("Velocidade do canvas")
        self.speed.valueChanged.connect(self._speed)
        opts.addWidget(self.speed)
        opts.addStretch()
        self.opts_box = QWidget()
        self.opts_box.setObjectName("clear")
        self.opts_box.setLayout(opts)
        opts.setContentsMargins(0, 0, 0, 0)
        sl.addWidget(self.opts_box)
        self.note = label("", "small", wrap=True)
        sl.addWidget(self.note)
        lay.addWidget(src)

        lsec, ll = section("Layout", "Arraste cada dispositivo ou saída para onde ele fica no seu setup. Clique para "
                                     "escolher o formato; o canto laranja redimensiona.")
        self.view = CanvasView(self)
        win.theme_widget(self.view)
        ll.addWidget(self.view)
        props = QHBoxLayout()
        self.sel_name = label("Nenhuma zona selecionada", "muted")
        props.addWidget(self.sel_name)
        props.addStretch()
        self.shape = ChipGroup(SHAPES)
        self.shape.changed.connect(self._shape)
        props.addWidget(self.shape)
        props.addWidget(label("Ângulo", "field"))
        self.angle = QSlider(Qt.Horizontal)
        self.angle.setRange(-180, 180)
        self.angle.setFixedWidth(160)
        self.angle.setAccessibleName("Ângulo da linha")
        self.angle.valueChanged.connect(self._angle)
        props.addWidget(self.angle)
        ll.addLayout(props)
        lay.addWidget(lsec)

        gsec, gl = section("Jogos", "A luz acompanha o que acontece na partida. Escolha a fonte \"Jogo\" acima e "
                                    "instale a integração do jogo que você quer vincular. Nada aqui lê a memória do "
                                    "jogo nem injeta código: só APIs oficiais.")
        self.game_rows = []
        for i, info in enumerate(GAMES):
            if i:
                line = QWidget()
                line.setFixedHeight(1)
                line.setObjectName("line")
                gl.addWidget(line)
            row = GameRow(self, info)
            self.game_rows.append(row)
            gl.addWidget(row)
        lay.addWidget(gsec)
        lay.addStretch()
        self._sel = None
        self.select(None)
        self._update_source_ui()

    # -- dados -------------------------------------------------------------
    def zone_name(self, d, zi: int) -> str:
        meta = self.win.prefs.zone_meta(d.id, zi).get("name")
        base = self.win.device_name(d)
        return f"{base}: {meta}" if meta else (base if len(d.zones) == 1 else f"{base}: {d.zones[zi].name}")

    def rebuild(self) -> None:
        self.win.manager.canvas.auto_layout(self.win.devices)
        self.view.update()

    def refresh_games(self) -> None:
        for row in self.game_rows:
            row.refresh()
        self._update_source_ui()

    def refresh(self, source=None) -> None:
        self.refresh_games()
        self._update_source_ui()

    def tick(self) -> None:
        self.view.update()

    def select(self, sel) -> None:
        self._sel = sel
        on = sel is not None
        for w in (self.shape, self.angle):
            w.setEnabled(on)
        if not on:
            self.sel_name.setText("Nenhuma zona selecionada")
            return
        d, zi = sel
        r = self.win.manager.canvas.rect(d.id, zi) or {}
        self.sel_name.setText(self.zone_name(d, zi))
        self.shape.set_value(r.get("shape", "grid" if d.zones[zi].matrix else "line"))
        self.angle.blockSignals(True)
        self.angle.setValue(int(r.get("angle", 0)))
        self.angle.blockSignals(False)

    def _edit(self, **changes) -> None:
        if self._sel is None:
            return
        d, zi = self._sel
        cv = self.win.manager.canvas
        r = dict(cv.rect(d.id, zi) or {})
        r.update(changes)
        cv.set_rect(d.id, zi, r)
        self.win._save_timer.start()
        self.view.update()

    def _shape(self, shape: str) -> None:
        self._edit(shape=shape)

    def _angle(self, v: int) -> None:
        self._edit(angle=v)

    # -- fonte -------------------------------------------------------------
    def _update_source_ui(self) -> None:
        cv = self.win.manager.canvas
        src = cv.source
        self.pick.setVisible(src == "media")
        self.media_name.setVisible(src == "media")
        path = cv.config.get("media", "")
        self.media_name.setText(Path(path).name if path else "Nenhum arquivo escolhido")
        self.c1.setVisible(src == "ripple")
        self.c2.setVisible(src == "ripple")
        snap = self.win.games.snapshot()
        game_note = ("Recebendo dados do jogo." if snap.active else
                     (snap.error or "Instale a integração de um jogo abaixo e abra o jogo."))
        notes = {"screen": "As cores do seu monitor principal vão para o PC (10 vezes por segundo).",
                 "media": self.win.canvas_feed.error or "O vídeo ou GIF toca em repetição, sem som.",
                 "game": game_note}
        self.note.setText(notes.get(src, "Efeito calculado pelo Syntra Studio."))

    def _source(self, src: str) -> None:
        self.win.manager.canvas.config["source"] = src
        self.win.canvas_feed.apply()
        self.win._save_timer.start()
        self._update_source_ui()

    def _pick_media(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Escolher vídeo ou GIF", str(Path.home()),
                                              "Vídeos e animações (*.mp4 *.mkv *.webm *.mov *.avi *.gif *.webp)")
        if path:
            self.win.manager.canvas.config["media"] = path
            self._source("media")

    def _color(self, i: int, color: str) -> None:
        g = self.win.manager.config.global_settings
        cs = (list(g.colors) + ["#5FE1FF", "#B14DFF"])[:2]
        cs[i] = color
        g.colors = cs
        self.win.remember_color(color)
        self.win.apply_to_all(True)

    def _speed(self, v: int) -> None:
        self.win.manager.config.global_settings.speed = v / 10
        self.win.apply_to_all(not self.speed.isSliderDown())

    def _use_all(self) -> None:
        g = self.win.manager.config.global_settings
        g.mode = "sw:canvas"
        self.win.apply_to_all(True)
        self.win.all_page.refresh()
        self.win.toast("Todos os dispositivos incluídos agora seguem o canvas")
