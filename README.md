# μPSU

An open source, micro-sized triple bench power supply with three isolated outputs, powered from USB-C and controlled from a PC, in roughly the footprint of a mid-range PicoScope.

- Channels 1 and 2: 0–30 V at up to 1.5 A each
- Channel 3: 0–6 V at up to 3 A
- Full voltage from any USB source. A weaker source gives less current, never less voltage.
- Isolated channels that software can place in series, in parallel, or as a split supply

**Status: schematics of the channel module and its test carrier.** One 30 V channel has been simulated. Its schematic is drawn as a plug-in module, two of which are meant to become channels 1 and 2 of the finished instrument, and is checked against the simulation and the datasheets. A hand-soldered carrier for testing one module is drawn too. The protection gaps that the first checks found have been worked through on the schematic. A list of known-open items is left (channel board design, section 12): most wait for a measurement on the first boards or a decision by the owner. The module's length is a sum of areas, 135.61 mm of the 150 mm allowed, and the layout decides it. No board has been laid out or built. Do not build from these files.

## How it works

Each channel is a flyback converter followed by a low-noise linear regulator (LT3081). The flyback output stays 2 V above the channel's output, so the linear regulator runs cool at any voltage. A microcontroller on the isolated side runs the flyback loop. Separate comparators protect the load if that firmware fails. On the primary side they limit each pulse and how often the gate may pulse; some cases with the firmware wrong are still open ([channel board design](docs/superpowers/specs/2026-12-16-channel-board-design.md), section 12, Ruling BG).

The idea started from Analog Devices' [CN0508](https://www.analog.com/cn0508).

| Read this | For |
|---|---|
| [Specification](docs/superpowers/specs/2026-12-15-upsu-design.md) | What it should do, the design, and the reasons |
| [Simulation results](docs/results/stage1-simulation.md) | What the simulation shows, and part values for the hardware |
| [Channel board design](docs/superpowers/specs/2026-12-16-channel-board-design.md) | What the channel's circuits do, and every change and known-open item since (section 12) |
| [Channel module design](docs/superpowers/specs/2026-12-24-channel-module-design.md) | How the channel became a plug-in module: its outline, connectors, carrier and cost |
| [Protection gaps design](docs/superpowers/specs/2026-12-27-protection-gaps-design.md) | The protection the first schematic lacked, and what was built (its last section) |
| [Channel module schematic](docs/results/channel-module-schematic.pdf) | All eleven sheets, as a PDF |
| [Test carrier schematic](docs/results/test-carrier-schematic.pdf) | The board a module is tested on, one sheet, as a PDF |

## Running the simulations

You need Linux, Python 3.11 or later, GCC, and ngspice 45.2 or later.

```
sudo apt install ngspice gcc make python3-venv
make setup
make test-unit      # control code only, a few seconds
make test           # control code and simulations, several hours
make test-hardware  # the schematic's checks, which need KiCad, several hours
```

The control code in `firmware/ctrl` is plain C. The tests compile the same files into ngspice, so the simulated converter runs the code that the hardware will run.

`make test` runs four simulations at once at low priority. Change `JOBS` in the `Makefile` if your computer has fewer cores. The last full runs, from 2026-12-30 to 2027-01-01, ran two at once on a computer that was busy with other work: the simulations took about 8 hours and the schematic's checks about 9.

`make test` and `make test-unit` leave out the schematic's checks. `make test-hardware` runs them. It uses KiCad 10 if it is installed, and otherwise the `kicad/kicad:10.0` Docker image.

| Folder | Contents |
|---|---|
| `firmware/ctrl` | Control code: regulator, sequencing, power budget, trip threshold, current sharing |
| `simulation` | ngspice models and circuits, and the runner that checks their results |
| `simulation/ltspice` | Reference circuit for the linear stage, which needs LTspice |
| `hardware/channel` | The channel module: `board.kicad_pro`, its schematic sheets (`*.kicad_sch`, top sheet `board.kicad_sch`), the parts list `bom.csv`, its two connectors' pins (`connectors.csv`, `connectors.md`), and the controllers' pin assignment (`pins.csv`, `pins.md`) |
| `hardware/carrier` | The test carrier: `carrier.kicad_pro`, its one sheet `carrier.kicad_sch`, and the parts list `bom.csv`. It is soldered by hand |
| `hardware/base` | Circuits parked for the later base board: input protection and measurement, the 10 V converter, the fan and its thermostat. Drawn and tested, not ordered ([README](hardware/base/README.md)) |
| `hardware/channel/draw`, and `draw` in the two folders above | The Python that drew each sheet, and the source of the sheets for now. It stays until the owner has opened the project in the KiCad GUI and the decisions from the hand-over are drawn; after that the KiCad files are the source |
| `hardware/lib` | Parts with their order codes (`parts.csv`), pin maps read from datasheets, symbols and footprints KiCad lacks (T1's included), and ngspice models of the parts |
| `hardware/tools` | Python that draws KiCad sheets, reads their netlists for the tests, turns sheets into ngspice circuits, joins the module to the carrier, writes the parts lists and adds up the module's length |
| `docs` | The specification, the board and module designs, the plans, and the results |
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
