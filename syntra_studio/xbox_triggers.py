"""Vibração dos gatilhos do controle Xbox One / Series ("impulse triggers").

O XInput só tem os dois motores do corpo. Os motores dos gatilhos só são acessíveis pela API
Windows.Gaming.Input (``GamepadVibration.LeftTrigger/RightTrigger``). Ela é de WinRT; o Windows PowerShell
consegue usá-la, então um PowerShell escondido fica esperando comandos de uma linha: ``<índice> <motor
esquerdo> <motor direito> <gatilho esquerdo> <gatilho direito>`` (0 a 1). Só liga quando alguém pede.
"""
from __future__ import annotations

import logging
import subprocess
import sys
import threading

log = logging.getLogger(__name__)

SCRIPT = r"""
$ErrorActionPreference = 'SilentlyContinue'
$null = [Windows.Gaming.Input.Gamepad, Windows.Gaming.Input, ContentType=WindowsRuntime]
$inv = [Globalization.CultureInfo]::InvariantCulture
while (($line = [Console]::In.ReadLine()) -ne $null) {
  $p = $line.Split(' ')
  if ($p.Count -lt 5) { continue }
  $pads = [Windows.Gaming.Input.Gamepad]::Gamepads
  $i = [int]$p[0]
  if ($pads.Count -le $i) { [Console]::Out.WriteLine('sem-controle'); [Console]::Out.Flush(); continue }
  $v = New-Object Windows.Gaming.Input.GamepadVibration
  $v.LeftMotor = [double]::Parse($p[1], $inv); $v.RightMotor = [double]::Parse($p[2], $inv)
  $v.LeftTrigger = [double]::Parse($p[3], $inv); $v.RightTrigger = [double]::Parse($p[4], $inv)
  $pads[$i].Vibration = $v
  [Console]::Out.WriteLine('ok'); [Console]::Out.Flush()
}
"""


def command_line(index: int, left: float, right: float, lt: float, rt: float) -> str:
    def f(v: float) -> str:
        return f"{max(0.0, min(1.0, float(v))):.3f}"

    return f"{int(index)} {f(left)} {f(right)} {f(lt)} {f(rt)}\n"


class TriggerRumble:
    def __init__(self) -> None:
        self._proc: subprocess.Popen | None = None
        self._lock = threading.Lock()
        self.last = ""

    def _start(self) -> subprocess.Popen | None:
        if sys.platform != "win32":
            return None
        if self._proc is not None and self._proc.poll() is None:
            return self._proc
        try:
            self._proc = subprocess.Popen(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", SCRIPT],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                encoding="utf-8", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError as exc:
            log.warning("vibração dos gatilhos indisponível: %s", exc)
            self._proc = None
        return self._proc

    def send(self, index: int, left: float, right: float, lt: float, rt: float) -> str:
        """Devolve "ok", "sem-controle" ou "erro". Bloqueia por poucos ms: chamar fora da interface."""
        with self._lock:
            proc = self._start()
            if proc is None or proc.stdin is None or proc.stdout is None:
                self.last = "erro"
                return "erro"
            try:
                proc.stdin.write(command_line(index, left, right, lt, rt))
                proc.stdin.flush()
                self.last = proc.stdout.readline().strip() or "erro"
            except (OSError, ValueError):
                self._proc = None
                self.last = "erro"
            return self.last

    def close(self) -> None:
        with self._lock:
            proc, self._proc = self._proc, None
        if proc is not None and proc.poll() is None:
            try:
                proc.stdin.close()
                proc.terminate()
            except OSError:
                pass
