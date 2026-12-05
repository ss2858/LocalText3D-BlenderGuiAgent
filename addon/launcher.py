"""Locate the LocalText3D project folder and start its helper processes."""

from __future__ import annotations

import os
import subprocess
from contextlib import suppress
from pathlib import Path


class WorkerAlreadyStarting(RuntimeError):
    def __init__(self, pid: int | None = None):
        self.pid = pid
        message = "START.bat is already running"
        if pid:
            message += f" (PID {pid})"
        super().__init__(message)


def _state_dir() -> Path:
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "localtext3d"


def marker_path() -> Path:
    return _state_dir() / "project_root.txt"


def lock_path() -> Path:
    return _state_dir() / "worker_start.pid"


def is_project(path: Path) -> bool:
    worker = (path / "START.bat").is_file() and (path / "scripts" / "run_all.py").is_file()
    sidecar = (path / "agent" / "__main__.py").is_file() and (path / "scripts" / "setup_agent.py").is_file()
    return worker or sidecar


def find_project_root(configured: str = "") -> Path | None:
    candidates: list[Path] = []
    if configured.strip():
        candidates.append(Path(configured).expanduser())
    env = os.environ.get("LOCALTEXT3D_ROOT", "").strip()
    if env:
        candidates.append(Path(env).expanduser())
    try:
        marker = marker_path()
        if marker.is_file():
            text = marker.read_text(encoding="utf-8", errors="replace").strip().strip('"')
            if text:
                candidates.append(Path(text))
    except OSError:
        pass
    # A source checkout can find the project next to this add-on. Do not scan
    # Downloads/Desktop; the saved preference or START.bat marker is the source
    # of truth for an installed add-on.
    here = Path(__file__).resolve()
    candidates.append(here.parent.parent)

    seen: set[Path] = set()
    for candidate in candidates:
        try:
            resolved = candidate.resolve()
        except OSError:
            continue
        if resolved in seen:
            continue
        seen.add(resolved)
        if is_project(resolved):
            return resolved
    return None


_KERNEL32 = None
if os.name == "nt":
    import ctypes

    _KERNEL32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _KERNEL32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    _KERNEL32.OpenProcess.restype = ctypes.c_void_p
    _KERNEL32.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
    _KERNEL32.GetExitCodeProcess.restype = ctypes.c_int
    _KERNEL32.CloseHandle.argtypes = [ctypes.c_void_p]
    _KERNEL32.CloseHandle.restype = ctypes.c_int


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        handle = _KERNEL32.OpenProcess(0x1000, 0, pid)
        if not handle:
            return False
        try:
            code = ctypes.c_uint32()
            if not _KERNEL32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return False
            return code.value == 259
        finally:
            _KERNEL32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _read_lock_pid() -> int | None:
    try:
        text = lock_path().read_text(encoding="ascii", errors="ignore").strip()
    except OSError:
        return None
    try:
        return int(text)
    except ValueError:
        return None


def worker_start_alive() -> bool:
    pid = _read_lock_pid()
    return pid is not None and _pid_alive(pid)


def _claim_lock() -> None:
    """Atomically take the worker-start lock or report a live owner."""
    path = lock_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    for _ in range(2):
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            pid = _read_lock_pid()
            if pid is not None and _pid_alive(pid):
                raise WorkerAlreadyStarting(pid)
            with suppress(OSError):
                path.unlink()
            continue
        with os.fdopen(fd, "w", encoding="ascii") as handle:
            handle.write(str(os.getpid()))
        return
    raise WorkerAlreadyStarting()


def _write_lock(pid: int) -> None:
    path = lock_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    temp.write_text(str(pid), encoding="ascii")
    os.replace(temp, path)


def _clear_lock() -> None:
    with suppress(OSError):
        lock_path().unlink()


def _spawn(command: list[str], cwd: Path) -> subprocess.Popen:
    kwargs: dict[str, object] = {}
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
    else:
        kwargs["start_new_session"] = True
    return subprocess.Popen(command, cwd=str(cwd), **kwargs)


def start_worker(root: Path) -> subprocess.Popen:
    bat = root / "START.bat"
    if not bat.is_file():
        raise FileNotFoundError(f"START.bat not found in {root}")
    _claim_lock()
    try:
        if os.name == "nt":
            proc = _spawn(["cmd.exe", "/c", str(bat)], root)
        else:
            proc = _spawn([str(bat)], root)
    except BaseException:
        _clear_lock()
        raise
    try:
        _write_lock(proc.pid)
    except OSError:
        # Keep the claimed lock (our PID is still alive) rather than risk a
        # second START.bat if the final lock write fails.
        pass
    return proc


def start_sidecar(root: Path) -> subprocess.Popen:
    py = root / ".venv-agent" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if py.is_file():
        return _spawn([str(py), "-m", "agent", "serve"], root)
    bat = root / "Start GUI Agent.bat"
    if not bat.is_file():
        raise FileNotFoundError(f"Start GUI Agent.bat not found in {root}")
    if os.name == "nt":
        return _spawn(["cmd.exe", "/c", str(bat)], root)
    return _spawn([str(bat)], root)
