# μPSU: technical specification and stage 1 design

Status: approved 2026-12-15. Changes for the [channel board design](2026-12-16-channel-board-design.md) approved 2026-12-17, and for the [channel module design](2026-12-24-channel-module-design.md) on 2026-12-24
Date: 2026-12-15

## 1. What this is and why

An open source, triple-output isolated bench power supply that runs from USB-C, is controlled from a PC, and fits in roughly the footprint of a mid-range PicoScope.

It is for the people who buy a PicoScope: engineers and hobbyists who want a capable instrument that is portable, sits comfortably on a computer desk, works directly with a PC, and can run automated tests. The starting point was Analog Devices' CN0508, a good single-channel supply whose output is not isolated. Isolated channels are what allow series, parallel and split-rail use.

**The headline feature: full output voltage from any USB source.** Other USB PD supplies lose output voltage when the source voltage is low. This one gives up current instead. A user with only a laptop's 5 V port can still power a 24 V circuit.

### Goals

- Every channel reaches its full rated voltage from any USB-C source, including plain 5 V.
- Three outputs isolated from USB and from each other.
- Full control and readback from a PC, good enough for unattended tests. Outputs keep running when the PC is unplugged.
- Series, parallel and split-rail use of CH1 and CH2, selected from software.
- Output noise low enough for analogue work, through a linear output stage.
- A design other people can build, modify and simulate, with boards that JLCPCB can assemble.

### Non-goals

- Front-panel display or knobs. The PC is the user interface; the panel has only an on/off button and indicator for each channel.
- Mains input.
- Floating the outputs on hazardous voltages.
- Safety or EMC certification. The design follows good practice, but nothing here claims compliance.

### What would make this a failure

- Output voltage drops because the USB source is weak.
- A firmware fault or a lost PC connection damages the supply, or puts more voltage on the user's circuit than they allowed.
- It is too loud or too large to leave on a desk.

### How to read the requirement tables

**D** means decided by the project owner. **P** means proposed in this document and accepted when the owner approved it; these can still change as results come in. Figures marked *est.* are calculations that the prototype must confirm.

## 2. Scope and stages

The whole product is several projects. Each later stage gets its own design document.

| Stage | Result |
|---|---|
| **1. Channel module (this document)** | One 0–30 V, 1.5 A isolated channel as a plug-in module, proven in simulation and on the bench. Two modules are built, each tested on a hand-soldered carrier, so series and parallel use are tested too. If they need no board change they become CH1 and CH2 ([channel module design](2026-12-24-channel-module-design.md)) |
| 2. Complete instrument | Base board, third module (CH3), enclosure, cooling and panels, designed together. USB-C inputs, shared power budget, series/parallel switching |
| 3. Software | Python library, desktop application, then sequences stored in the instrument |
| 4. Release | Build, calibration and test documentation |

The enclosure is already chosen (section 3.5), because it fixes the module's width, component height and airflow. The base board is designed for it in stage 2.

Section 3 specifies the finished product, so that stage 1 makes choices that still hold later. Sections 4 to 8 specify stage 1.

## 3. Product specification

### 3.1 Outputs

| Parameter | CH1, CH2 | CH3 | |
|---|---|---|---|
| Voltage | 0–30 V | 0–6 V | D |
| Current | 0–1.5 A | 0–3 A | D |
| Maximum power | 45 W | 18 W | D |
| Modes | Constant voltage and constant current, automatic changeover | Same | D |
| Linear regulators (LT3081) | 1 | 2 in parallel, 10 mΩ ballast each | P |
| Voltage setting resolution | 1 mV | 1 mV | P |
| Current setting resolution | 0.1 mA | 0.2 mA | P |
| Voltage accuracy, set and read, after calibration | ±(0.05% + 5 mV) | Same | P |
| Current accuracy, set and read, after calibration | ±(0.2% + 3 mA) | ±(0.2% + 5 mA) | P |
| Load regulation, 0–100% | ≤ 10 mV at the terminals | ≤ 20 mV | P |
| Ripple and noise, 20 Hz–20 MHz | ≤ 500 µV RMS, ≤ 5 mV p-p | Same | P |
| Load step, 50% to 100% | ≤ 100 mV deviation, within 15 mV in 100 µs | Same | P |
| Output capacitance | ≤ 35 µF | ≤ 35 µF | P |
| Fall time, full voltage to 0.5 V, no load | ≤ 150 ms | ≤ 150 ms | P |

Remote sense is left out of the first product. Load regulation is specified at the terminals.

**Where these figures come from.** They are targets, set near a good commercial supply and then checked against an error estimate. The LT3081 sets only part of the noise and ripple. Voltage accuracy comes from the DAC, ADC, reference and resistors; current accuracy comes from the LT3081's current monitor. For comparison, the Keysight E36312A's 25 V, 1 A channels are specified at ±(0.03% + 5 mV) and ±(0.04% + 2 mA) for setting, under 350 µV RMS and 2 mV p-p ripple, and recovery to 15 mV in under 50 µs.

| Figure | Set by | Estimate |
|---|---|---|
| Voltage resolution | 16-bit DAC over 33 V | 0.5 mV steps |
| Current resolution | 16-bit DAC over 2 A | 0.03 mA steps |
| Voltage accuracy | Reference, feedback divider and DAC linearity, with the inside of the case 30°C warmer than at calibration | About 10 mV of the 20 mV allowed at 30 V. This needs divider resistors that track within 5 ppm/°C, or firmware correction from a temperature sensor. Ordinary 25 ppm/°C resistors could drift 45 mV |
| Current accuracy | LT3081 current monitor (IMON), after calibration | Not yet known. The datasheet gives −3% to +10% before calibration, no drift figure, and nothing below 100 mA. Stage 1 measures both, with firmware correcting drift from the TEMP pin |
| Load regulation | Wiring and terminals outside the sense point | 5 mΩ gives 7.5 mV at 1.5 A |
| Ripple and noise | LT3081 27 µV, DAC and loop about 80 µV, switching ripple about 145 µV | About 170 µV RMS, not counting common-mode spikes, which must be measured |
| Load step | Output capacitance and loop speed | Found by simulation |

### 3.2 Input and power sharing

| Parameter | Value | |
|---|---|---|
| USB-C ports | Two: POWER, and PC for data | D |
| Single cable | With nothing in POWER, the PC port also supplies power, so one laptop cable is enough | D |
| Both connected | Power comes from POWER only. The PC can be unplugged without affecting the outputs | D |
| Active power source removed | Outputs turn off; no hand-over to the other port | P |
| Contracts used | 5, 9, 15, 20 V and 28 V (EPR) | P |
| Design power | 140 W (28 V, 5 A) | D |
| Minimum source for specified current | 5 V at 1.5 A | P |
| Weaker sources (5 V at 0.5 or 0.9 A) | One channel at a time, full voltage, whatever current fits. No current is specified | P |
| Input voltage at the connector while running | 4.5–29.4 V | P |
| Full voltage available | From every source in the range | D |
| When power is short | Available current falls; voltage does not | D |
| Turn-on time to 30 V, no load | About 15 ms from 60 W, and 105 ms from 7.5 W, because MID's capacitors must charge first | P |

Estimated current from one 30 V channel, other channels off. Assumes 5% input margin, 1.5 W of housekeeping, 2 V headroom, the linear stage's own 8 mA, and 82% flyback efficiency at 5 V or 87% at higher voltages.

| Source | At 30 V | At 24 V |
|---|---|---|
| 5 V, 1.5 A (7.5 W) | 0.14 A | 0.17 A |
| 5 V, 3 A (15 W) | 0.32 A | 0.39 A |
| 9 V, 3 A (27 W) | 0.65 A | 0.80 A |
| 15 V, 3 A (45 W) | 1.1 A | 1.4 A |
| 20 V, 3 A (60 W) | 1.5 A | 1.5 A |

With all channels at full load the flybacks deliver about 120 W. At 90% efficiency, plus 2.4 W of housekeeping, that is about 136 W from USB. This fits a 140 W contract, but not with the 5% margin in rule 1, so firmware would trim the total by about 2%. At 87% efficiency it needs about 140 W, with no margin. **The efficiency target at 28 V is therefore at least 90%.** Stage 2 decides whether to accept the trim or improve efficiency.

**Power budget rules (P):**

1. Budget = negotiated power × 0.95 − housekeeping. Without PD, the Type-C current advertisement (0.5, 1.5 or 3 A) sets the budget.
2. The PD or Type-C hardware must be able to tell the 0.5, 1.5 and 3 A advertisements apart. The AP33772S may not report this, in which case the primary controller senses the CC pins.
3. Power is reserved when a channel's limits are set, from its voltage setting and current limit. One channel can never pull another down.
4. If a request does not fit, the current limit is reduced to what does fit, and the PC is told the value applied.
5. If the contract shrinks while running, limits are reduced in the same proportion and an event is reported. Voltage settings do not change unless the source cannot support even the minimum load.

### 3.3 Isolation and stacking

| Parameter | Value | |
|---|---|---|
| Isolation | Each output from USB ground, and from every other output unless the user combines CH1 and CH2 | D |
| Continuous working voltage across any barrier | 70 V DC | P |
| Test voltage | 500 V DC, 1 minute | P |
| Series use | CH1 + CH2 to 60 V; all three to 66 V | P |
| Parallel use | CH1 + CH2 to 3 A | D |
| How CH1 and CH2 are combined | Internal relays, selected in software | D |
| How CH3 is combined | External leads | P |
| Reverse protection | Diode across each output rated for 3 A | P |
| Terminals | Shrouded 4 mm sockets | P |

66 V is above the commonly used 60 V DC touch-safe limit, which is why the terminals are shrouded. The PC software must warn when a series setup can exceed 60 V.

The 70 V limit is tied to the housekeeping transformer, a Würth 760301105 rated for 80 V DC between windings.

**Combining CH1 and CH2 (P).** Two double-pole relays give every mode:

| Mode | Link relay | Mode relay | Connection | Use |
|---|---|---|---|---|
| Independent | Off | Either | None | Two separate supplies |
| Parallel | On | Off | CH1+ to CH2+, CH1− to CH2− | 0–30 V, 3 A at the CH1 terminals |
| Series | On | On | CH1− to CH2+ | 0–60 V, 1.5 A from CH1+ to CH2− |
| Split | On | On | Same as series | ± supply; the CH1−/CH2+ joint is the common |

- The link relay carries both CH1 connections. The mode relay then routes CH1− to either CH2− or CH2+. No combination of the two can short a channel, even if firmware is wrong.
- With the relay coils unpowered the channels are independent.
- Relays switch only when both outputs are off and below 0.5 V. Firmware cannot see a voltage between two floating channels, so the PC software tells the user to disconnect external wiring first, and the link is fused.
- In a combined mode both channels turn on and off together, from software, either button, or a trip on either one.
- Split mode can set both sides together or separately.
- Relay contacts are rated for at least 3 A. Coil-to-contact insulation is part of the barrier and must meet the table above.

**Current sharing in parallel.** Two voltage-regulated outputs fight over any small difference, so each channel has a 50 mΩ ballast resistor between the LT3081 and its output terminal:

- Normally the voltage loop senses after the ballast, so it does not affect regulation.
- In parallel mode it senses before the ballast. Each channel then droops 75 mV at 1.5 A, which shares the current.
- The primary controller compares the two IMON readings and slowly trims CH2 to balance them and remove the droop.

| Parallel mode target (P) | Value |
|---|---|
| Sharing, after trim | Within ±100 mA of equal |
| Load step, 1.5 to 3 A | ≤ 200 mV deviation, within 30 mV in 100 ms |

### 3.4 PC connection and unattended use

| Parameter | Value | |
|---|---|---|
| USB data | FTDI USB-to-serial chip. It can use FTDI's own USB ID, so the project does not need to buy one. The product cannot then carry the USB logo | D |
| Protocol | SCPI text commands over USB, plus a Python library | P |
| Readback | Voltage, current, mode, temperature, faults; at least 10 readings/s at full accuracy | P |
| Power-up state | All outputs off, always | P |
| PC disconnects | Outputs keep running and limits stay active | D |
| On reconnection | The PC can read faults, and the minimum and maximum voltage and current, since it disconnected | P |
| Watchdog | Off by default. A script can arm a timeout that turns outputs off if the PC goes silent | P |
| Stored sequences | Not in stages 1 or 2. They will run in the primary controller, so they continue without a PC | D, later |
| Output voltage trip | Adjustable for each channel, independent of the channel's firmware (section 3.6) | D |
| Local controls | An on/off button and an indicator for each channel | D |
| Button behaviour | Turning off works in hardware, even if a controller has hung. Turning on needs both controllers working | P |
| Button without a PC | Uses the current settings. After power-up these are 0 V, unless the user has saved a power-up setup from the PC | D |
| Indicator | Off; green for constant voltage; amber for constant current; red for a fault | P |

### 3.5 Size, cooling and noise

| Parameter | Value | |
|---|---|---|
| Size target | 190 × 170 × 40 mm | D (approximate) |
| Enclosure | Off the shelf, from Hammond or Takachi | D |
| Heat at full load | About 30 W *est.* | |
| Temperature sensors | One on the board beside each LT3081, plus one near the flyback MOSFETs and T1 | D for the LT3081 |
| Fan control | On when any sensor is hot, off again below a lower threshold. Speed control only if on/off is too intrusive | D |
| Fan fail-safe | Runs if a sensor fails or a channel stops reporting. If a channel still overheats, it turns off | P |

**The case (D, 2026-12-24) is the Hammond 1455U1601BK**, 191 × 66 × 160 mm outside, or the 1455U2201BK, 191 × 66 × 220 mm, if the module needs the length. Both take a board 186 mm wide in slots. It is 26 mm taller than the size target, which leaves room for modules stacked above a base board ([channel module design](2026-12-24-channel-module-design.md), section 6).

The enclosures first considered:

| Candidate enclosure | Outside, W × D × H | Fit |
|---|---|---|
| Hammond 1455T1601 (first suggested) | 165 × 160 × 51.5 mm | Smaller footprint than the target but 11.5 mm taller. Takes a 160 mm wide board in its slots. About 43 mm of internal height allows a 40 mm fan |
| Takachi EXH19-4-18 | 186.5 × 177 × 43.5 mm | Closest to the target, and its lid is a heat sink. Only 26.8 mm inside, too low for a 40 mm fan. At 1.56°C/W, 30 W would heat it about 47°C without one |
| Takachi EXH19-6-18 | 186.5 × 177 × 61.5 mm | Same heat sink, 44.8 mm inside, but tall |

Both ranges have flat, replaceable end panels, which can be made as PCBs with the holes, vents and lettering included. The aluminium case must be insulated from every output to the section 3.3 test voltage; anodising does not count as insulation.

**Limits this puts on stage 1.** Three modules side by side leave each **56 mm of width**. The length goal is 125 mm for the 160 mm case, and 150 mm is the limit. Parts are no more than 15 mm above the module. The shared circuits go on the base board under the modules. Test fittings and sockets are on the carrier ([channel module design](2026-12-24-channel-module-design.md), sections 2 and 6).

### 3.6 Protection

Each of these must work with the firmware stopped or wrong (P):

- Primary peak current limit, every switching cycle. On the channel board as drawn it holds per pulse at up to the firmware's 200 kHz; how often the gate pulses is firmware's, and nothing limits a faster gate train, so this is not yet met with the firmware wrong (known open, [channel board design](2026-12-16-channel-board-design.md) section 12, Ruling BG).
- Maximum on-time limit, so a gate signal stuck high cannot saturate the transformer.
- Overvoltage trip on the flyback output.
- Trip reset acts once, when its signal rises, and never while a fault is present. Firmware that holds reset on cannot disable the trips.
- Fixed overvoltage trip on the channel output, at 33 V.
- Adjustable overvoltage trip on the channel output, described below.
- Outputs off when the isolated controller is unpowered, in reset or unprogrammed. Off means below 1 V, also while MID is still charged.

The LT3081's own current, safe-area and thermal limits add a further layer.

**Adjustable output trip.** This protects the user's circuit, not just the supply (D). Details are proposed (P):

| Parameter | Value |
|---|---|
| Range | 1 to 33 V |
| Default | Set voltage + 10% + 0.5 V, kept within the range, and following each change of setting |
| Fixed option | The user can fix the trip. Voltage settings less than 0.2 V below it are then refused |
| Accuracy | ±(2% + 100 mV) |
| Action | Within 5 µs: flyback stopped, LT3081 set to zero, fault latched |
| Independence | The channel controller can read the threshold but cannot change it |

When the set voltage is lowered, the threshold follows only after the output has fallen, to avoid false trips. When the output is turned on, the threshold starts at the value for the present setting, whatever is already on the output.

**External voltage on the output.** A battery may be connected before the output is turned on. If it is above the trip threshold, the channel refuses to start. A channel that is off draws about 15 mA from a 12 V battery and 20 to 25 mA from 30 V (read from simulations, which hold 20 and 30 mA). With no power at all it draws up to about 45 mA from 30 V, because a fail-safe load is then connected.

The current limit has no equivalent. A firmware fault could raise it, up to the LT3081's own limit of about 2 A. Section 11 records this.

## 4. Approaches considered

The owner's requirement that voltage must never fall with the source decided this.

| Approach | Trade-off | Outcome |
|---|---|---|
| **Tracking flyback, digital control on the isolated side** | No analogue feedback across the barrier; adapts to a very wide operating range. Firmware errors can damage hardware, so independent trips are needed | **Chosen by the owner** |
| Tracking flyback, ADP1071-1 with supervising microcontroller | Faster to a first result. One fixed compensation network must cover the whole range, and 81% duty at low input is close to its 85% limit | Fallback, using the same power stage |
| Fixed-ratio isolation, then a tracking buck | Simple and suited to planar magnetics, but output voltage falls with input voltage | Rejected by the owner for that reason |
| Primary buck-boost, then fixed-ratio isolation | Full voltage from low input, but a short circuit puts the full voltage across the LT3081 until firmware reacts | Rejected |

If the fallback is ever used, it should be the ADP1071-**1**. The -2 in the original sim always runs in forced continuous mode, so a fast downward voltage step can return output energy to the input. The -1 can turn its rectifier off at light load.

## 5. Stage 1 architecture

```
4 mm sockets ─ fuse ─ filter ───┬─ flyback primary ═╗ planar ╔═ sync rectifier ─ MID ─ filter ─ LT3081 ─ ballast ─ OUT
                                │   ▲ gate, trips   ║  T1    ║        ▲                 ▲
                                │   └── digital  ◄──╫────────╫── channel controller ─ DAC/ADC,
                                │       isolator    ║        ║   (isolated MCU)      CV/CC loops
                                └─ 10 V rail ─ driver ═ T2 ═ housekeeping ±5 V, 3.3 V ─┘
             primary controller ◄── isolated serial link ──► channel controller
```

Stage 1 is powered through 4 mm sockets from a bench supply, with 10 V from a second bench output. The USB-C ports, PD controller and FTDI chip come in stage 2.

**MID** is the flyback output that feeds the LT3081. It is regulated to the output voltage plus a fixed headroom.

### 5.1 Units

The input unit and the primary controller are on the test carrier now and on the base board later. The carrier's input unit is only sockets, fuses, suppressors and a damped capacitor: it does no measurement, has no reverse protection but the suppressor and the fuse, and takes 10 V from the bench. The base board's has everything in the table. Every other unit is on the module ([channel module design](2026-12-24-channel-module-design.md), section 4).

| Unit | Does | Depends on |
|---|---|---|
| Input | 4 mm sockets, fuse, reverse-polarity protection, filter, voltage and current measurement | None |
| Primary controller | Serial link to the PC, power budget, enables, button and indicator | Input, isolated link |
| Housekeeping supply | Powers the isolated side before the flyback starts | Primary 10 V rail |
| Flyback power stage | Makes MID | Gate pulses from the channel controller |
| Planar transformer (T1) | Energy storage and isolation | None; its windings are part of the channel board |
| Hardware trips | Stop the flyback without firmware | Local references, and the trip threshold from the primary controller |
| Linear stage | LT3081 with analogue voltage and current loops | MID, DAC, ±5 V |
| Channel controller | Regulates MID, runs DAC and ADC, reports | Housekeeping supply |

### 5.2 Flyback

| Parameter | Value |
|---|---|
| Input | 4.5–29.4 V |
| MID | 1.6–32.5 V, parts rated for the 35 V trip |
| Headroom above OUT | 2.0 V nominal, adjustable in firmware from 1.6 to 2.5 V |
| Output power | 48 W continuous |
| Switching frequency | 200 kHz starting point; may be raised after the transformer is characterised |
| Duty range, continuous conduction | 3% (29.4 V in, 1.6 V MID) to 81% (4.5 V in, 32 V MID) |
| Shortest on-time at 200 kHz | About 160 ns in continuous conduction, and about 60 ns at light load. Pulse skipping or a lower frequency is allowed there if the ripple limits are still met |
| Efficiency target | ≥ 88% at 20 V in, 30 V 1.5 A out, measured from the input connector to MID, without housekeeping power |
| MID ripple | ≤ 50 mV p-p at full load |
| Ripple at the LT3081 input, after the filter | ≤ 5 mV p-p at the switching frequency |
| MID droop, 0.75 to 1.5 A step | ≤ 0.25 V |
| Worst-case LT3081 voltage drop | 2.0 V − 0.25 V droop − 0.03 V filter − 0.075 V ballast = 1.64 V, above its 1.5 V maximum dropout |

**Control requirements**

- The control core is plain portable C with no hardware access, so the same source runs in simulation and on the microcontroller.
- The controller measures MID and OUT directly. Only gate pulses and digital data cross the barrier.
- Loop gains adapt to input voltage, MID and load. The right-half-plane zero ranges from about 8 kHz (5 V in, 5 V 1.5 A out) to about 50 kHz (28 V in, full load) *est.*, so bandwidth is about 2 kHz at 5 V in and may be higher elsewhere.
- The synchronous rectifier turns off before its current reverses. Energy must never be driven back into the USB input.
- The controller limits its demand to what the source can give. It caps the duty according to the power budget, and cuts it further if the input suddenly falls by more than 5%. Without this, recharging MID after a load step can collapse a weak source. The 5% is measured from the input's recent average, so that a source at 4.5 V, or a long cable, does not reduce the power. The input is never pulled below 85% of the contract voltage, or 4.4 V.
- The controller reads the input voltage from the transformer winding while the primary switch is on. Pulses shorter than 600 ns are too noisy to read, so at light load it keeps the last value. A reading older than 1 ms must not hold the duty down, because without pulses there would never be a new one.
- MID follows upward voltage steps before the LT3081's setpoint does, and downward steps after it.
- A switched bleed discharges MID on downward steps. Otherwise, at no load, MID would take seconds to fall and the LT3081's current limit would be reduced until it did.

The modulation method is left to the builder. Suggested start: duty-cycle control with input voltage feed-forward, using the primary comparator only as a trip. The alternative is valley current control from a secondary-side shunt.

**Capacitors.** A 2 kHz loop and 0.25 V droop on a 0.75 A step need about 240 µF on MID. Use 300 µF nominal, rated 50 V; the loop was simulated stable from 231 to 396 µF. The sim's 35 V parts are too close to 32 V. Input capacitors must also be rated 50 V.

**Ripple filter.** The LT3081 rejects only about 20 dB at 200 kHz, and 10 to 15 dB near 400 kHz. MID ripple of 50 mV would therefore leave about 5 mV p-p and 1.4 mV RMS on the output, which fails section 3.1. A small damped filter between MID and the LT3081, about 1 µH and 22 µF, removes a further 30 dB *est.* The flyback loop senses MID before the filter.

**MOSFETs.** Estimated stress before ringing is 49 V on the primary and 82 V on the secondary. A trial with 2% leakage and a weak snubber rang to 108 V on the primary, so a proper clamp is required. Use parts rated 80–100 V and 120–150 V respectively, fully enhanced at the gate voltage actually supplied. The sim's BSC320N20NS3 must be replaced.

### 5.3 Planar transformer (T1)

T1's windings are printed in the channel board (D). Changing them means a new channel board, so they are calculated beforehand and measured on bare spare boards first.

| Parameter | Value |
|---|---|
| Turns ratio, primary to secondary | 0.6:1 |
| Primary inductance | 20 µH ±10% |
| Peak primary current, worst normal case | 6.9 A *est.* |
| Primary current trip | 9 A |
| Saturation | ≥ 10 A at 100°C |
| Interwinding capacitance | ≤ 100 pF target |
| Leakage inductance, referred to primary | ≤ 2% of primary inductance target (0.4 µH). **Missed at the modelled worst case**: 0.43 µH, 2.15%. The bench limit is 0.43 µH, and the clamp is checked there |
| Isolation | 70 V DC working, 500 V DC test, ≥ 1.5 mm creepage at the surface and ≥ 0.4 mm through the board |
| Height | ≤ 12 mm |

The core is an E32/6/20 with a PLT32/20/3.2 plate, and the windings have 6:10 turns on four layers. Calculated values are 0.36 µH of leakage, at most 0.43 µH for the copper as drawn, and 56 pF between windings. See the [channel board design](2026-12-16-channel-board-design.md). The 750318962 in the sim is a forward-converter part and is not suitable.

Low interwinding capacitance and low leakage pull against each other. Where they conflict, meet the capacitance target first, because it sets the noise coupled between channels.

The main board has an unpopulated footprint for a capacitor across the barrier (0–1 nF). The sim's 1 nF is a tuning choice to be made on the bench.

### 5.4 Housekeeping supply

The sim drives the 760301105 as a push-pull at 425 kHz, rectified and followed by an LT3032-5 for ±5 V. At 10 V drive it uses about 11.5 V·µs of the transformer's 25.2 V·µs. The channel board drives it differently (below).

These were still to design here, and the channel board's schematic settles them ([channel board design](2026-12-16-channel-board-design.md), sections 4.1 and 4.5):

- The primary driver: a UCC27524A drives the 760301105 as a full bridge from 10 V, at 417 kHz from an LTC6900 oscillator, not as a push-pull at 425 kHz.
- The 10 V primary rail, made from 4.5–29.4 V by an LM51581 SEPIC converter. It also powers the primary gate driver.
- The ±5 V nets: an LT3032-5 from about ±9.3 V, made from one secondary by a diode bridge and two charge pumps.
- The 3.3 V rail for the channel controller: a TPS560430X switching regulator from +9.3 V.

| Parameter | Value |
|---|---|
| Power drawn from USB, one channel enabled | ≤ 1.0 W, excluding the primary controller. The drawn channel board takes about 1.13 W at its 10 V rail at its summed loads (channel board design, section 4.5) |
| Power drawn, channel disabled | ≤ 0.1 W |
| Start-up | Isolated rails valid before the flyback can be enabled |

### 5.5 Linear stage

This keeps the sim's arrangement: the LT3081 as the output device, LTC2057HV amplifiers with diode selection so the lower of the voltage and current loops wins, a dual 16-bit DAC, and a transistor sink to −5 V that holds the LT3081's 5 mA minimum load down to 0 V.

Changes:

| Change | Reason |
|---|---|
| Use the LT3081 in the DD-Pak package | 3 W at full load raises it about 45°C, against about 96°C for the DFN. It also allows more current at high voltage drop |
| Remove the analogue tracking circuit (Q1, R4–R6, R10, D15) | The channel controller tracks digitally |
| Use IMON for both the current limit and the current reading, as CN0508 does. Calibrate each unit | No separate shunt or current amplifier is needed |
| Subtract the 8 mA minimum-load sink in firmware, from both the limit and the reading | It flows through the LT3081, so IMON includes it |
| Add a 50 mΩ ballast resistor on the LT3081's output side | Parallel use, section 3.3 |
| Make the voltage sense point selectable, before or after the ballast | Parallel use, section 3.3 |
| Split the output capacitance across the ballast, and confirm stability in simulation | The LT3081 needs capacitance directly at its output pin |
| Leave an unfitted footprint for a current amplifier across the ballast, on the prototype only | A fallback without a new board, if IMON misses the accuracy target |
| Replace the AD5689R with a DAC80502, strapped to start at zero | JLCPCB has almost no AD5689R stock. The similar DAC8563 is well stocked but starts at mid-scale, about 15 V here, so it must not be used |
| Place a temperature sensor beside the LT3081, and read its TEMP pin | The pin reports junction temperature to ±10°C. The board sensor is an independent check and controls the fan |
| Use a larger package for the sink transistor | It dissipates 0.23 W at 30 V, close to a small SOT-23's limit |
| Set the fixed output trip to 33 V and the MID trip to 35 V | The DAC range reaches 33 V, above the sim's 31.3 V trip point |
| Add a reverse diode across the output | Needed for series use |
| Add the adjustable output trip: a comparator and latch that stop the gate and pull the LT3081's SET pin to zero | Protects the user's circuit from a firmware fault |
| Output capacitors: 4.7 µF ceramic at the LT3081, and 22 µF, 40 mΩ polymer at the terminals | Load-step deviation was 113 mV with the first values. Polymer keeps its capacitance at 30 V; ceramic does not |
| 4.7 nF on SET, a Schottky diode in the voltage loop, and clamps on both loop amplifiers (three transistors and their diodes) | The LT3081 cannot sink current. Without these, a lightly loaded output hunted by ±0.24 V after an overshoot |
| 1.5 kΩ between the SET pin and everything that pulls it down | A trip with 30 V on the output, from its own capacitors or a battery, would exceed SET's 25 mA and 10 V ratings |
| A third LTC2057HV amplifies IMON by 12.5 | The current loop compares it with the DAC over most of the DAC's range |
| Current-loop integrator of 10 nF and 500 Ω, from 10 kΩ | A slower loop charged a 1000 µF load at 0.7 A with a 1.0 A limit |

The LT3081's monitor pin must stay below OUT + 0.4 V. The 1 kΩ load gives 0.3 V at 1.5 A, which is acceptable with the output shorted. Do not increase it.

Measurement uses an ADC with at least 16 noise-free bits for voltage and current. CN0508's AD7124-4 is the reference choice.

### 5.6 Controllers and isolation

| Item | Choice | |
|---|---|---|
| Channel controller | STM32G474 family, for its 184 ps timer resolution and on-chip comparators. The channel board uses the STM32G474CBT6 (LQFP-48) | P |
| Primary controller, stage 1 | A plug-in development board on a header, to reduce prototype risk. Its own USB port gives the serial link. The channel board uses a NUCLEO-G431KB, on the test carrier, with one jumper pulled off before it is fitted (`hardware/channel/pins.md`). The base board carries its own later ([channel module design](2026-12-24-channel-module-design.md), section 4) | P |
| USB data, stage 2 | FTDI FT230X or similar, with the same serial commands as stage 1 | D for FTDI |
| PD sink controller, stage 2 | HUSB238A (6,000 in stock at JLCPCB) or AP33772S (under 30). Both use I²C and support 28 V | P |
| Gate signal | Digital isolator, low by default, then trip logic and an ordinary gate driver on the input side. The primary current trip can then act without crossing the barrier | P |
| Data link | Digital isolator carrying a serial link with checksums | P |

FTDI's FT233HP combines both jobs: one USB-C port for data and power, and a second for power only. It is limited to 20 V, 5 A (100 W), while all three channels at full load need about 136 W, and it is not in JLCPCB's catalogue. Separate chips are therefore proposed. If 100 W were enough, the FT233HP would be the simpler choice.

**Trip threshold.** The primary controller sets it, over its own isolator channel, as a PWM signal that is filtered on the isolated side. It raises the threshold before forwarding a higher voltage setting. If the primary controller resets or the signal stops, the threshold decays to zero, the trip acts and the output turns off.

This works because a wrong DAC value alone cannot raise the output quickly: the LT3081 is fed from MID, only about 2 V higher. After that, the LT3081's current limit of about 2 A into at least 30 µF of output capacitance limits the rise to about 65 V/ms *est.*, or about 0.3 V in the 5 µs trip time.

The channel controller keeps regulating if only the data link fails. It applies its watchdog setting and reports the fault when the link returns.

### 5.7 Start-up and faults

1. Primary controller starts and enables housekeeping. In stage 1 the PC tells it how much power the source can give; in stage 2 it negotiates this itself.
2. Channel controller starts, tests its rails, ADC and trips, then reports ready.
3. The PC or the button turns the output on. MID soft-starts to the headroom voltage, then the output ramps.
4. A hardware trip stops the flyback and latches. Clearing it needs a command from the PC, or a press of the button.

If the input falls below 4.3 V, the channel controller cuts its power first, before the source disconnects. The level is below 4.5 V because full voltage is needed down to there, with ripple. The controller cannot read the input at light load, so the primary controller also measures it directly and disables the gate driver.

## 6. Simulation

Two tools are used. LTspice cannot run the control code, and other simulators cannot run LTspice's encrypted models, so one tool cannot do everything.

| Tool | Used for | Models |
|---|---|---|
| **ngspice** (42 or later) | Everything except the line below: flyback, control loop, trips, the whole channel, and two channels in parallel | Switching power stage, T1 with saturation, behavioural LT3081 and amplifiers, and the real control core compiled from C |
| **LTspice** | Reference for the linear stage: stability, noise, current-limit changeover, short circuit | Analog Devices' LT3081 and LTC2057HV models |

The behavioural LT3081 was accepted against the datasheet, so LTspice is no longer needed.

**Running the control core.** ngspice loads the compiled C code as a shared library through its `d_cosim` model. That interface carries digital signals only, so the ADC is modelled in the netlist with its real resolution and delay. The C adapter models the PWM timer, because `d_cosim` lets it place each edge at an exact time.

**First simulation task.** Close a simple voltage loop around a switching converter with a C program this way, and compare it with a hand calculation. A trial on 2026-12-15 with ngspice 45.2 did this: a 200 kHz converter regulated at 5.00 V, and 20 ms of circuit time took about 9 s. If a later, larger model fails, use QSPICE, which runs C++ blocks but is a Windows program. Only a thin adapter around the control core changes.

**Behavioural LT3081.** It must include the 50 µA SET current, dropout, current limit against voltage drop, current monitor, and output impedance. It is accepted when it matches the LTspice model within 10% on load step, dropout and short-circuit current, and the datasheet curves where the two disagree. They disagree on all three: LTspice's LT3081 is idealised, so the datasheet was used, and loop stability must be confirmed on the prototype.

**T1 must saturate in the model.** An ideal linear transformer hides the fault found in the original sim. Input sources must not absorb returned current, for the same reason.

BetterSPICE was considered. It is convenient for exploring circuits, but it does not run compiled code or encrypted models. Nothing here depends on it.

## 7. Stage 1 plan of work

| Step | Output | Moves on when |
|---|---|---|
| 1. Simulate | Linear stage in LTspice; flyback, control core and whole channel in ngspice | All section 8 cases marked S pass |
| 2. Design the channel board, with T1 in it | Schematic, layout, quote | Owner approves the order |
| 3. Build | Five modules, two assembled by JLCPCB, and carriers soldered by hand. T1 is measured on the bare spares first | Section 5.3 values met, then rails and every hardware trip verified with the flyback disabled |
| 4. Bring up | Open loop at low power from a current-limited supply, then closed loop | Stable over the corner points |
| 5. Characterise | Measured results against section 8, including both boards in series and parallel, and one module on its carrier in the chosen enclosure | Published with the design files |

Stage 1 needs a minimal serial command set to set, read and log. It does not need a Python library or a GUI. JLCPCB's minimum assembly order is two boards, so the second channel costs little extra.

## 8. Stage 1 acceptance tests

Cases marked **S** are simulated first. All cases are measured on the prototype.

| Test | Pass |
|---|---|
| Full voltage (S, except the laptop port) | 30 V out from a bench supply set to the voltage and current limit of each contract (5, 9, 15 and 20 V), and from a real laptop port through a USB-C to 4 mm adapter, at no less than 90% of the section 3.2 currents for the advertised power |
| Corner stability (S) | Phase margin ≥ 45° for the flyback loop, measured by the controller itself (section 8.1), at inputs of 4.5, 9, 20 and 28 V; outputs of 0, 5, 12, 24 and 30 V; minimum and maximum available load |
| Load step (S) | Section 3.1 limits, 0.75 to 1.5 A |
| Ripple and noise | Section 3.1 limits |
| Accuracy | Section 3.1 limits after calibration. Current is checked from 1 mA to 1.5 A, with the board cold and fully warm. If IMON misses the limits, fit the current amplifier or relax the limits |
| Output shorted at 30 V (S) | No damage, settles to the current limit, recovers |
| 30 V to 0.5 V step, no load (S) | Section 3.1 fall time; input rises by no more than 0.5 V |
| Source overload at 5 V (S) | Current is limited and the port stays up |
| Wrong voltage (S): output at 3.3 V, then firmware forced to command 30 V on both DAC and flyback | Output never exceeds the trip threshold by more than 0.5 V, and stays off |
| Primary controller reset while running | Output turns off |
| Firmware halted at full load, gate held high (S) | Hardware trips act, no damage |
| Isolated controller unprogrammed | Output stays off |
| Isolation | 500 V DC for 1 minute; barrier capacitance recorded |
| Temperature | 30 V, 1.5 A for 1 hour at 25°C ambient, in the candidate enclosure with its fan and 20 W of heater resistors standing in for the other channels: LT3081 junction ≤ 110°C |
| Fan control | Turns on and off at its thresholds; runs when a sensor is unplugged |
| PC unplugged at full load | Output unchanged; events can be read on reconnection |
| On/off button | Turns the output off with either controller halted |
| Two boards in parallel, joined by leads (S) | 3 A total; section 3.3 sharing and load-step limits, with a PC script doing the trim |
| Two boards in series and split, joined by leads | 60 V and ±30 V at 1.5 A; a trip on one turns off the other through the PC script |
| Efficiency | Section 5.2 target |

28 V is also tested from a bench supply. USB PD contracts, the relays and automatic pairing of channels belong to stage 2.

Common-mode noise between the output and USB ground is measured and published. A limit will be set from that result.

### 8.1 Test equipment

Available now: a basic multimeter and access to an oscilloscope. Simulation (step 1) needs nothing more.

| Need | Plan | Needed from |
|---|---|---|
| Inductance, leakage and capacitance of T1 | Buy an LCR meter that measures at 100 kHz | Step 3 |
| Saturation of T1 | Use the channel board's own MOSFET, with a test jumper, read on the scope | Step 3 |
| Barrier test | Buy an insulation tester with a 500 V DC range | Step 3 |
| Safe first power-up, and 28 V input | Buy or borrow a 0–30 V, 5 A supply with current limit | Step 3 |
| Programming | A low-cost ST development board with a built-in debugger | Step 3 |
| Steady loads | Power resistors to start; a small electronic load is a worthwhile purchase | Step 4 |
| Load steps | Build in: a MOSFET-switched load resistor on the prototype board, driven by the channel controller | Step 4 |
| Loop phase margin | Build in: the channel controller adds a small test signal to its own loop and measures the response. This replaces a loop-gain analyser | Step 4 |
| Noise, RMS | Build a battery-powered ×100 preamplifier, 20 Hz to 1 MHz, read on the scope. This is narrower than the 20 MHz in section 3.1, and published results must say so | Step 5 |
| Noise, peak to peak | Scope with a direct coaxial connection and a 20 MHz limit | Step 5 |
| Accuracy and calibration | Buy or borrow a 5½-digit meter. A basic multimeter cannot confirm ±0.05% | Step 5 |
| Temperature | The LT3081's own temperature output, checked with a thermocouple | Step 5 |

The load-step switch and test connection points are fitted to the prototype only.

## 9. Project conventions

| Item | Choice | |
|---|---|---|
| PCB tool | KiCad | P |
| Hardware licence | CERN-OHL-S 2.0 | D |
| Firmware language | C | P |
| Firmware, simulation and test licence | GPL 3.0 or later. ST's USB and USB PD libraries are not used, because their licence (SLA0044) restricts reuse | D |
| PC library licence | MIT | D |
| Document licence | CC BY-SA 4.0 | D |

### 9.1 Parts and assembly

Boards are assembled by JLCPCB where possible (D). How parts are chosen (P):

1. Use JLCPCB's Basic parts, then Preferred Extended, then Extended. Passives, small transistors and logic should nearly all be Basic.
2. The main ICs are all Extended. At about $3 per Extended type on JLCPCB's economic service, 25 types would add about $77 per order. The standard service charges about $1.50 for every type, Basic or not.
3. Check stock again just before ordering, and name an alternative for each main IC.
4. Use JLCPCB's standard service, with parts on both sides where needed. T1's stack-up is not available with the cheaper economic service.

| Part | JLCPCB stock on 2026-12-15 | Note |
|---|---|---|
| STM32G474 | Thousands | |
| Digital isolator (ISO7762F) | 1,560 | |
| LT3081 in DD-Pak | 65 | Enough for prototypes |
| LTC2057HV in SO-8 | 123 | Enough for prototypes |
| AD7124-4 | 118 | Enough for prototypes |
| DAC80502 | 424 | Replaces the AD5689R, which had 14 |
| FT230X | 835 | About $10 each. CH340E at about $0.70 is an alternative |
| 760301105 | Not listed | Fit by hand |

The module's stock, read on 2026-12-26, is in the channel board design's sections 8.1 and 8.2, and its cost in the [channel module design](2026-12-24-channel-module-design.md), section 12. The LT3081 then had 33 and the LTC6900 10.

T1's cores and the output sockets are also fitted by hand.

Suggested repository layout: `hardware/`, `simulation/`, `firmware/`, `docs/`.

## 10. Left to the builder

Part choices not named here, modulation method, loop tuning, command names, and how the hardware trips are implemented, provided they meet section 3.6.

## 11. Known risks

| Risk | Response |
|---|---|
| The flyback cannot stay stable and efficient from 5 V to 28 V | Simulated first. The ADP1071-1 fallback uses the same power stage |
| Planar transformer misses its capacitance or leakage target | Calculated with JLCPCB's tolerances, then measured on bare spares before power is applied. The inductance can be adjusted with film |
| Laptop ports behave differently from their advertisement | 5% margin, gradual load increase, test on several laptops |
| LT3081 simulation model may misbehave at higher input voltages, as one user has reported | Check it against datasheet curves before relying on it |
| IMON drifts too much, or is poor below 100 mA | Measured in stage 1, with a fallback footprint on the board |
| A firmware fault raises the current limit | Accepted: limited by the LT3081 to about 2 A. The adjustable voltage trip still applies |
| ngspice becomes too slow or unstable with the whole channel | A trial converter worked. QSPICE is the fallback |
| A main IC goes out of stock at JLCPCB | Stock checked before ordering, with a named alternative |
| Three channels do not fit the enclosure | The module is 56 mm wide, so three fit side by side. Its length is not settled: the fit tool's sum is 132.00 mm against the 125 mm goal (channel board design, section 6). The 220 mm long Hammond 1455U2201BK is the agreed fallback |
| Relay and wiring resistance upsets current sharing | Measured in stage 1 with two boards; the trim corrects the steady error |
| Full load leaves less than 5% margin at 140 W | Firmware trims available current by about 2% |

## 12. Sources

- `25Vout ADP1071-2 Based Rail.asc`, the original single-channel sim.
- Analog Devices: CN-0508 circuit note Rev. 0; ADP1071-1/-2 datasheet Rev. C; LT3081 datasheet Rev. C; LTC2057 datasheet Rev. F.
- Würth: [750318962](https://www.we-online.com/components/products/datasheet/750318962.pdf) and [760301105](https://www.we-online.com/components/products/datasheet/760301105.pdf) datasheets.
- Keysight [E36300 series data sheet](https://www.farnell.com/datasheets/2803359.pdf), for comparison figures.
- Hammond drawings of the 1455U1601 and 1455U2201, supplied by the owner, and the [1455T1601 drawing](https://www.hammfg.com/files/parts/pdf/1455T1601.pdf); Takachi [EXH catalogue](https://www.takachi-enclosure.com/assets/attachments/images/exh_catalog.pdf).
- FTDI [FT233HP datasheet](https://mouser.com/datasheet/2/163/DS_FT233HP-3555364.pdf) and [USB ID guidelines, TN_100](https://www.ftdichip.com/old2020/support/Documents/TechnicalNotes/TN_100_USB_VID-PID_Guidelines.pdf).
- TI [DAC80502 datasheet](https://ti.com/lit/pdf/SBAS793).
- JLCPCB [assembly prices](https://jlcpcb.com/help/article/pcb-assembly-price). Stock figures came from [jlcsearch](https://jlcsearch.tscircuit.com), an unofficial index of JLCPCB's catalogue.
- [AP33772S](https://www.diodes.com/datasheet/download/AP33772S.pdf) datasheet.
- [Dell: USB-C port power limits](https://www.dell.com/support/kbdoc/en-us/000224141).
- [ngspice: co-simulation with C programs](https://ngspice.sourceforge.io/docs/others/c-process-CoSim.pdf).
- [Qorvo forum: encrypted models in QSPICE](https://forum.qorvo.com/t/importing-encrypted-spice-model/24572).
