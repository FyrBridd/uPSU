# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Runs KiCad 10's command line or its Python: natively if installed, otherwise in Docker.

In Docker the repository, the working folder and any folder named by the caller
are mounted at their own paths, so absolute paths mean the same on both sides.
"""
import functools
import json
import os
import pathlib
import shutil
import subprocess
import tempfile
from typing import NamedTuple

ROOT = pathlib.Path(__file__).resolve().parents[2]
IMAGE = "kicad/kicad:10.0"
SYMBOLS = "/usr/share/kicad/symbols"
CACHE = ROOT / "build" / "kicad"


class KicadError(Exception):
    pass


class Violation(NamedTuple):
    type: str
    severity: str
    description: str
    where: str          # the items involved, with their sheet and position in mm


@functools.cache
def native() -> bool:
    """True if a kicad-cli of version 10 or later is installed."""
    exe = shutil.which("kicad-cli")
    if not exe:
        return False
    version = subprocess.run([exe, "version"], capture_output=True, text=True).stdout
    return version.split(".")[0].isdigit() and int(version.split(".")[0]) >= 10


def _run(command: list[str], cwd: pathlib.Path, *folders: pathlib.Path) -> str:
    cwd = pathlib.Path(cwd).resolve()
    if not native():
        mounts = {ROOT, cwd, *(pathlib.Path(f).resolve() for f in folders)}
        mounts = sorted(m for m in mounts if not any(m != p and m.is_relative_to(p) for p in mounts))
        command = ["docker", "run", "--rm", "--network", "none", "--cpus", "2", "--user", f"{os.getuid()}:{os.getgid()}",
                   "-e", "HOME=/tmp", *(a for m in mounts for a in ("-v", f"{m}:{m}")), "-w", str(cwd), IMAGE, *command]
    done = subprocess.run(command, cwd=cwd, capture_output=True, text=True)
    if done.returncode:
        raise KicadError(f"{' '.join(command)} failed:\n{done.stdout}{done.stderr}")
    return done.stdout


def cli(*args: str, cwd: pathlib.Path, mount: tuple = ()) -> str:
    """kicad-cli; returns what it prints. mount: other folders it reads or writes."""
    return _run(["kicad-cli", *map(str, args)], cwd, *mount)


def script(path: pathlib.Path, *args: str, cwd: pathlib.Path) -> str:
    """A Python script that may import pcbnew; returns what it prints."""
    path = pathlib.Path(path).resolve()
    return _run(["python3", str(path), *map(str, args)], cwd, path.parent)


def erc(sheet: pathlib.Path) -> list[Violation]:
    """Every ERC message, of every severity, as KiCad reports it."""
    sheet = pathlib.Path(sheet).resolve()
    with tempfile.TemporaryDirectory() as out:
        report = pathlib.Path(out) / "erc.json"
        cli("sch", "erc", "--severity-all", "--format", "json", "-o", report, sheet.name, cwd=sheet.parent, mount=(out,))
        found = json.loads(report.read_text())
    return [Violation(v["type"], v["severity"], v["description"],
                      "; ".join(f"{s['path']}: {i['description']} at ({i['pos']['x']:g}, {i['pos']['y']:g})" for i in v["items"]))
            for s in found["sheets"] for v in s["violations"]]


def symbols(lib: str) -> pathlib.Path:
    """KiCad's own symbol library. From Docker it is copied once into build/kicad."""
    if native():
        return pathlib.Path(os.environ.get("KICAD10_SYMBOL_DIR", SYMBOLS)) / f"{lib}.kicad_sym"
    path = CACHE / "symbols" / f"{lib}.kicad_sym"
    if not path.exists():
        text = _run(["cat", f"{SYMBOLS}/{lib}.kicad_sym"], ROOT)
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_suffix(f".{os.getpid()}")
        part.write_text(text)
        part.replace(path)  # whole or not at all, even with several test workers
    return path
