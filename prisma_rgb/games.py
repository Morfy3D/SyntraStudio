"""Integração com jogos: a luz reage ao que acontece na partida.

Quatro caminhos, todos usando only APIs oficiais ou dados que o próprio jogo
publica. Nada de ler memória nem injetar DLL (é o que faz anti-cheat banir).

* ``gsi``    — Game State Integration da Valve (CS2, Dota 2). O jogo manda
               JSON por HTTP para a gente depois que um ``.cfg`` é instalado
               na pasta dele.
* ``riot``   — Live Client Data API do League of Legends, em 127.0.0.1:2999.
* ``chroma`` — emulação do servidor REST do Razer Chroma. Centenas de jogos
               já mandam a iluminação para lá; aqui ela é redirecionada para
               todos os dispositivos, não só os Razer.
* ``process``— só reconhece o jogo aberto e troca o perfil.
"""

from __future__ import annotations

import json
import logging
import math
import socket
import ssl
import sys
import threading
import time
import urllib.request
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .color import BLACK, RGB

log = logging.getLogger(__name__)

GSI_PORT = 3301
CHROMA_PORT = 54235
RIOT_URL = "https://127.0.0.1:2999/liveclientdata/allgamedata"
GRID_W, GRID_H = 32, 18
STALE_AFTER = 15.0  # sem notícia do jogo por tanto tempo: estado descartado


@dataclass(frozen=True)
class GameInfo:
    id: str
    name: str
    kind: str                     # gsi | riot | chroma | process
    processes: tuple[str, ...]
    note: str
    install_hint: str = ""


GAMES: list[GameInfo] = [
    GameInfo("cs2", "Counter-Strike 2", "gsi", ("cs2.exe",),
             "Vida, colete, flashbang, fogo e a bomba mudam a luz.",
             "Instala um arquivo de configuração na pasta do CS2. O jogo precisa ser reiniciado."),
    GameInfo("dota2", "Dota 2", "gsi", ("dota2.exe",),
             "Vida e mana do seu herói, e o estado da partida.",
             "Instala um arquivo de configuração na pasta do Dota 2. O jogo precisa ser reiniciado."),
    GameInfo("lol", "League of Legends", "riot", ("League of Legends.exe",),
             "Vida e mana do seu campeão, pela API oficial da Riot.",
             "Não instala nada: o jogo já publica esses dados enquanto a partida roda."),
    GameInfo("chroma", "Jogos com Razer Chroma", "chroma", (),
             "Centenas de jogos (Overwatch, Diablo IV, CoD, Apex e outros) já mandam a "
             "iluminação deles para o Chroma. Aqui ela vale para todos os seus dispositivos.",
             "Não instala nada, mas o Razer Synapse precisa estar fechado (ele disputa a mesma porta)."),
]
GAMES_BY_ID = {g.id: g for g in GAMES}


# ------------------------------------------------------------------ processos
def running_processes() -> set[str]:
    """Nomes dos executáveis rodando agora, em minúsculas."""
    if sys.platform != "win32":
        return set()
    import ctypes
    from ctypes import wintypes

    class Entry(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
                    ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
                    ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
                    ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", ctypes.c_long),
                    ("dwFlags", wintypes.DWORD), ("szExeFile", ctypes.c_char * 260)]

    k = ctypes.windll.kernel32
    snap = k.CreateToolhelp32Snapshot(0x2, 0)
    if snap == -1:
        return set()
    out: set[str] = set()
    try:
        e = Entry()
        e.dwSize = ctypes.sizeof(Entry)
        ok = k.Process32First(snap, ctypes.byref(e))
        while ok:
            out.add(e.szExeFile.decode("latin-1", "ignore").lower())
            ok = k.Process32Next(snap, ctypes.byref(e))
    finally:
        k.CloseHandle(snap)
    return out


# ----------------------------------------------------------- pastas da Steam
def steam_libraries() -> list[Path]:
    """Pastas ``steamapps`` de todas as bibliotecas da Steam."""
    if sys.platform != "win32":
        return []
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            root = Path(winreg.QueryValueEx(key, "SteamPath")[0])
    except OSError:
        return []
    libs = [root / "steamapps"]
    vdf = root / "steamapps" / "libraryfolders.vdf"
    if vdf.exists():
        try:
            for line in vdf.read_text(encoding="utf-8", errors="ignore").splitlines():
                parts = line.split('"')
                if len(parts) >= 4 and parts[1] == "path":
                    p = Path(parts[3].replace("\\\\", "\\")) / "steamapps"
                    if p not in libs:
                        libs.append(p)
        except OSError:
            pass
    return [p for p in libs if p.is_dir()]


GSI_DIRS = {"cs2": ("Counter-Strike Global Offensive", "game/csgo/cfg"),
            "dota2": ("dota 2 beta", "game/dota/cfg")}


def gsi_cfg_path(game_id: str) -> Path | None:
    """Onde o ``.cfg`` do jogo deve ficar, se o jogo estiver instalado."""
    entry = GSI_DIRS.get(game_id)
    if entry is None:
        return None
    folder, rel = entry
    for lib in steam_libraries():
        base = lib / "common" / folder
        if base.is_dir():
            cfg = base.joinpath(*rel.split("/"))
            if cfg.is_dir():
                return cfg / "gamestate_integration_syntra.cfg"
    return None


def gsi_cfg_text() -> str:
    return (
        '"Syntra Studio"\n'
        "{\n"
        f'  "uri"       "http://127.0.0.1:{GSI_PORT}"\n'
        '  "timeout"   "5.0"\n'
        '  "buffer"    "0.1"\n'
        '  "throttle"  "0.1"\n'
        '  "heartbeat" "30.0"\n'
        '  "data"\n'
        "  {\n"
        '    "provider"           "1"\n'
        '    "map"                "1"\n'
        '    "round"              "1"\n'
        '    "player_id"          "1"\n'
        '    "player_state"       "1"\n'
        '    "player_weapons"     "1"\n'
        '    "hero"               "1"\n'
        "  }\n"
        "}\n"
    )


def gsi_installed(game_id: str) -> bool:
    p = gsi_cfg_path(game_id)
    return p is not None and p.exists()


def install_gsi(game_id: str) -> tuple[bool, str]:
    """Escreve o ``.cfg`` na pasta do jogo. Devolve (deu certo, mensagem)."""
    p = gsi_cfg_path(game_id)
    if p is None:
        return False, "Jogo não encontrado na Steam. Instale o jogo primeiro."
    try:
        p.write_text(gsi_cfg_text(), encoding="utf-8")
    except OSError as exc:
        return False, f"Não foi possível escrever em {p.parent}: {exc}"
    return True, "Pronto. Reinicie o jogo para ele começar a enviar os dados."


def uninstall_gsi(game_id: str) -> tuple[bool, str]:
    p = gsi_cfg_path(game_id)
    if p is None or not p.exists():
        return True, "Nada instalado."
    try:
        p.unlink()
    except OSError as exc:
        return False, str(exc)
    return True, "Removido."


# ----------------------------------------------------------------- estado
@dataclass
class GameState:
    """O que sabemos do jogo agora. ``None`` em tudo = sem partida."""

    game: str = ""
    at: float = 0.0
    health: float | None = None       # 0..1
    armor: float | None = None        # 0..1
    mana: float | None = None         # 0..1
    team: str = ""                    # CT | T | radiant | dire | ""
    flashed: float = 0.0              # 0..1
    burning: float = 0.0              # 0..1
    smoked: float = 0.0               # 0..1
    bomb: str = ""                    # planted | defused | exploded | ""
    alive: bool = True
    grid: list[list[RGB]] | None = None  # quadro pronto (Chroma)

    def stale(self, now: float) -> bool:
        return now - self.at > STALE_AFTER


def _f(v, hi: float) -> float | None:
    try:
        return max(0.0, min(1.0, float(v) / hi)) if v is not None else None
    except (TypeError, ValueError):
        return None


def parse_gsi(data: dict) -> GameState | None:
    """Converte o JSON do CS2/Dota 2 no nosso estado."""
    provider = (data.get("provider") or {}).get("name", "")
    player = data.get("player") or {}
    hero = data.get("hero") or {}
    if hero:  # Dota 2
        st = GameState(game="dota2", at=time.monotonic())
        st.health = _f(hero.get("health_percent"), 100)
        st.mana = _f(hero.get("mana_percent"), 100)
        st.alive = bool(hero.get("alive", True))
        st.team = str((data.get("player") or {}).get("team_name", ""))
        return st
    state = player.get("state") or {}
    if not state:
        return None
    st = GameState(game="cs2", at=time.monotonic())
    st.health = _f(state.get("health"), 100)
    st.armor = _f(state.get("armor"), 100)
    st.flashed = (_f(state.get("flashed"), 255) or 0.0)
    st.burning = (_f(state.get("burning"), 255) or 0.0)
    st.smoked = (_f(state.get("smoked"), 255) or 0.0)
    st.alive = (st.health or 0) > 0
    st.team = str(player.get("team") or "")
    st.bomb = str((data.get("round") or {}).get("bomb") or "")
    if "Dota" in provider:
        st.game = "dota2"
    return st


def parse_riot(data: dict) -> GameState | None:
    active = (data.get("activePlayer") or {})
    stats = active.get("championStats") or {}
    if not stats:
        return None
    st = GameState(game="lol", at=time.monotonic())
    hp, hp_max = stats.get("currentHealth"), stats.get("maxHealth")
    mp, mp_max = stats.get("resourceValue"), stats.get("resourceMax")
    if hp_max:
        st.health = max(0.0, min(1.0, float(hp or 0) / float(hp_max)))
    if mp_max:
        st.mana = max(0.0, min(1.0, float(mp or 0) / float(mp_max)))
    st.alive = (st.health or 0) > 0
    return st


# ------------------------------------------------------------------ desenho
TEAM_COLORS = {"CT": RGB(70, 150, 255), "T": RGB(255, 170, 60),
               "radiant": RGB(90, 220, 110), "dire": RGB(230, 70, 70)}


def state_to_grid(st: GameState, t: float) -> list[list[RGB]]:
    """Pinta o canvas a partir do estado: barra de vida, flash, fogo, bomba."""
    if st.grid is not None:
        return st.grid
    base = TEAM_COLORS.get(st.team, RGB(90, 120, 180))
    hp = 1.0 if st.health is None else st.health
    if not st.alive:
        out = [[RGB(40, 40, 45) for _ in range(GRID_W)] for _ in range(GRID_H)]
        return out
    # fundo: cor do time esmaecida; a vida tinge de verde para vermelho
    life = RGB(230, 40, 40).lerp(RGB(60, 230, 90), hp)
    if hp < 0.3:  # vida baixa: pulsa
        life = life.scaled(0.55 + 0.45 * (math.sin(t * 7) + 1) / 2)
    grid: list[list[RGB]] = []
    for row in range(GRID_H):
        line = []
        for col in range(GRID_W):
            x = (col + 0.5) / GRID_W
            c = life if x <= hp else base.scaled(0.18)
            line.append(c)
        grid.append(line)
    if st.mana is not None:  # mana: faixa azul nas duas linhas de baixo
        mana_c = RGB(60, 120, 255)
        for row in range(GRID_H - 2, GRID_H):
            for col in range(GRID_W):
                grid[row][col] = mana_c if (col + 0.5) / GRID_W <= st.mana else RGB(15, 20, 45)
    if st.bomb == "planted":  # bomba plantada: vermelho pulsando por cima
        k = 0.35 + 0.65 * (math.sin(t * 9) + 1) / 2
        grid = [[c.lerp(RGB(255, 20, 20), k * 0.75) for c in line] for line in grid]
    elif st.bomb == "exploded":
        grid = [[RGB(255, 140, 20) for _ in line] for line in grid]
    if st.burning > 0:
        k = st.burning * (0.6 + 0.4 * (math.sin(t * 18) + 1) / 2)
        grid = [[c.lerp(RGB(255, 110, 20), k) for c in line] for line in grid]
    if st.smoked > 0:
        grid = [[c.lerp(RGB(140, 140, 140), st.smoked * 0.7) for c in line] for line in grid]
    if st.flashed > 0:  # flashbang: branco por cima de tudo
        grid = [[c.lerp(RGB(255, 255, 255), st.flashed) for c in line] for line in grid]
    return grid


# ------------------------------------------------------------- servidor GSI
class _GsiHandler(BaseHTTPRequestHandler):
    service: "GameService" = None  # type: ignore[assignment]

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        self.send_response(200)
        self.send_header("Content-Length", "0")
        self.end_headers()
        try:
            data = json.loads(raw.decode("utf-8", "ignore"))
        except ValueError:
            return
        st = parse_gsi(data)
        if st is not None and self.service is not None:
            self.service.push(st)

    def log_message(self, *_args) -> None:
        pass


# ---------------------------------------------------------- servidor Chroma
CHROMA_DEVICES = {"keyboard": (6, 22), "mouse": (9, 7), "mousepad": (1, 15),
                  "headset": (1, 5), "keypad": (4, 5), "chromalink": (1, 5)}


def _bgr(value: int) -> RGB:
    """COLORREF do Chroma: 0x00BBGGRR."""
    v = int(value) & 0xFFFFFF
    return RGB(v & 0xFF, (v >> 8) & 0xFF, (v >> 16) & 0xFF)


def chroma_frame(device: str, body: dict) -> list[list[RGB]] | None:
    """Converte um efeito do Chroma numa grade de cores."""
    rows, cols = CHROMA_DEVICES.get(device, (6, 22))
    effect = str(body.get("effect") or "")
    param = body.get("param")
    if effect.endswith("CUSTOM") or effect.endswith("CUSTOM2"):
        if not isinstance(param, list) or not param:
            return None
        grid = []
        for r in range(rows):
            src = param[r] if r < len(param) and isinstance(param[r], list) else []
            grid.append([_bgr(src[c]) if c < len(src) else BLACK for c in range(cols)])
        return grid
    if effect.endswith("STATIC"):
        color = _bgr((param or {}).get("color", 0)) if isinstance(param, dict) else BLACK
        return [[color] * cols for _ in range(rows)]
    if effect.endswith("NONE"):
        return [[BLACK] * cols for _ in range(rows)]
    return None


class _ChromaHandler(BaseHTTPRequestHandler):
    service: "GameService" = None  # type: ignore[assignment]

    def _json(self, payload: dict) -> None:
        raw = json.dumps(payload).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _body(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if not length:
            return {}
        try:
            return json.loads(self.rfile.read(length).decode("utf-8", "ignore"))
        except ValueError:
            return {}

    def do_POST(self) -> None:  # noqa: N802
        body = self._body()
        if self.path.rstrip("/").endswith("/razer/chromasdk"):
            sid = self.service.chroma_session(str(body.get("title") or "Jogo"))
            self._json({"sessionid": sid, "uri": f"http://localhost:{CHROMA_PORT}/razer/chromasdk/{sid}",
                        "result": 0})
            return
        self._json({"result": 0})

    def do_PUT(self) -> None:  # noqa: N802
        body = self._body()
        tail = self.path.rstrip("/").rsplit("/", 1)[-1]
        if tail in CHROMA_DEVICES:
            grid = chroma_frame(tail, body)
            if grid is not None and self.service is not None:
                self.service.push_chroma(tail, grid)
        self._json({"result": 0})

    def do_DELETE(self) -> None:  # noqa: N802
        if self.service is not None:
            self.service.chroma_closed()
        self._json({"result": 0})

    def do_GET(self) -> None:  # noqa: N802
        self._json({"result": 0})

    def log_message(self, *_args) -> None:
        pass


def port_busy(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", port)) == 0


# ------------------------------------------------------------------ serviço
@dataclass
class GameSnapshot:
    running: set[str] = field(default_factory=set)   # ids dos jogos abertos
    active: str = ""                                 # id do jogo que está mandando dados
    gsi_ok: bool = False
    chroma_ok: bool = False
    chroma_app: str = ""
    error: str = ""


class GameService:
    """Sobe os servidores, acompanha os processos e alimenta o canvas."""

    def __init__(self, config: dict, canvas=None, interval: float = 1 / 30) -> None:
        self.config = config
        self.canvas = canvas
        self.interval = interval
        self._lock = threading.Lock()
        self._state: GameState | None = None
        self._snap = GameSnapshot()
        self._gsi: ThreadingHTTPServer | None = None
        self._chroma: ThreadingHTTPServer | None = None
        self._session = 0
        self._chroma_app = ""
        self._chroma_grids: dict[str, list[list[RGB]]] = {}
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._t0 = time.monotonic()

    # -- configuração -------------------------------------------------------
    def enabled(self, game_id: str) -> bool:
        return bool((self.config.get("enabled") or {}).get(game_id))

    def set_enabled(self, game_id: str, on: bool) -> None:
        self.config.setdefault("enabled", {})[game_id] = bool(on)
        self.sync()

    def profile_for(self, game_id: str) -> str:
        return str((self.config.get("profiles") or {}).get(game_id) or "")

    def set_profile(self, game_id: str, profile_id: str) -> None:
        self.config.setdefault("profiles", {})[game_id] = profile_id

    # -- ciclo de vida ------------------------------------------------------
    def start(self) -> None:
        if self._thread is not None:
            return
        self._stop.clear()
        self.sync()
        self._thread = threading.Thread(target=self._run, name="games", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None
        self._close_gsi()
        self._close_chroma()

    def sync(self) -> None:
        """Liga ou desliga os servidores conforme o que está marcado."""
        want_gsi = any(self.enabled(g.id) for g in GAMES if g.kind == "gsi")
        want_chroma = self.enabled("chroma")
        err = ""
        if want_gsi and self._gsi is None:
            try:
                handler = type("H", (_GsiHandler,), {"service": self})
                self._gsi = ThreadingHTTPServer(("127.0.0.1", GSI_PORT), handler)
                threading.Thread(target=self._gsi.serve_forever, name="gsi", daemon=True).start()
            except OSError as exc:
                err = f"Não foi possível abrir a porta {GSI_PORT}: {exc}"
                self._gsi = None
        elif not want_gsi:
            self._close_gsi()
        if want_chroma and self._chroma is None:
            try:
                handler = type("H", (_ChromaHandler,), {"service": self})
                self._chroma = ThreadingHTTPServer(("127.0.0.1", CHROMA_PORT), handler)
                threading.Thread(target=self._chroma.serve_forever, name="chroma", daemon=True).start()
            except OSError:
                err = ("A porta do Chroma já está ocupada. Feche o Razer Synapse para o Syntra "
                       "receber a luz dos jogos.")
                self._chroma = None
        elif not want_chroma:
            self._close_chroma()
        with self._lock:
            self._snap.gsi_ok = self._gsi is not None
            self._snap.chroma_ok = self._chroma is not None
            self._snap.error = err

    def _close_gsi(self) -> None:
        if self._gsi is not None:
            self._gsi.shutdown()
            self._gsi.server_close()
            self._gsi = None

    def _close_chroma(self) -> None:
        if self._chroma is not None:
            self._chroma.shutdown()
            self._chroma.server_close()
            self._chroma = None
        self._chroma_grids.clear()
        self._chroma_app = ""

    # -- entrada de dados ---------------------------------------------------
    def push(self, st: GameState) -> None:
        if not self.enabled(st.game):
            return
        with self._lock:
            self._state = st

    def chroma_session(self, title: str) -> int:
        with self._lock:
            self._session += 1
            self._chroma_app = title
            return self._session

    def chroma_closed(self) -> None:
        with self._lock:
            self._chroma_app = ""
            self._chroma_grids.clear()
            if self._state is not None and self._state.game == "chroma":
                self._state = None

    def push_chroma(self, device: str, grid: list[list[RGB]]) -> None:
        if not self.enabled("chroma"):
            return
        with self._lock:
            self._chroma_grids[device] = grid
            best = self._chroma_grids.get("keyboard") or next(iter(self._chroma_grids.values()), None)
            if best is not None:
                self._state = GameState(game="chroma", at=time.monotonic(), grid=best)

    # -- leitura ------------------------------------------------------------
    def snapshot(self) -> GameSnapshot:
        with self._lock:
            s = self._snap
            st = self._state
            return GameSnapshot(running=set(s.running), gsi_ok=s.gsi_ok, chroma_ok=s.chroma_ok,
                                chroma_app=self._chroma_app, error=s.error,
                                active=(st.game if st is not None and not st.stale(time.monotonic()) else ""))

    def frame(self) -> list[list[RGB]] | None:
        """Quadro atual para o canvas, ou ``None`` quando nenhum jogo está mandando dados."""
        now = time.monotonic()
        with self._lock:
            st = self._state
            if st is not None and st.stale(now):
                self._state = st = None
        if st is None:
            return None
        return state_to_grid(st, now - self._t0)

    # -- laço ---------------------------------------------------------------
    def _run(self) -> None:
        last_scan = 0.0
        while not self._stop.is_set():
            now = time.monotonic()
            if now - last_scan >= 2.0:
                last_scan = now
                self._scan_processes()
                self._poll_riot()
            if self.canvas is not None and self.canvas.source == "game":
                frame = self.frame()
                if frame is not None:
                    self.canvas.set_image(frame)
            self._stop.wait(self.interval)

    def _scan_processes(self) -> None:
        try:
            procs = running_processes()
        except Exception as exc:  # pragma: no cover - API do Windows
            log.debug("não foi possível listar processos: %s", exc)
            return
        found = {g.id for g in GAMES if g.processes and any(p.lower() in procs for p in g.processes)}
        with self._lock:
            self._snap.running = found

    def _poll_riot(self) -> None:
        if not self.enabled("lol") or "lol" not in self._snap.running:
            return
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        try:
            with urllib.request.urlopen(RIOT_URL, timeout=1.5, context=ctx) as r:  # noqa: S310
                data = json.loads(r.read().decode("utf-8", "ignore"))
        except Exception:
            return  # fora de partida: a API só responde durante o jogo
        st = parse_riot(data)
        if st is not None:
            self.push(st)
