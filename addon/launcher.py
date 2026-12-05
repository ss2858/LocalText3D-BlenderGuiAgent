"""Locate the LocalText3D project folder and start its helper processes."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path


def _state_dir() -> Path:
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "localtext3d"


def marker_path() -> Path:
    return _state_dir() / "project_root.txt"


def is_project(path: Path) -> bool:
    worker = (path / "START.bat").is_file() and (path / "scripts" / "run_all.py").is_file()
    sidecar = (path / "agent" / "__main__.py").is_file() and (path / "scripts" / "setup_agent.py").is_file()
    return worker or sidecar


def _candidate_dirs() -> list[Path]:
    candidates: list[Path] = []
    env = os.environ.get("LOCALTEXT3D_ROOT", "").strip()
    if env:
        candidates.append(Path(env))
    try:
        marker = marker_path()
        if marker.is_file():
            text = marker.read_text(encoding="utf-8", errors="replace").strip().strip('"')
            if text:
                candidates.append(Path(text))
    except OSError:
        pass
    here = Path(__file__).resolve()
    candidates.extend([here.parent.parent, here.parent.parent.parent])
    cwd = Path.cwd()
    candidates.append(cwd)
    candidates.extend(list(cwd.parents)[:3])
    home = Path.home()
    for base in (home / "Downloads", home / "Desktop", home / "Documents"):
        if not base.is_dir():
            continue
        candidates.append(base)
        try:
            children = list(base.iterdir())
        except OSError:
            continue
        for child in children:
            if not child.is_dir() or not child.name.lower().startswith("localtext3d"):
                continue
            candidates.append(child)
            try:
                for sub in child.iterdir():
                    if sub.is_dir() and sub.name.lower().startswith("localtext3d"):
                        candidates.append(sub)
            except OSError:
                pass
    return candidates


def find_project_root(configured: str = "") -> Path | None:
    candidates: list[Path] = []
    if configured.strip():
        candidates.append(Path(configured).expanduser())
    candidates.extend(_candidate_dirs())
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
    if os.name == "nt":
        return _spawn(["cmd.exe", "/c", str(bat)], root)
    return _spawn([str(bat)], root)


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
