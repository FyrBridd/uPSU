# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Runs ngspice circuits and returns checked results.

ngspice exits with status 0 even when a run fails, so every caller must go
through run(), which raises SimError for any run it cannot trust.
"""
import hashlib
import math
import os
import pathlib
import re
import resource
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent
CIRCUITS = ROOT / "simulation" / "circuits"
MODELS = ROOT / "simulation" / "models"
COSIM = ROOT / "simulation" / "cosim"
CTRL = ROOT / "firmware" / "ctrl"
BUILD = ROOT / "build"
SEED = "1"                  # the ADC noise's seed (models/adc.inc)
NGSPICE = os.environ.get("NGSPICE", "ngspice")
NGSPICE_SRC = os.environ.get("NGSPICE_SRC", "/usr/share/ngspice/scripts/src")

FAILURES = ("aborted", "failed!", "timestep too small", "singular matrix",
            "fatal error", "failed to load", "no such vector")
NUMBER = r"[-+]?(?:nan|inf|\d[\d.]*(?:e[-+]?\d+)?)"


def note(name: str, value: float) -> None:
    """Keeps a measured value for the results report. The tests replace this."""


class SimError(Exception):
    """The simulation did not produce a result that can be trusted."""


@dataclass
class Result:
    meas: dict[str, float] = field(default_factory=dict)
    log: dict[str, np.ndarray] = field(default_factory=dict)
    waves: dict[str, np.ndarray] = field(default_factory=dict)


def compile_library(name: str, sources: list[pathlib.Path], includes: list[pathlib.Path]) -> pathlib.Path:
    """Compiles C sources to a shared library, reusing one with identical contents."""
    headers = sorted(p for d in includes if d.is_relative_to(ROOT) for p in d.glob("*.h"))
    digest = hashlib.sha256(b"".join(p.read_bytes() for p in [*sources, *headers])).hexdigest()[:12]
    lib = BUILD / f"{name}-{digest}.so"
    if lib.exists():
        return lib
    BUILD.mkdir(exist_ok=True)
    part = BUILD / f"{lib.name}.{os.getpid()}"
    cmd = ["gcc", "-std=gnu11", "-O2", "-shared", "-fPIC", "-Wall", "-Wextra", "-Werror",
           "-Wno-unused-parameter", *[f"-I{d}" for d in includes], "-o", str(part), *map(str, sources), "-lm"]
    done = subprocess.run(cmd, capture_output=True, text=True)
    if done.returncode:
        raise SimError(f"cannot compile {name}:\n{done.stderr}")
    os.replace(part, lib)
    return lib


def build_shim(name: str) -> pathlib.Path:
    sources = [COSIM / f"{name}.c", *sorted(CTRL.glob("*.c"))]
    return compile_library(name, sources, [CTRL, COSIM, pathlib.Path(NGSPICE_SRC)])


def _fill(text: str, values: dict) -> str:
    for key, value in values.items():
        text = text.replace(f"@{key}@", str(value))
    missing = sorted(set(re.findall(r"@(\w+)@", text)))
    if missing:
        raise SimError(f"no value given for: {', '.join(missing)}")
    return text


def _table(path: pathlib.Path, delimiter: str | None) -> dict[str, np.ndarray]:
    if not path.exists():
        return {}
    with path.open() as f:
        names = [n.strip() for n in f.readline().split(delimiter)]
        data = np.loadtxt(f, delimiter=delimiter, ndmin=2)
    return {n: data[:, i] for i, n in enumerate(names)}


def save_line(netlist: str) -> str:
    """A save command for the signals named in the control block. Without one,
    ngspice keeps every node at every step, which is gigabytes for a long run."""
    control = netlist.lower().partition(".control")[2]
    names = {f"{kind}({name.strip()})" for kind, args in re.findall(r"\b([vi])\(([^()]*)\)", control)
             for name in args.split(",")}
    return "save " + " ".join(sorted(names))


def _limit(memory_mb: int):
    def apply():
        resource.setrlimit(resource.RLIMIT_AS, (memory_mb << 20, memory_mb << 20))
        os.nice(10)
    return apply


def run(circuit: str, shim: str | None, params: dict | None = None,
        script: list[str] | None = None, timeout_s: int = 1800, memory_mb: int = 2048) -> Result:
    """Runs simulation/circuits/<circuit>.cir.

    Placeholders written @name@ are filled from params. A shim writes its log
    to shim.csv, and a circuit may write waveforms to waves.txt with wrdata.
    ngspice runs at low priority and fails if it needs more than memory_mb.
    """
    values = {"models": MODELS, **(params or {})}
    if shim:
        values["shim"] = "./shim.so"  # ngspice may lower-case the path, so keep it short and local
    values.setdefault("script", " ".join(f'"{s}"' for s in script or ["none"]))
    # the ADC's noise (models/adc.inc): SEED unless a test gives its own, or UPSU_SEED for a study of seeds
    values.setdefault("seed", os.environ.get("UPSU_SEED", SEED))
    netlist = _fill((CIRCUITS / f"{circuit}.cir").read_text(), values)

    netlist = re.sub(r"^run$", f"{save_line(netlist)}\nrun", netlist, count=1, flags=re.M)

    work = pathlib.Path(tempfile.mkdtemp(prefix="sim-"))
    try:
        (work / "circuit.cir").write_text(netlist)
        if shim:
            (work / "shim.so").symlink_to(build_shim(shim))
        try:
            done = subprocess.run([NGSPICE, "-b", "circuit.cir"], cwd=work, text=True, timeout=timeout_s,
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT, errors="replace",
                                  preexec_fn=_limit(memory_mb),
                                  env={**os.environ, "OMP_NUM_THREADS": "1"})
        except subprocess.TimeoutExpired as e:
            raise SimError(f"{circuit}: no result after {timeout_s} s") from e
        result = _check(circuit, netlist, done.stdout, done.returncode, work)
        for name, value in result.meas.items():
            note(name, value)
        return result
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _check(circuit: str, netlist: str, output: str, status: int, work: pathlib.Path) -> Result:
    tail = "\n".join(output.splitlines()[-40:])
    lowered = output.lower()
    found = [f for f in FAILURES if f in lowered]
    if status or found:
        raise SimError(f"{circuit}: {', '.join(found) or f'exit status {status}'}\n{tail}")

    meas = {m[1].lower(): float(m[2]) for m in
            re.finditer(rf"^\s*(\w+)\s+=\s+({NUMBER})\b", output, re.M | re.I)}
    wanted = re.findall(r"^\s*meas\s+\w+\s+(\w+)", netlist, re.M | re.I)
    wanted += re.findall(r"^\s*print\s+(\w+)\s*$", netlist, re.M | re.I)
    for name in (w.lower() for w in wanted):
        if not math.isfinite(meas.get(name, math.nan)):
            raise SimError(f"{circuit}: measurement {name} has no finite value\n{tail}")
    return Result(meas, _table(work / "shim.csv", ","), _table(work / "waves.txt", None))
