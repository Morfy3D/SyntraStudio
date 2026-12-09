"""Diagnóstico de consumo: quanto de CPU cada thread do app gasta (só Windows).

Fica desligado. Aberto com ``--medir``, o app anota no registro, depois de um minuto, o que cada parte
gastou. Threads do Python aparecem pelo nome; as nativas, pela DLL onde começaram.
"""
from __future__ import annotations

import ctypes
import logging
import os
import sys
import threading
from ctypes import wintypes

log = logging.getLogger(__name__)


class _ThreadEntry(ctypes.Structure):
    _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ThreadID", wintypes.DWORD),
                ("th32OwnerProcessID", wintypes.DWORD), ("tpBasePri", wintypes.LONG),
                ("tpDeltaPri", wintypes.LONG), ("dwFlags", wintypes.DWORD)]


def _api():
    k = ctypes.WinDLL("kernel32")
    k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    k.Thread32First.argtypes = k.Thread32Next.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
    k.OpenThread.restype = wintypes.HANDLE
    k.OpenThread.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k.GetThreadTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    k.GetModuleHandleExW.argtypes = [wintypes.DWORD, ctypes.c_void_p, ctypes.POINTER(wintypes.HMODULE)]
    k.GetModuleFileNameW.argtypes = [wintypes.HMODULE, wintypes.LPWSTR, wintypes.DWORD]
    return k


def _thread_ids(k) -> list[int]:
    snap = k.CreateToolhelp32Snapshot(0x4, 0)
    entry = _ThreadEntry(dwSize=ctypes.sizeof(_ThreadEntry))
    out = []
    try:
        ok = k.Thread32First(snap, ctypes.byref(entry))
        while ok:
            if entry.th32OwnerProcessID == os.getpid():
                out.append(entry.th32ThreadID)
            ok = k.Thread32Next(snap, ctypes.byref(entry))
    finally:
        k.CloseHandle(snap)
    return out


def _start_module(k, handle) -> str:
    """Nome da DLL onde a thread começou."""
    try:
        query = ctypes.WinDLL("ntdll").NtQueryInformationThread
        query.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.ULONG, ctypes.c_void_p]
        address = ctypes.c_void_p()
        if query(handle, 9, ctypes.byref(address), ctypes.sizeof(address), None):  # endereço inicial
            return "?"
        module = wintypes.HMODULE()
        if not k.GetModuleHandleExW(0x4 | 0x2, address, ctypes.byref(module)):  # pelo endereço, sem segurar
            return "?"
        name = ctypes.create_unicode_buffer(520)
        k.GetModuleFileNameW(module, name, len(name))
        return os.path.basename(name.value) or "?"
    except OSError:
        return "?"


def snapshot() -> dict[int, tuple[float, str]]:
    """{id da thread: (segundos de CPU usados até agora, nome)}."""
    if sys.platform != "win32":
        return {}
    k = _api()
    names = {t.native_id: t.name for t in threading.enumerate()}
    out = {}
    for tid in _thread_ids(k):
        handle = k.OpenThread(0x40, False, tid)  # THREAD_QUERY_INFORMATION
        if not handle:
            continue
        try:
            times = [wintypes.FILETIME() for _ in range(4)]
            if k.GetThreadTimes(handle, *[ctypes.byref(t) for t in times]):
                used = sum((t.dwHighDateTime << 32 | t.dwLowDateTime) for t in times[2:]) / 1e7
                out[tid] = (used, names.get(tid) or f"nativa: {_start_module(k, handle)}")
        finally:
            k.CloseHandle(handle)
    return out


def report(before: dict, after: dict, seconds: float, top: int = 10) -> str:
    """Texto com as que mais gastaram no intervalo, em % de um núcleo."""
    used = {tid: cpu - before.get(tid, (0.0, ""))[0] for tid, (cpu, _name) in after.items()}
    ranked = sorted(used, key=used.get, reverse=True)[:top]
    lines = [f"consumo em {seconds:.0f} s: {sum(used.values()) / seconds * 100:.1f}% de um núcleo, {len(after)} threads"]
    lines += [f"  {used[t] / seconds * 100:5.1f}%  {after[t][1]}" for t in ranked]
    return "\n".join(lines)


def watch(seconds: float = 40.0, after: float = 60.0, rounds: int = 3) -> None:
    """Anota o consumo no registro algumas vezes depois de o app assentar."""
    wait = threading.Event().wait

    def run() -> None:
        wait(after)
        for _ in range(rounds):
            before = snapshot()
            wait(seconds)
            log.info(report(before, snapshot(), seconds))

    threading.Thread(target=run, name="medidor", daemon=True).start()
