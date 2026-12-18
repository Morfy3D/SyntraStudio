"""FPS de qualquer jogo sem injetar nada nele: eventos ETW do próprio Windows (o mesmo princípio do PresentMon).

Uma sessão de rastreamento em tempo real recebe o evento "Present_Start" do DXGI (DirectX 10/11/12 e Vulkan/OpenGL
que apresentam pelo DXGI) e do D3D9. Cada evento é um quadro entregue pelo processo; contando por processo, sai o
FPS, o tempo de quadro e o 1% low. Não toca na memória do jogo, então não conflita com anti-cheat. Precisa de
administrador (o Syntra já abre assim).
"""

from __future__ import annotations

import ctypes
import logging
import sys
import threading
import time
from collections import deque
from ctypes import wintypes

log = logging.getLogger(__name__)

SESSION = "SyntraStudioFPS"
try:  # conta de FPS em Rust (native/syntra_native); sem ele, em Python
    import syntra_native as _native

    if not hasattr(_native, "fps_stats"):
        _native = None
except ImportError:  # pragma: no cover - sem o módulo nativo
    _native = None

WINDOW = 1.0  # segundos para o FPS


class GUID(ctypes.Structure):
    _fields_ = [("Data1", ctypes.c_uint32), ("Data2", ctypes.c_uint16), ("Data3", ctypes.c_uint16),
                ("Data4", ctypes.c_ubyte * 8)]

    @classmethod
    def parse(cls, text: str) -> "GUID":
        h = text.strip("{}").replace("-", "")
        g = cls(int(h[:8], 16), int(h[8:12], 16), int(h[12:16], 16))
        for i in range(8):
            g.Data4[i] = int(h[16 + i * 2:18 + i * 2], 16)
        return g


DXGI = "{CA11C036-0102-4A2D-A6AD-F03CFED5D3C9}"  # Microsoft-Windows-DXGI: Present_Start = 42
D3D9 = "{783ACA0A-790E-4D7F-8451-AA850511C6B9}"  # Microsoft-Windows-D3D9: Present_Start = 1
PRESENT_IDS = {DXGI: 42, D3D9: 1}


class WNODE_HEADER(ctypes.Structure):  # noqa: N801
    _fields_ = [("BufferSize", ctypes.c_uint32), ("ProviderId", ctypes.c_uint32), ("HistoricalContext", ctypes.c_uint64),
                ("TimeStamp", ctypes.c_int64), ("Guid", GUID), ("ClientContext", ctypes.c_uint32),
                ("Flags", ctypes.c_uint32)]


class EVENT_TRACE_PROPERTIES(ctypes.Structure):  # noqa: N801
    _fields_ = [("Wnode", WNODE_HEADER), ("BufferSize", ctypes.c_uint32), ("MinimumBuffers", ctypes.c_uint32),
                ("MaximumBuffers", ctypes.c_uint32), ("MaximumFileSize", ctypes.c_uint32),
                ("LogFileMode", ctypes.c_uint32), ("FlushTimer", ctypes.c_uint32), ("EnableFlags", ctypes.c_uint32),
                ("AgeLimit", ctypes.c_int32), ("NumberOfBuffers", ctypes.c_uint32), ("FreeBuffers", ctypes.c_uint32),
                ("EventsLost", ctypes.c_uint32), ("BuffersWritten", ctypes.c_uint32),
                ("LogBuffersLost", ctypes.c_uint32), ("RealTimeBuffersLost", ctypes.c_uint32),
                ("LoggerThreadId", wintypes.HANDLE), ("LogFileNameOffset", ctypes.c_uint32),
                ("LoggerNameOffset", ctypes.c_uint32)]


class EVENT_DESCRIPTOR(ctypes.Structure):  # noqa: N801
    _fields_ = [("Id", ctypes.c_uint16), ("Version", ctypes.c_ubyte), ("Channel", ctypes.c_ubyte),
                ("Level", ctypes.c_ubyte), ("Opcode", ctypes.c_ubyte), ("Task", ctypes.c_uint16),
                ("Keyword", ctypes.c_uint64)]


class EVENT_HEADER(ctypes.Structure):  # noqa: N801
    _fields_ = [("Size", ctypes.c_uint16), ("HeaderType", ctypes.c_uint16), ("Flags", ctypes.c_uint16),
                ("EventProperty", ctypes.c_uint16), ("ThreadId", ctypes.c_uint32), ("ProcessId", ctypes.c_uint32),
                ("TimeStamp", ctypes.c_int64), ("ProviderId", GUID), ("EventDescriptor", EVENT_DESCRIPTOR),
                ("ProcessorTime", ctypes.c_uint64), ("ActivityId", GUID)]


class EVENT_RECORD(ctypes.Structure):  # noqa: N801
    _fields_ = [("EventHeader", EVENT_HEADER), ("BufferContext", ctypes.c_uint32),
                ("ExtendedDataCount", ctypes.c_uint16), ("UserDataLength", ctypes.c_uint16),
                ("ExtendedData", ctypes.c_void_p), ("UserData", ctypes.c_void_p), ("UserContext", ctypes.c_void_p)]


class EVENT_TRACE_HEADER(ctypes.Structure):  # noqa: N801
    _fields_ = [("Size", ctypes.c_uint16), ("FieldTypeFlags", ctypes.c_uint16), ("Version", ctypes.c_uint32),
                ("ThreadId", ctypes.c_uint32), ("ProcessId", ctypes.c_uint32), ("TimeStamp", ctypes.c_int64),
                ("Guid", GUID), ("ProcessorTime", ctypes.c_uint64)]


class EVENT_TRACE(ctypes.Structure):  # noqa: N801
    _fields_ = [("Header", EVENT_TRACE_HEADER), ("InstanceId", ctypes.c_uint32),
                ("ParentInstanceId", ctypes.c_uint32), ("ParentGuid", GUID), ("MofData", ctypes.c_void_p),
                ("MofLength", ctypes.c_uint32), ("ClientContext", ctypes.c_uint32)]


class SYSTEMTIME(ctypes.Structure):
    _fields_ = [(n, ctypes.c_uint16) for n in ("wYear", "wMonth", "wDayOfWeek", "wDay", "wHour", "wMinute",
                                                "wSecond", "wMilliseconds")]


class TIME_ZONE_INFORMATION(ctypes.Structure):  # noqa: N801
    _fields_ = [("Bias", ctypes.c_int32), ("StandardName", ctypes.c_wchar * 32), ("StandardDate", SYSTEMTIME),
                ("StandardBias", ctypes.c_int32), ("DaylightName", ctypes.c_wchar * 32),
                ("DaylightDate", SYSTEMTIME), ("DaylightBias", ctypes.c_int32)]


class TRACE_LOGFILE_HEADER(ctypes.Structure):  # noqa: N801
    _fields_ = [("BufferSize", ctypes.c_uint32), ("Version", ctypes.c_uint32), ("ProviderVersion", ctypes.c_uint32),
                ("NumberOfProcessors", ctypes.c_uint32), ("EndTime", ctypes.c_int64),
                ("TimerResolution", ctypes.c_uint32), ("MaximumFileSize", ctypes.c_uint32),
                ("LogFileMode", ctypes.c_uint32), ("BuffersWritten", ctypes.c_uint32), ("LogInstanceGuid", GUID),
                ("LoggerName", ctypes.c_void_p), ("LogFileName", ctypes.c_void_p),
                ("TimeZone", TIME_ZONE_INFORMATION), ("BootTime", ctypes.c_int64), ("PerfFreq", ctypes.c_int64),
                ("StartTime", ctypes.c_int64), ("ReservedFlags", ctypes.c_uint32), ("BuffersLost", ctypes.c_uint32)]


EVENT_RECORD_CALLBACK = ctypes.WINFUNCTYPE(None, ctypes.POINTER(EVENT_RECORD))


class EVENT_TRACE_LOGFILEW(ctypes.Structure):  # noqa: N801
    _fields_ = [("LogFileName", ctypes.c_wchar_p), ("LoggerName", ctypes.c_wchar_p), ("CurrentTime", ctypes.c_int64),
                ("BuffersRead", ctypes.c_uint32), ("ProcessTraceMode", ctypes.c_uint32),
                ("CurrentEvent", EVENT_TRACE), ("LogfileHeader", TRACE_LOGFILE_HEADER),
                ("BufferCallback", ctypes.c_void_p), ("BufferSize", ctypes.c_uint32), ("Filled", ctypes.c_uint32),
                ("EventsLost", ctypes.c_uint32), ("EventRecordCallback", EVENT_RECORD_CALLBACK),
                ("IsKernelTrace", ctypes.c_uint32), ("Context", ctypes.c_void_p)]


WNODE_FLAG_TRACED_GUID = 0x20000
EVENT_TRACE_REAL_TIME_MODE = 0x100
PROCESS_TRACE_MODE_REAL_TIME = 0x100
PROCESS_TRACE_MODE_EVENT_RECORD = 0x10000000
EVENT_TRACE_CONTROL_STOP = 1
INVALID_TRACE = (1 << 64) - 1


# ----------------------------------------------------------------- contagem
class FrameCounter:
    """Quadros por processo e por cadeia de imagens (swapchain), com a hora real de cada quadro (testável sem ETW).

    Um jogo pode ter mais de uma cadeia (HUD separado, D3D9 por cima de DXGI): o FPS é o da cadeia que mais desenha,
    como o PresentMon faz, em vez da soma de todas.
    """

    STALE = 2.0  # sem quadros por esse tempo: o processo parou de desenhar

    def __init__(self, keep: float = 5.0) -> None:
        self.lock = threading.Lock()
        self.frames: dict[tuple[int, int], deque] = {}
        self.keep = keep

    def add(self, pid: int, t: float, chain: int = 0) -> None:
        with self.lock:
            q = self.frames.get((pid, chain))
            if q is None:
                q = self.frames[(pid, chain)] = deque(maxlen=4000)
            if q and t < q[-1]:  # eventos fora de ordem entre buffers do ETW
                return
            q.append(t)

    def _main_chain(self, pid: int, now: float) -> list[float]:
        best: list[float] = []
        for (p, _c), q in self.frames.items():
            if p != pid or not q or now - q[-1] > self.STALE:
                continue
            ts = [t for t in q if q[-1] - t <= self.keep]
            if len(ts) > len(best):
                best = ts
        return best

    def stats(self, pid: int, now: float | None = None) -> dict | None:
        """{"fps", "frametime" (ms), "low1" (1% low, fps), "times" (últimos tempos de quadro em ms)}.

        A janela de 1 s termina no último quadro recebido (o ETW entrega em lotes; medir até "agora" contaria
        menos quadros do que o jogo desenhou)."""
        now = time.perf_counter() if now is None else now
        with self.lock:
            for k in [k for k, d in self.frames.items() if not d or now - d[-1] > self.keep]:
                self.frames.pop(k, None)  # processos/cadeias que pararam de desenhar
            ts = self._main_chain(pid, now)
        if len(ts) < 2:
            return None
        if _native is not None:
            r = _native.fps_stats(ts, WINDOW)
            if r is None:
                return None
            return {"fps": r[0], "frametime": r[1], "low1": r[2], "times": r[3]}
        end = ts[-1]
        recent = [t for t in ts if end - t <= WINDOW]
        if len(recent) < 2:
            return None
        fps = (len(recent) - 1) / max(1e-6, recent[-1] - recent[0])
        deltas = [(b - a) * 1000 for a, b in zip(ts, ts[1:]) if b > a]
        worst = sorted(deltas, reverse=True)[: max(1, len(deltas) // 100)]
        low1 = 1000 / (sum(worst) / len(worst)) if worst else fps
        return {"fps": fps, "frametime": 1000 / fps if fps else 0.0, "low1": min(low1, fps), "times": deltas[-120:]}

    def busiest(self) -> int | None:
        with self.lock:
            counts: dict[int, int] = {}
            for (p, _c), q in self.frames.items():
                counts[p] = max(counts.get(p, 0), len(q))
            return max(counts, key=counts.get, default=None)


_PARENTS: tuple[float, dict[int, int]] = (0.0, {})


def parent_map(max_age: float = 3.0) -> dict[int, int]:
    """pid -> pid do processo pai (lista de processos do Windows, em cache por alguns segundos)."""
    global _PARENTS
    now = time.monotonic()
    if now - _PARENTS[0] < max_age or sys.platform != "win32":
        return _PARENTS[1]

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                    ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD),
                    ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                    ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD), ("szExeFile", ctypes.c_wchar * 260)]

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    k.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    k.Process32FirstW.argtypes = k.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    out: dict[int, int] = {}
    snap = k.CreateToolhelp32Snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
    if snap and snap != wintypes.HANDLE(-1).value:
        e = PROCESSENTRY32W()
        e.dwSize = ctypes.sizeof(e)
        ok = k.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            out[int(e.th32ProcessID)] = int(e.th32ParentProcessID)
            ok = k.Process32NextW(snap, ctypes.byref(e))
        k.CloseHandle(snap)
    _PARENTS = (now, out)
    return out


def related(a: int, b: int, parents: dict[int, int] | None = None) -> bool:
    """Um dos processos descende do outro (jogo aberto por um iniciador, ex.: o launcher e o javaw do Minecraft)."""
    parents = parent_map() if parents is None else parents

    def ancestors(pid: int) -> set[int]:
        seen: set[int] = set()
        while pid and pid not in seen:
            seen.add(pid)
            pid = parents.get(pid, 0)
        return seen

    return a in ancestors(b) or b in ancestors(a)


def foreground_pid() -> int:
    if sys.platform != "win32":
        return 0
    user32 = ctypes.windll.user32
    pid = wintypes.DWORD(0)
    user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), ctypes.byref(pid))
    return int(pid.value)


def foreground_is_game() -> bool:
    """A janela da frente ocupa o monitor inteiro (tela cheia ou janela sem bordas) e não é a área de trabalho."""
    if sys.platform != "win32":
        return False
    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow()
    if not hwnd or hwnd in (user32.GetDesktopWindow(), user32.GetShellWindow()):
        return False
    cls = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(hwnd, cls, 64)
    if cls.value in ("Progman", "WorkerW", "Shell_TrayWnd"):
        return False

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                    ("dwFlags", wintypes.DWORD)]

    r = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    mi = MONITORINFO()
    mi.cbSize = ctypes.sizeof(MONITORINFO)
    user32.GetMonitorInfoW(user32.MonitorFromWindow(hwnd, 2), ctypes.byref(mi))
    m = mi.rcMonitor
    return r.left <= m.left and r.top <= m.top and r.right >= m.right and r.bottom >= m.bottom


def foreground_monitor() -> tuple[int, int] | None:
    """Canto superior esquerdo (pixels reais) do monitor onde está a janela da frente."""
    if sys.platform != "win32":
        return None

    class MONITORINFOEXW(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                    ("dwFlags", wintypes.DWORD), ("szDevice", ctypes.c_wchar * 32)]

    user32 = ctypes.windll.user32
    mi = MONITORINFOEXW()
    mi.cbSize = ctypes.sizeof(MONITORINFOEXW)
    if not user32.GetMonitorInfoW(user32.MonitorFromWindow(user32.GetForegroundWindow(), 2), ctypes.byref(mi)):
        return None
    return mi.rcMonitor.left, mi.rcMonitor.top


# ------------------------------------------------------------------ sessão
class FpsMonitor:
    """Sessão ETW em tempo real numa thread própria. ``error`` explica quando não deu para abrir."""

    def __init__(self) -> None:
        self.counter = FrameCounter()
        self.error = ""
        self._thread: threading.Thread | None = None
        self._handle = ctypes.c_uint64(0)
        self._trace = ctypes.c_uint64(INVALID_TRACE)
        self._cb = EVENT_RECORD_CALLBACK(self._on_event)
        self._ids = {}
        self.running = False
        freq = ctypes.c_int64(0)
        if sys.platform == "win32":
            ctypes.windll.kernel32.QueryPerformanceFrequency(ctypes.byref(freq))
        self._freq = float(freq.value or 10_000_000)

    def _on_event(self, rec) -> None:
        try:
            r = rec.contents
            h = r.EventHeader
            want = self._ids.get(bytes(h.ProviderId))
            if want is None or h.EventDescriptor.Id != want:
                return
            chain = flags = 0
            ud, n = r.UserData, r.UserDataLength
            if ud and n >= 4:  # pIDXGISwapChain/pSwapchain (ponteiro) e Flags
                ptr = 4 if h.Flags & 0x20 else 8  # EVENT_HEADER_FLAG_32_BIT_HEADER
                chain = (ctypes.c_uint32 if ptr == 4 else ctypes.c_uint64).from_address(ud).value
                if n >= ptr + 4:
                    flags = ctypes.c_uint32.from_address(ud + ptr).value
            if flags & 0x1:  # DXGI_PRESENT_TEST: o jogo só testou, não desenhou um quadro
                return
            # hora real do quadro (relógio QPC da sessão, o mesmo do perf_counter), não a hora em que o lote chegou
            self.counter.add(int(h.ProcessId), h.TimeStamp / self._freq, chain)
        except Exception:  # o callback nunca pode levantar exceção dentro do ETW
            pass

    def _props(self) -> ctypes.Array:
        size = ctypes.sizeof(EVENT_TRACE_PROPERTIES) + 1024
        buf = ctypes.create_string_buffer(size)
        p = EVENT_TRACE_PROPERTIES.from_buffer(buf)
        p.Wnode.BufferSize = size
        p.Wnode.Flags = WNODE_FLAG_TRACED_GUID
        p.Wnode.ClientContext = 1  # relógio QPC
        p.LogFileMode = EVENT_TRACE_REAL_TIME_MODE
        p.LoggerNameOffset = ctypes.sizeof(EVENT_TRACE_PROPERTIES)
        p.FlushTimer = 1
        return buf

    def start(self) -> bool:
        if self.running:
            return True
        if sys.platform != "win32":
            self.error = "só no Windows"
            return False
        adv = ctypes.windll.advapi32
        adv.ControlTraceW(ctypes.c_uint64(0), SESSION, self._props(), EVENT_TRACE_CONTROL_STOP)  # sessão velha
        props = self._props()
        rc = adv.StartTraceW(ctypes.byref(self._handle), SESSION, props)
        if rc != 0:
            self.error = ("precisa abrir o Syntra como administrador" if rc == 5 else
                          f"o Windows recusou a medição de FPS (erro {rc})")
            log.warning("FPS: StartTrace falhou (%d)", rc)
            return False
        for text, eid in PRESENT_IDS.items():
            g = GUID.parse(text)
            self._ids[bytes(g)] = eid
            rc = adv.EnableTraceEx2(self._handle, ctypes.byref(g), 1, 4, ctypes.c_uint64(0), ctypes.c_uint64(0),
                                    0, None)
            if rc != 0:
                log.warning("FPS: provedor %s não ligou (%d)", text, rc)
        lf = EVENT_TRACE_LOGFILEW()
        lf.LoggerName = SESSION
        lf.ProcessTraceMode = PROCESS_TRACE_MODE_REAL_TIME | PROCESS_TRACE_MODE_EVENT_RECORD
        lf.EventRecordCallback = self._cb
        adv.OpenTraceW.restype = ctypes.c_uint64
        self._trace = ctypes.c_uint64(adv.OpenTraceW(ctypes.byref(lf)))
        if self._trace.value == INVALID_TRACE:
            self.error = f"não foi possível abrir a sessão de FPS (erro {ctypes.GetLastError()})"
            self.stop()
            return False
        self._lf = lf  # o Windows guarda o ponteiro do callback: precisa continuar vivo

        def run():
            rc = adv.ProcessTrace(ctypes.byref(self._trace), 1, None, None)
            if rc not in (0, 1223):  # 1223 = cancelada no stop()
                log.warning("FPS: ProcessTrace terminou (%d)", rc)
            self.running = False

        self.running, self.error = True, ""
        self._thread = threading.Thread(target=run, name="fps-etw", daemon=True)
        self._thread.start()
        log.info("FPS: medição ligada (ETW, sem injeção)")
        return True

    def stop(self) -> None:
        if sys.platform != "win32":
            return
        adv = ctypes.windll.advapi32
        if self._trace.value != INVALID_TRACE:
            adv.CloseTrace(self._trace)
            self._trace = ctypes.c_uint64(INVALID_TRACE)
        adv.ControlTraceW(ctypes.c_uint64(0), SESSION, self._props(), EVENT_TRACE_CONTROL_STOP)
        self.running = False

    def current(self) -> tuple[int, dict | None]:
        """(processo, estatísticas) do jogo em primeiro plano; se ele não desenha, o que mais desenha."""
        pid = foreground_pid()
        st = self.counter.stats(pid)
        if st is None:
            # O jogo da frente não manda quadros que o ETW enxergue (ex.: OpenGL do Minecraft Java em janela). Só vale
            # outro processo se for da mesma família (launcher <-> jogo); antes valia o que mais desenhasse, e o
            # overlay mostrava o FPS do navegador ou do Discord como se fosse do jogo.
            other = self.counter.busiest()
            if other is not None and other != pid and related(pid, other):
                return other, self.counter.stats(other)
        return pid, st
