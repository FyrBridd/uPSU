# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Runs KiCad 10's command line or its Python: natively if installed, otherwise in Docker.

In Docker the repository, the working folder and any folder named by the caller
are mounted at their own paths, so absolute paths mean the same on both sides.
Each run gets its own settings folder holding KiCad's standard library tables,
so that ERC checks symbols and footprints against KiCad's libraries without
touching the user's own KiCad settings. Tables beside the sheet (a project's
sym-lib-table and fp-lib-table) are added to them, because KiCad reads those
only when the sheet has a project file of its own name.
"""
import functools
import json
import os
import pathlib
import re
import shutil
import subprocess
import tempfile
from typing import NamedTuple

ROOT = pathlib.Path(__file__).resolve().parents[2]
IMAGE = "kicad/kicad:10.0"
SHARE = "/usr/share/kicad"   # KiCad's libraries and templates, natively and in the image
CACHE = ROOT / "build" / "kicad"
TABLES = ("sym-lib-table", "fp-lib-table")


class KicadError(Exception):
    pass


class Violation(NamedTuple):
    type: str
    severity: str
    description: str
    where: str          # the items involved, with their sheet and position in mm


@functools.cache
def _native_version() -> str:
    """Major.minor of an installed kicad-cli, or "" if there is none."""
    exe = shutil.which("kicad-cli")
    version = subprocess.run([exe, "version"], capture_output=True, text=True).stdout.strip() if exe else ""
    return ".".join(version.split(".")[:2]) if re.match(r"\d+\.\d+", version) else ""


def native() -> bool:
    """True if a kicad-cli of version 10 or later is installed."""
    return bool(_native_version()) and int(_native_version().split(".")[0]) >= 10


def _exec(command: list[str], cwd: pathlib.Path, folders=(), env: dict | None = None) -> str:
    cwd = pathlib.Path(cwd).resolve()
    env = env or {}
    if not native():
        mounts = {ROOT, cwd, *(pathlib.Path(f).resolve() for f in folders)}
        mounts = sorted(m for m in mounts if not any(m != p and m.is_relative_to(p) for p in mounts))
        command = ["docker", "run", "--rm", "--network", "none", "--cpus", "2", "--user", f"{os.getuid()}:{os.getgid()}",
                   "-e", "HOME=/tmp", *(a for k, v in env.items() for a in ("-e", f"{k}={v}")),
                   *(a for m in mounts for a in ("-v", f"{m}:{m}")), "-w", str(cwd), IMAGE, *command]
        env = {}
    done = subprocess.run(command, cwd=cwd, capture_output=True, text=True, env={**os.environ, **env})
    if done.returncode:
        raise KicadError(f"{' '.join(command)} failed:\n{done.stdout}{done.stderr}")
    return done.stdout


def _run(command: list[str], cwd: pathlib.Path, *folders: pathlib.Path, libraries: set | None = None) -> str:
    """Runs with a settings folder of its own that holds KiCad's library tables and those in cwd.
    libraries: the only ones of KiCad's to list; ERC takes seconds longer with all of them."""
    cwd = pathlib.Path(cwd).resolve()
    with tempfile.TemporaryDirectory() as config:
        # KiCad reads its settings from a folder named after its version, inside KICAD_CONFIG_HOME
        tables = pathlib.Path(config) / (_native_version() if native() else IMAGE.split(":")[1])
        tables.mkdir()
        for name in TABLES:
            text = shared(f"template/{name}").read_text()
            if libraries is not None:   # KiCad writes each library on a line of its own
                text = "\n".join(line for line in text.splitlines()
                                 if not line.strip().startswith("(lib ") or re.search(r'\(name "([^"]*)"\)', line)[1] in libraries) + "\n"
            own = (cwd / name).read_text() if (cwd / name).exists() else ""
            if "(lib" in own:
                text = text[:text.rindex(")")] + own[own.index("(lib"):own.rindex(")")].replace("${KIPRJMOD}", str(cwd)) + ")\n"
            (tables / name).write_text(text)
        return _exec(command, cwd, (*folders, config), {"KICAD_CONFIG_HOME": config})


def cli(*args: str, cwd: pathlib.Path, mount: tuple = ()) -> str:
    """kicad-cli; returns what it prints. mount: other folders it reads or writes."""
    return _run(["kicad-cli", *map(str, args)], cwd, *mount)


def script(path: pathlib.Path, *args: str, cwd: pathlib.Path) -> str:
    """A Python script that may import pcbnew; returns what it prints."""
    path = pathlib.Path(path).resolve()
    return _run(["python3", str(path), *map(str, args)], cwd, path.parent)


def sheets(sheet: pathlib.Path) -> list[pathlib.Path]:
    """The sheet and every sheet below it. Raises FileNotFoundError if any is missing: KiCad would leave it out silently."""
    found, todo = [], [(pathlib.Path(sheet).resolve(), None)]
    while todo:
        path, parent = todo.pop()
        if not path.exists():
            raise FileNotFoundError(f"{path} is missing" + (f", named in {parent}" if parent else ""))
        if path in found:
            continue
        found.append(path)
        # KiCad takes a sheet's file name relative to the sheet that contains it
        todo += [(path.parent / name.replace('\\"', '"'), path)
                 for name in re.findall(r'\(property\s+"Sheetfile"\s+"((?:[^"\\]|\\.)*)"', path.read_text())]
    return found


def erc(sheet: pathlib.Path) -> list[Violation]:
    """Every ERC message, of every severity, as KiCad reports it."""
    sheet = pathlib.Path(sheet).resolve()
    text = "".join(path.read_text() for path in sheets(sheet))
    used = set(re.findall(r'\(lib_id\s+"([^":]+):', text)) | set(re.findall(r'\(property\s+"Footprint"\s+"([^":]+):', text))
    with tempfile.TemporaryDirectory() as out:
        report = pathlib.Path(out) / "erc.json"
        _run(["kicad-cli", "sch", "erc", "--severity-all", "--format", "json", "-o", str(report), sheet.name], sheet.parent, out,
             libraries=used)
        found = json.loads(report.read_text())
    return [Violation(v["type"], v["severity"], v["description"],
                      "; ".join(f"{s['path']}: {i['description']} at ({i['pos']['x']:g}, {i['pos']['y']:g})" for i in v["items"]))
            for s in found["sheets"] for v in s["violations"]]


def symbols(lib: str) -> pathlib.Path:
    """KiCad's own symbol library."""
    return shared(f"symbols/{lib}.kicad_sym")


def shared(name: str) -> pathlib.Path:
    """A file of KiCad's, such as symbols/Device.kicad_sym. From Docker it is copied once into build/kicad."""
    if native():
        return pathlib.Path(SHARE) / name
    path = CACHE / name
    if not path.exists():
        text = _exec(["cat", f"{SHARE}/{name}"], ROOT)
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_suffix(f".{os.getpid()}")
        part.write_text(text)
        part.replace(path)  # whole or not at all, even with several test workers
    return path
