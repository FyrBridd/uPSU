# μPSU

An open source, micro-sized triple bench power supply with three isolated outputs, powered from USB-C and controlled from a PC, in roughly the footprint of a mid-range PicoScope.

- Channels 1 and 2: 0–30 V at up to 1.5 A each
- Channel 3: 0–6 V at up to 3 A
- Full voltage from any USB source. A weaker source gives less current, never less voltage.
- Isolated channels that software can place in series, in parallel, or as a split supply

**Status: schematic of the single-channel prototype board.** One 30 V channel has been simulated, and its prototype board's schematic is drawn and checked against the simulation and the datasheets. It does not yet fit its area, and several choices wait for the owner. No board has been laid out or built. Do not build from these files.

## How it works

Each channel is a flyback converter followed by a low-noise linear regulator (LT3081). The flyback output stays 2 V above the channel's output, so the linear regulator runs cool at any voltage. A microcontroller on the isolated side runs the flyback loop. Separate comparators protect the load if that firmware fails. On the primary side they limit each pulse at up to the firmware's 200 kHz; how often the gate pulses is still firmware's (channel board design, section 12, Ruling BG).

The idea started from Analog Devices' [CN0508](https://www.analog.com/cn0508).

| Read this | For |
|---|---|
| [Specification](docs/superpowers/specs/2026-12-15-upsu-design.md) | What it should do, the design, and the reasons |
| [Simulation results](docs/results/stage1-simulation.md) | What the simulation shows, and part values for the hardware |
| [Channel board design](docs/superpowers/specs/2026-12-16-channel-board-design.md) | The prototype board, its cost, and every change made while drawing it (section 12) |
| [Channel board schematic](docs/results/channel-board-schematic.pdf) | All twelve sheets, as a PDF |

## Running the simulations

You need Linux, Python 3.11 or later, GCC, and ngspice 45.2 or later.

```
sudo apt install ngspice gcc make python3-venv
make setup
make test-unit      # control code only, a few seconds
make test           # control code and simulations, about two hours
make test-hardware  # the schematic's checks, which need KiCad, about two hours with JOBS=2
```

The control code in `firmware/ctrl` is plain C. The tests compile the same files into ngspice, so the simulated converter runs the code that the hardware will run.

`make test` runs four simulations at once at low priority. Change `JOBS` in the `Makefile` if your computer has fewer cores.

`make test` and `make test-unit` leave out the schematic's checks. `make test-hardware` runs them. It uses KiCad 10 if it is installed, and otherwise the `kicad/kicad:10.0` Docker image.

| Folder | Contents |
|---|---|
| `firmware/ctrl` | Control code: regulator, sequencing, power budget, trip threshold, current sharing |
| `simulation` | ngspice models and circuits, and the runner that checks their results |
| `simulation/ltspice` | Reference circuit for the linear stage, which needs LTspice |
| `hardware/channel` | The channel board: `board.kicad_pro`, its schematic sheets (`*.kicad_sch`, top sheet `board.kicad_sch`), the parts list `bom.csv`, and the controllers' pin assignment (`pins.csv`, `pins.md`) |
| `hardware/channel/draw` | The Python that drew each sheet, and the source of the sheets for now. It stays until the owner has opened the project in the KiCad GUI and the decisions from the hand-over are drawn; after that the KiCad files are the source |
| `hardware/lib` | Parts with their order codes (`parts.csv`), pin maps read from datasheets, symbols and footprints KiCad lacks (T1's included), and ngspice models of the parts |
| `hardware/tools` | Python that draws KiCad sheets, reads their netlists for the tests, turns sheets into ngspice circuits, writes the parts list and checks the fit |
| `docs` | The specification, the channel board design, the plans, and the results |
| `tests` | Tests for the control code, the simulated circuits and the schematic |

## Licences

You may build, change and sell this design. If you pass on or sell a changed version, you must share your changes under the same licence.

| Part | Licence |
|---|---|
| Hardware: schematics, boards, enclosure, and the LTspice circuits | [CERN-OHL-S 2.0](LICENSES/CERN-OHL-S-2.0.txt) |
| Firmware, ngspice simulation and tests | [GPL 3.0 or later](LICENSES/GPL-3.0-or-later.txt) |
| Documents | [CC BY-SA 4.0](LICENSES/CC-BY-SA-4.0.txt) |

The PC library, when it exists, will use the MIT licence, so that closed programs can control the supply.

Each file names its licence at the top or in `REUSE.toml`.
