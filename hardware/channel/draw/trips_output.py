# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Draws hardware/channel/trips_output.kicad_sch: the isolated side's trips, their latch, KILL, the interlock
between the gate and the rectifier, and the rectifier's zero-current and on-time limits (design section 4.4). Run
with the project's Python; it needs KiCad 10 or Docker. Everything here is on COM, the isolated side's ground;
tests in tests/test_hw_trips_output.py, and tests/test_trips.py runs this sheet with trips_input against the
model's limits.

What it does. U703 (LM2901AV) pulls FAULT_N low while MID is over 35 V, OUT over 33 V, OUT over THR_F (the
threshold the primary controller sets with TRIP_PWM) or +9V3 under 6.2 V. The trip latch U706 is preset while
TRIP_SET_N = FAULT_N and OUTPUT_ENABLE and POR_N (U705) is low; only a rising edge of TRIP_RESET clears it (D at
COM), and never while a preset is held (SCES794G p. 10). Its Q-bar, TRIP_OK, enables GATE_OUT (U719), the rectifier
(through GC_OK, U711) and holds KILL low. KILL comes from MID through R733 and is held low by Q702 (TRIP_OK) and
Q703 (+5V) in series, so it rises whenever the latch is set or 3V3 or +5V is missing.
The interlock gives the gate priority: GATE_OUT = GATE_CMD and TRIP_OK and RC_OK (U719); RECT_REQ = RECT_CMD and not
GATE_CMD and GC_OK (U712); RECT_DRV = RECT_REQ and RECT_OK and RECT_DLY (U713), RECT_DLY being RECT_REQ through R736
and C717 and the Schmitt buffer U725, with U726 emptying C717 while RECT_REQ is low. GC_OK says the gate timer
(R721, C711) has run to HALF since GATE_CMD last fell; RC_OK the same for the rectifier timer (R722, C712) since
RECT_REQ fell, and RECT_REQ is low. Each timer's switch (U709, U716, TMUX1101, on while SEL is high) is held on by a
flip-flop (U708, U715) whose PRE-bar the request pulls low, a level, so a pulse of any width sets it; only the
timer's comparator (U710, U717), once the capacitor is below HALF, clears it. With PRE-bar and CLR-bar both low Q
stays high (SCES794G p. 10), so the switch stays on while the request is. The timer then starts from empty when the
request ends.
RECT_DLY is there for a race: GATE_CMD can rise while a RECT_REQ is on its way, too late for RC_OK to have fallen
and too early for GATE_CMD_N to have stopped it (at first a 5 ns rectifier command 10 ns before the gate's left
63 ns). RECT_DRV waits for RECT_REQ to have been high longer than any RECT_REQ such a race can leave, so the
rectifier never sees one, and a RECT_REQ that lasts that long has already held GATE_OUT off through RC_OK. The
delay must start from empty: through R736 alone C717 takes over 100 ns to run down after a long RECT_REQ, and a
RECT_CMD again 90-120 ns later, with GATE_CMD just after, drove the rectifier at once and left the gate 48 ns
behind it. U726 (TMUX1102, on while SEL is low) empties it within 25 ns, long before RC_OK can let the gate in.
The rectifier's own limits: U720 holds RECT_RAMP at COM while RECT_DLY is low; from its rise R725 charges C713. U721
stops the rectifier at the on-time limit (the ramp at HALF) by clocking U723; U722's BLANK_DONE holds U723 clear for
the first 160-300 ns; after that ZC_N low (zero current, U724) presets it. U723's Q-bar is RECT_OK.

Parts and pages:
    LM2901AV-Q1 (LM2901AVQDRQ1), TI SLCS142F: pins p. 3 (the LM339's map); VCC 2-32 V and inputs -0.3 to 36 V
        whatever VCC (p. 4); A grade: offset 2 mV at 25 C and 4 mV from -40 to 125 C, at 0 V common mode (no CMRR
        is given, so 4 mV is taken at 2.5 V too); offset current 200 nA, bias current 500 nA most, out of the pins;
        common mode 0 to VCC - 2 V over temperature; output off-current 1 µA; 700 mV at 4 mA; 2.5 mA most for four
        (p. 6); response 1.3 µs typical at 5 mV overdrive, no maximum (p. 7). The LM339A's 4 mV holds only from 0
        to 70 C (SLCS006Z), and the LM339 and LM339B give 15 and 5.5 mV: x14 at MID, 4 mV is 56 mV.
    REF3425, TI SBAS804G: pins p. 4; 2.5 V +-0.05%, 6 ppm/K, 35 ppm drift and 30 ppm hysteresis (p. 6); 0.1 µF at
        the input (p. 19); 0.1-10 µF at the output (p. 6); 95 µA (p. 7). On +9V3 (7.5-10.2 V), EN to IN.
    TLV3201, TI SBOS561C: offset 4 mV, CMRR 56 dB at 2.7 V (pp. 5, 6); hysteresis 1.2 mV typical only; delay 55 ns
        most (p. 6); 65 µA. TLV3501, TI SBOS321E: pins p. 3; offset 6.5 mV most at 25 C (p. 5); inputs to 0.2 V
        beyond the rails, clamped beyond 0.3 V (pp. 4-5); delay 6.4 ns most at 20 mV, 12 ns over temperature at
        5 mV (p. 6); 5 mA most (p. 6); on while SHDN is more than 1.7 V below V+ (p. 5).
    TMUX1101/TMUX1102, TI SCDS410D: 9.8 Ohm most at 3.3 V (p. 6); S 6 pF (p. 6); tTRAN 22 ns most (p. 7); SEL
        takes 6 V whatever VDD is (p. 4).
    SN74LVC1G74 SCES794G (p. 7: CLK, PRE or CLR to Q or Q-bar 1.7-8.2 ns at 3.3 V to 125 C); SN74LVC1G11 SCES487J
        (1.3-6.2 ns, p. 6; at VCC 2.3 V, VOH 1.7 V at -8 mA and VOL 0.3 V at 8 mA, p. 5: 75 and 37.5 Ohm);
        SN74LVC1G04 SCES214AF (0.7-3.3 ns, p. 7); SN74LVC3G17 SCES470F (pins p. 3: 1 1A, 7 1Y, 3 3A, 6 2A, 4 GND,
        8 VCC; rising threshold 1.5-1.87 V at VCC 3 V, 2.16-2.74 V at 4.5 V, p. 5; 1.2-6.4 ns at 3.3 V to 125 C,
        p. 6). Each takes 6.5 V on its inputs and outputs with VCC at 0 and passes 10 µA at most then (Ioff), 10 µA
        supply.
    TPS3809K33, TI SLVS228D: 2.87-2.99 V falling; RESET low from VDD 1.1 V; td 120-280 ms (pp. 5-6).
    BSS131 (Infineon Rev 2.6): 240 V; VGS(th) 0.8-1.8 V at 56 µA; ID(off) 0.01 µA at 25 C, 5 µA at 150 C; 20 Ohm
        at VGS 4.5 V (pp. 1-2); Crss 4.2 pF, Coss 10 pF (p. 3). BSS138LT1G (onsemi Rev 8): 50 V; VGS(th) 0.5-1.5 V at
        1 mA; 10 Ohm at VGS 2.75 V; IDSS 5 µA at 150 C (p. 2). BAT54SLT1G (onsemi Rev 15): 0.24 V at 0.1 mA,
        0.32 V at 1 mA, each diode, at most (p. 2). BZT52C10 (Diodes DS18004): 9.4-10.6 V at 5 mA (p. 2).
    ISO7762F (link sheet), SLLSER1H: pulse width distortion 5.9 ns most (p. 19).

Tolerances, 25 to 90 C (65 K): RT0603BRD (0.1%, 25 ppm/K) 0.26%; 0603WAF (1%, 100 ppm/K) 1.65%; 1% C0G 1.2%;
REF3425 0.096%. The LM2901AV's bias currents: each input 0-500 nA, the two within 200 nA of each other.

MID over 35 V and OUT over 33 V
    MID: R704 44.2k over R705 3.4k, k = 0.071429, 2.5 V at 35.00 V; R706 3.16k from VREF_T to IN+ against the
    divider's 3.157k. OUT: R707 41.2k + R708 280 over R709 3.4k, k = 0.075758, 33.00 V; R710 3.16k against 3.142k.
    C707, C708 (100 pF): 0.32 µs against spikes. The bias currents' share is at most 200 nA x 3.16k = 0.63 mV.
    High corner: VREF 2.50239 V; + 4 mV offset; + 0.64 mV bias; dividers 0.26% apart: MID 35.270 V, OUT 33.254 V.
    Low corner: MID 34.732 V, OUT 32.748 V. Limits 34.5-35.5 and 32.7-33.3 V. Simulated (the drawn sheet, same corners,
    a slow ramp less the comparator's 1.3 µs): MID 34.733-35.271 V, OUT 32.749-33.254 V.
OUT over THR
    TRIP_PWM (20 kHz, duty = threshold / 35 V) switches U702, on VREF_T, between COM and VREF_T, so the isolator's
    own levels do not matter; 100% is 2.5 V, 35 V at the output. R701 4.7k, C704 100 nF, R702 1k, C705 470 nF:
    470 µs and 470 µs; ripple at THR_F at most 1.1 mV p-p (16 mV at the output). R711 64.9k over R712 4.99k,
    k = 0.071398, and R713 1k to IN-, so IN- sees 5.634k against IN+'s 5.7k.
    Error terms at the output (x 14.0): offset 4 mV; VREF 0.096%; the dividers 0.26% each way; the buffer's output
    resistance, duty (1 - duty) VREF_T (Rol - Roh) / 4.7k, from +37.5 Ohm to -75 Ohm (5.6 mV at THR_F at 50%,
    0.6 mV at 1 V); the bias currents (at most 1.2 mV); the link's pulse width distortion, 7.9 ns at 20 kHz
    (0.4 mV); half the ripple.
    Worst, against +-(2% + 100 mV): 1 V 0.900-1.095; 2 V 1.879-2.109; 5 V 4.820-5.151; 10 V 9.742-10.210;
    17.5 V 17.17-17.77; 25 V 24.66-25.30; 33 V 32.71-33.30. Simulated (1, 10, 33 V; the model's buffer
    has no output resistance and the PWM no distortion, so these are narrower): 0.910-1.053, 9.909-10.140,
    32.773-33.054 V.
    THR: R703 100k from THR_PWM to C706 100 nF, 10 ms, for the controller's PB0; its leakage, 150 nA at most, flows
    through R703 alone and does not touch THR_F.
+9V3 under 6.2 V
    R714 22.1k over R715 15k: VREF_T at 6.18 V of +9V3 (about 6.15-6.22 V at worst). The raw rail is 7.5-10.2 V;
    below 6.2 V the trips' common-mode range (VCC - 2 V) begins to close on VREF_T, so the latch is set while the
    LM2901AV still works (it runs from 2 V).
Each trip acts within 5 µs: the LM2901AV's response (1.3 µs typical, no maximum), the filters' 0.1-0.3 µs and the
    logic. Simulated, a step through each level with the comparator at 1.3 µs: TRIPPED after 1.55-1.67 µs,
    GATE_OUT 1.56-1.68 µs, KILL past 2.5 V 2.04-2.22 µs.

Trip latch and KILL
    POR_N (U704) holds the latch set from 3V3 at 1.1 V until 120 ms after it passes 2.93 V; OUTPUT_ENABLE falls
    whenever RUN is cleared on the input side or 3V3P dips (the isolator's outputs go low with side 1 unpowered:
    the F option), so the latch is set and stays set when it returns, until the firmware resets it.
    R717 holds TRIP_OK, so Q702's gate, low while U706 is unpowered.
    KILL: R733 39k from MID; with 3V3 or +5V missing it is MID less the leakage of the off parts (Q702 or Q703, 5 µA
    at 150 C; D702 0.2 µA at 7 V): 5 µA x 39k = 0.2 V, so 2.8 V at MID 3 V; above about 10 V D702 holds it at
    9.4-10.6 V. Held low it draws MID / 39k, 0.91 mA at 35.5 V; R733 takes 32 mW. Q703's gate: R734 10k from +5V
    over R735 100k, 4.5 V. Simulated, with 5 µA of leakage and the BSS138s at 1.5 V: 2.80 V at MID 3 V and
    9.84 V at 32 V with 3V3, +5V or both missing; 0.018 V held low; 10.47 V at MID 40 V with D702 at 10.6 V.

Interlock: at least 100 ns between the gate at the primary MOSFET and RECT_DRV, both ways
    A, from GATE_OUT falling to RECT_DRV rising, must cover the link (90 ns most), trips_input's GATE_P to
    GATE_DRV (SN74LVC1G0832 5.9 + SN74LVC1G11 6.2 ns) and the UCC27517A (26 ns): 228.1 ns at least.
    B, from RECT_DRV falling to GATE_OUT rising, needs 100 - 40 - 3.1 - 4 = 52.9 ns at least.
    Timers: R721 3.01k (0.1%) with C711 100 pF (1% C0G), R722 1k with C712 100 pF, to HALF (R723, R724 15k
    0.1%: 0.5 of 3V3, so 3V3 drops out). Added capacitance 6 pF (the switch's S) to 16 pF (the comparator and the
    board). The switch leaves Ron / (R + Ron) at the start (9.8 Ohm most). Comparator offset 4 mV, hysteresis
    none to 0.6 mV.
    RECT_DLY: R736 750 Ohm (1%, 100 ppm/K: 1.65%) and the driver's 75 Ohm at most, C717 100 pF (1% C0G) and 6-16 pF
    (U726's S, U725's input and the board), from empty to U725's rising threshold: 1.5 V / 3.377 V = 0.444 of 3V3
    at the least; at the most the line between the 3 V and 4.5 V rows at 3.248 V, 2.01 V, 0.620. With U726 letting
    go (1-22 ns) and U725's delay 47.6-123.4 ns.
    Emptying: U726 turns on 22 ns at most after RECT_REQ falls and takes C717 (117 pF most) down through 9.8 Ohm;
    with R736 into RECT_REQ's 37.5 Ohm low, 0.19 V at 25 ns, under U725's falling threshold (0.84 V at 3 V, 0.81 V
    at 3.248 V), and none to speak of at 69.1 ns. The gate can follow a new RECT_REQ only once RC_OK is back,
    78.6 ns at the least after RECT_REQ fell (U714 0.7, U715 1.7, the timer 74.9, U718 1.3 ns), or 9.5 ns before
    that, while U714 and U718 have yet to pull it low: 69.1 ns. A RECT_REQ sooner than that comes while RC_OK is
    low and has the full B after it, so the rectifier's driving at once does no harm.
    The longest RECT_REQ a race can leave, delays at their most: one that rose before GATE_CMD by more than
    SN74LVC1G04 + SN74LVC1G11 (U714, U718: 9.5 ns) has pulled RC_OK low already; one that rises later is cut once
    GATE_CMD_N falls, 9.5 ns after GATE_CMD; and a GATE_CMD pulse shorter than U708 and U711 take to answer lets it
    rise again until GC_OK falls (3.3 + 8.2 + 6.2 + 6.2 = 23.9 ns). So 9.5 + 23.9 = 33.4 ns, under the 47.6 ns least.
    A = SN74LVC1G04 + SN74LVC1G74 + timer + RECT_DLY's delay + three SN74LVC1G11 - one: 267.2-476.2 ns.
    B = SN74LVC1G04 + SN74LVC1G74 + timer + two SN74LVC1G11, from RECT_REQ falling, less U713 (RECT_DRV falls one
    SN74LVC1G11 after RECT_REQ, taken at its slowest): 73.7-181.7 ns.
    So the dead times firmware sees are A and B, not its own 50 ns (efficiency: about 0.4-0.6 µs of each 5 µs cycle
    without the rectifier, its body diode carrying). Simulated with the link and trips_input, delays at either
    end, link at 40 and 90 ns, with the firmware's 50 ns dead times, overlapping commands, commands that rise
    together, short pulses (5-80 ns) of either and the rectifier's end swept across the gate's start: at least
    136.9 ns (low corner, 40 ns link), 156.6 ns (low, 90 ns), 236.4 ns (high, 40 ns), 286.8 ns (high, 90 ns).
    And with each part at its own end (eight mixes: the logic, each timer, HALF, the ramp, RECT_DLY's RC and switch
    and U725's two thresholds), each command again 6-300 ns after it ended with the other just before or after,
    and 40 µs of both changing at random on the controller's 5.9 ns ticks: at least 133.9 ns (all low, 40 ns).
    The rectifier's own driver adds 4-26 ns after RECT_DRV falls; with B at its least, 73.7 + 40 + 3.1 + 4 =
    121 ns before the primary turns on, so the rectifier's gate is off with 95 ns to spare even then (bench).
Rectifier on-time and blanking
    From RECT_DLY rising, so the rectifier's own on-time: R725 3.01k from 3V3 into C713 2.2 nF (+ 10-20 pF, U720's
    D and the comparators): tau 6.65 µs; to HALF 4.61 µs. Worst 4.491-4.826 µs with the delays, less U713's at its
    other extreme (limit 4.9 µs; 4.3 µs is above anything firmware sends). Blanking: R726 107k over R727 3.16k,
    0.02869 of 3V3: 193 ns; worst 156.1-303.4 ns. Simulated: 4.497-4.822 µs; with no current from the start the
    rectifier is driven for 167 ns at the low corner.
Zero current
    Q701 (BSS131) passes VSW to VSW_S while VSW is low and stops it at its gate (3V3 through R728 1k, C714 10 nF)
    less its threshold: VSW_S stays under about 2.5 V with VSW at 110 V. C715 1 nF and R729 100k hold VSW_S while
    VSW rises; R730 2.2k and D701 (BAT54S to COM and 3V3) keep U724's input within its supply +-0.3 V: at VSW =
    -1 V, (1 - 0.28) / 2.2k = 0.33 mA, 0.28 V most across the lower diode. U724's +IN is -3.19 mV (R732 4.7M from
    -5V over R731 3k); its offset, 6.5 mV at 25 C, puts the point anywhere from -9.7 to +3.3 mV of drain voltage;
    no tighter figure is needed, as stopping early leaves the body diode to carry the rest. D701's leakage when
    hot flows through R730 and moves the point up, the early side too. Simulated, VSW from -1 to 110 V slowly and
    in 20 ns edges, the BSS131 at 0.8 and 1.8 V, 3V3 at its ends: -0.283 to 3.270 V (the BSS131's model passes
    more current than the part, so its source sits higher than it would).

Back-powering (one side or one rail off)
    The models have no input clamps, so this is a count. Every controller pin here (GATE_CMD, RECT_CMD, TRIP_RESET,
    TRIPPED, THR) meets only resistors, capacitors and LVC pins on 3V3, the controller's own rail: none can feed
    3V3. While 3V3 is off and VREF_T up (+9V3 comes first), the isolator's TRIP_PWM output is undetermined (SLLSER1H
    p. 29) and the link sheet's R502 (100 kOhm to COM) holds it: 0.45 V with U702's 5 µA of input leakage, under its
    0.7 V low level, so THR_PWM, THR_F and THR stay at COM and nothing flows into PB0. PB0 is TT_a: no positive
    injection below 4 V, 2 µA of leakage at most above its VDD (DS12589 Rev 6 pp. 70, 111). R502 loads the isolator
    by 33 µA, and U702 rebuffers from VREF_T, so it adds nothing to the threshold's sum. FAULT_N's pull-up and the
    LM2901AV's open-collector outputs cannot source; its inputs take 36 V with VCC at 0. +5V reaches only Q703's
    gate (R734); -5V only R732 (4.7 MOhm). With 3V3 off, Q701's gate is at COM, so VSW_S stays at COM (R729) and
    D701's upper diode carries only Coss's charge. GATE_OUT and the other outputs drive the ISO7762F (link sheet)
    and the UCC27517A (takes -6 to 20 V whatever its VDD), both on the same 3V3. Only one side powered: GATE_OUT is
    low (U719 unpowered, the isolator's F default), and KILL holds the output off from MID.

Loads
    3V3: TLV3501 5 mA; four TLV3201 0.26 mA; 13 LVC parts, four switches and U704 0.16 mA; HALF 0.11 mA, V_RBLANK
    30 µA; the timers while held: R721 1.1 mA (while GATE_CMD is high), R722 3.3 mA (while RECT_REQ is high), R725
    1.1 mA (while RECT_DLY is low); R736 4.4 mA for the 75 ns it charges C717; FAULT_N 0.33 mA when a fault is
    present. About 10 mA at most.
    +9V3: REF3425 95 µA and its load (U702 and the filters' 0.5 mA most, R706 and R710 none at rest); LM2901AV
    2.5 mA; R714-R715 0.25 mA. About 3.4 mA. +5V: R734-R735 0.45 mA. -5V: 1.1 µA.
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "hardware" / "tools"))

import sheet  # noqa: E402

s = sheet.Sheet("Trips, isolated side: levels, latch, KILL, interlock, rectifier", paper="A2")
flags = iter(range(1, 20))
tps = iter(range(701, 760))

SHAPES = {"COM": "passive", "+9V3": "passive", "+5V": "passive", "-5V": "passive", "3V3": "passive",
          "MID": "passive", "OUT": "passive", "VSW": "passive", "GATE_CMD": "input", "RECT_CMD": "input",
          "TRIP_RESET": "input", "TRIP_PWM": "input", "OUTPUT_ENABLE": "input", "GATE_OUT": "output",
          "RECT_DRV": "output", "TRIPPED": "output", "KILL": "output", "THR": "output"}
ROT = {"r": 0, "u": 90, "l": 180, "d": 270}
STEP = {"r": (1, 0), "u": (0, -1), "l": (-1, 0), "d": (0, 1)}

# the cells: ICs at their centres, passives in a column through the centre
X = [40.64 + 63.5 * i for i in range(9)]
Y = [93.98 + 53.34 * j for j in range(6)]
SUPPLIES = {"3V3", "COM", "+9V3", "VREF_T", "+5V", "-5V"}


def label(net, at, d):
    """A port for the sheet's ports, else a local label, at a wire's end that runs in direction d."""
    if net in SHAPES:
        s.port(net, at, rot=ROT[d], shape=SHAPES[net])
    else:
        s.local(net, at, rot=ROT[d])


def stub(pin, net, d, length=2.54):
    dx, dy = STEP[d]
    end = (round(pin[0] + dx * length, 2), round(pin[1] + dy * length, 2))
    s.wire(pin, end)
    label(net, end, d)


def side(pin, at):
    dx, dy = pin[0] - at[0], pin[1] - at[1]
    if abs(dx) >= abs(dy):
        return "r" if dx > 0 else "l"
    return "d" if dy > 0 else "u"


def bent(pin, net, d, at):
    """A pin above or below the body: a short wire out, then sideways away from the centre to a label that reads
    across the page."""
    dx, dy = STEP[d]
    corner = (pin[0], round(pin[1] + dy * 2.54, 2))
    way = "l" if pin[0] <= at[0] else "r"
    end = (round(corner[0] + STEP[way][0] * 5.08, 2), corner[1])
    s.wire(pin, corner, end)
    label(net, end, way)


def place(lib, ref, value, at, key, nets, rot=0, unit=1, mirror=None):
    """A part whose every pin in nets runs a short wire away from the body to its net's label; None: unconnected.
    Signals above or below the body turn to read across the page; supplies there run straight."""
    p = s.part(lib, ref, value, at, rot=rot, unit=unit, mirror=mirror, part=key)
    for pin, net in nets.items():
        c = p[pin]
        d = side(c, at)
        if net is None:
            s.no_connect(c)
        elif d in "ud" and net not in SUPPLIES:
            bent(c, net, d, at)
        else:
            stub(c, net, d)
    return p


def passives(x, y, items):
    """Two-pin parts across a column at x, one under another from y, each from a net on its left to one on its
    right: (ref, value, key, left net, right net). Device:R or Device:C by the reference."""
    for i, (ref, value, key, a, b) in enumerate(items):
        lib = "Device:R" if ref.startswith("R") else "Device:C"
        place(lib, ref, value, (x, round(y + 10.16 * i, 2)), key, {"1": a, "2": b}, rot=90)


def note(text, at):
    s.note(text, at)


def flag(net, at):
    """PWR_FLAG on a supply that only ports bring here."""
    end = (at[0], round(at[1] + 2.54, 2))
    s.part("power:PWR_FLAG", f"#FLG07{next(flags):02d}", "PWR_FLAG", at)
    s.wire(at, end)
    label(net, end, "d")


def tp(net, at):
    """A test point with a short wire down to its net's label."""
    s.part("Connector:TestPoint", f"TP{next(tps)}", "", at)
    stub(at, net, "d", 2.54)


def lvc11(ref, at, a, b, c, y, vcc="3V3"):
    return place("74xGxx:74LVC1G11", ref, "SN74LVC1G11", at, "sn74lvc1g11",
                 {"1": a, "3": b, "6": c, "4": y, "5": vcc, "2": "COM"})


def lvc04(ref, at, a, y):
    return place("74xGxx:74LVC1G04", ref, "SN74LVC1G04", at, "sn74lvc1g04",
                 {"1": None, "2": a, "4": y, "5": "3V3", "3": "COM"})


def lvc74(ref, at, clk, d, pre, clr, q, qn):
    return place("74xGxx:74AUC1G74", ref, "SN74LVC1G74", at, "sn74lvc1g74",
                 {"C": clk, "D": d, "~{PRE}": pre, "~{CLR}": clr, "Q": q, "~{Q}": qn, "VCC": "3V3", "GND": "COM"})


def tlv3201(ref, at, inp, inn, out):
    return place("upsu:TLV3201", ref, "TLV3201", at, "tlv3201",
                 {"IN+": inp, "IN-": inn, "OUT": out, "VCC": "3V3", "GND": "COM"})


def tmux(ref, at, which, d, s_, sel):
    key = which.lower()
    return place(f"Analog_Switch:{which}DBV", ref, which, at, key, {"1": d, "2": s_, "4": sel, "5": "3V3", "3": "COM"})


s.note("Trips, isolated side (design 4.4): nothing here needs firmware. Every net that leaves is a port; "
       "COM is the isolated side's ground.", (25.4, 22.86), size=2)

# ------------------------------------------------------------------------------------------- supplies
note("3V3: one 100 nF beside each part's supply pin (C721 at U704, C722 at U705 and so on to C743 at U726).\n"
     "+9V3: C701 at U701's input, C710 at U703. VREF_T: C702 (1 µF) at U701's output, C703 at U702.", (25.4, 30.48))
caps = [f"C{n}" for n in range(721, 744)]
xs = [33.02 + 10.16 * i for i in range(len(caps))]
s.wire((27.94, 43.18), (xs[-1], 43.18))
s.wire((27.94, 58.42), (xs[-1], 58.42))
for x in xs[:-1]:
    s.junction((x, 43.18))
    s.junction((x, 58.42))
label("3V3", (27.94, 43.18), "l")
label("COM", (27.94, 58.42), "l")
for x, ref in zip(xs, caps):
    c = s.part("Device:C", ref, "100n", (x, 50.8), part="c100n_0603")
    s.wire((x, 43.18), c["1"])
    s.wire(c["2"], (x, 58.42))
for i, (ref, value, key, top) in enumerate((("C701", "100n", "c100n_0603", "+9V3"),
                                            ("C710", "100n", "c100n_0603", "+9V3"),
                                            ("C702", "1u", "c1u_0603", "VREF_T"),
                                            ("C703", "100n", "c100n_0603", "VREF_T"))):
    place("Device:C", ref, value, (266.7 + 10.16 * i, 50.8), key, {"1": top, "2": "COM"})
flag("3V3", (304.8, 40.64))
flag("COM", (320.04, 40.64))
flag("+9V3", (335.28, 40.64))

# ------------------------------------------------------------------------------------------- test points
TEST_POINTS = ["VREF_T", "MID_S", "OUT_S33", "OUT_S", "THR_F", "P9_S", "FAULT_N", "TRIP_SET_N", "POR_N", "TRIPPED",
               "TRIP_OK", "KILL", "HALF", "GATE_HOLD", "GATE_TMR", "GATE_CHG", "GC_OK", "RECT_HOLD", "RECT_TMR",
               "RECT_CHG", "RC_OK", "RECT_REQ", "RECT_RC", "RECT_DLY", "RECT_RAMP", "RECT_TIMEOUT", "RECT_BLANK_DONE",
               "RECT_OK", "VSW_C", "ZC_N", "GATE_OUT", "RECT_DRV"]
note("Test points, one on every trip signal", (353.06, 30.48))
for i, net in enumerate(TEST_POINTS):
    tp(net, (355.6 + 6.35 * i, 43.18))

# ------------------------------------------------------------------------------------------- reference, threshold
note("The trips' own 2.5 V (REF3425; nothing here meets VREF) and TRIP_PWM,\nswitched between COM and VREF_T by U702, "
     "filtered to THR_F (470 µs + 470 µs)", (X[0] - 15.24, Y[0] - 27.94))
place("upsu:REF3425", "U701", "REF3425", (X[0], Y[0]), "ref3425",
      {"IN": "+9V3", "EN": "+9V3", "GND_F": "COM", "GND_S": "COM", "OUT_F": "VREF_T", "OUT_S": "VREF_T"})
lvc11("U702", (X[1], Y[0]), "TRIP_PWM", "VREF_T", "VREF_T", "THR_PWM", vcc="VREF_T")
passives(X[2], Y[0] - 15.24, [("R701", "4.7k", "r4k7_0603", "THR_PWM", "THR_1"),
                              ("C704", "100n", "c100n_0603", "THR_1", "COM"),
                              ("R702", "1k", "r1k_0603", "THR_1", "THR_F"),
                              ("C705", "470n", "c470n_0603", "THR_F", "COM")])
passives(X[3], Y[0] - 15.24, [("R703", "100k", "r100k_0603", "THR_PWM", "THR"),
                              ("C706", "100n", "c100n_0603", "THR", "COM"),
                              ("R706", "3.16k", "r3k16_01_0603", "VREF_T", "MID_REF"),
                              ("R710", "3.16k", "r3k16_01_0603", "VREF_T", "OUT33_REF")])

# ------------------------------------------------------------------------------------------- fixed trips
note("Dividers for MID over 35 V, OUT over 33 V, OUT over THR and +9V3 under 6.2 V (0.1%);\n"
     "MID_REF and OUT33_REF match the dividers' resistance, so the bias currents cancel", (X[4] - 15.24, Y[0] - 27.94))
passives(X[4], Y[0] - 15.24, [("R704", "44.2k", "r44k2_01_0603", "MID", "MID_S"),
                              ("R705", "3.4k", "r3k4_01_0603", "MID_S", "COM"),
                              ("C707", "100p", "c100p_np0_0603", "MID_S", "COM")])
passives(X[5], Y[0] - 15.24, [("R707", "41.2k", "r41k2_01_0603", "OUT", "OUT_S33T"),
                              ("R708", "280", "r280r_01_0603", "OUT_S33T", "OUT_S33"),
                              ("R709", "3.4k", "r3k4_01_0603", "OUT_S33", "COM"),
                              ("C708", "100p", "c100p_np0_0603", "OUT_S33", "COM")])
passives(X[6], Y[0] - 15.24, [("R711", "64.9k", "r64k9_01_0603", "OUT", "OUT_D"),
                              ("R712", "4.99k", "r4k99_01_0603", "OUT_D", "COM"),
                              ("R713", "1k", "r1k_01_0603", "OUT_D", "OUT_S"),
                              ("C709", "100p", "c100p_np0_0603", "OUT_S", "COM")])
passives(X[7], Y[0] - 15.24, [("R714", "22.1k", "r22k1_01_0603", "+9V3", "P9_S"),
                              ("R715", "15k", "r15k_01_0603", "P9_S", "COM"),
                              ("R716", "10k", "r10k_0603", "3V3", "FAULT_N")])
note("U703 (LM2901AV, on +9V3): open collector, 4 mV over temperature (the offset is x14 at MID and OUT); any "
     "comparator pulls FAULT_N low", (X[0] - 15.24, Y[1] - 22.86))
LM = {"1": "FAULT_N", "2": "FAULT_N", "13": "FAULT_N", "14": "FAULT_N", "6": "MID_S", "7": "MID_REF",
      "4": "OUT_S33", "5": "OUT33_REF", "8": "OUT_S", "9": "THR_F", "10": "VREF_T", "11": "P9_S", "3": "+9V3",
      "12": "COM"}
for unit, x in zip(range(1, 6), X[:5]):
    p = s.part("Comparator:LM339", "U703", "LM2901AV", (x, Y[1]), unit=unit, part="lm2901av")
    for pin in p.pins:
        stub(p[pin], LM[pin], side(p[pin], (x, Y[1])))

# ------------------------------------------------------------------------------------------- KILL
note("KILL from MID: high unless both TRIP_OK and +5V hold it low,\nso with 3V3 or +5V missing it holds SET down; "
     "D702 keeps it under 10.6 V", (X[5] - 15.24, Y[1] - 22.86))
passives(X[5], Y[1] - 10.16, [("R733", "39k", "r39k_0603", "MID", "KILL"),
                              ("R734", "10k", "r10k_0603", "+5V", "KILL_5V"),
                              ("R735", "100k", "r100k_0603", "KILL_5V", "COM")])
place("Device:D_Zener", "D702", "BZT52C10", (X[6] - 7.62, Y[1]), "bzt52c10", {"1": "KILL", "2": "COM"}, rot=270)
place("Transistor_FET:BSS138", "Q702", "BSS138", (X[7] - 12.7, Y[1] - 7.62), "bss138",
      {"G": "TRIP_OK", "D": "KILL", "S": "KILL_M"})
place("Transistor_FET:BSS138", "Q703", "BSS138", (X[8] - 12.7, Y[1] + 7.62), "bss138",
      {"G": "KILL_5V", "D": "KILL_M", "S": "COM"})

# ------------------------------------------------------------------------------------------- the trip latch
note("Trip latch: set while FAULT_N, OUTPUT_ENABLE or POR_N is low; cleared only by a rising edge of TRIP_RESET with "
     "none of them low.\nTRIP_OK (Q-bar) holds GATE_OUT, the rectifier and KILL off.", (X[0] - 15.24, Y[2] - 27.94))
place("Power_Supervisor:LM809", "U704", "TPS3809K33", (X[0], Y[2]), "tps3809k33",
      {"VCC": "3V3", "GND": "COM", "~{RESET}": "POR_N"})
lvc11("U705", (X[1], Y[2]), "FAULT_N", "OUTPUT_ENABLE", "POR_N", "TRIP_SET_N")
lvc74("U706", (X[2] + 7.62, Y[2]), "TRIP_RESET", "COM", "TRIP_SET_N", "3V3", "TRIPPED", "TRIP_OK")
passives(X[4], Y[2] - 15.24, [("R717", "100k", "r100k_0603", "TRIP_OK", "COM"),
                              ("R718", "100k", "r100k_0603", "GATE_CMD", "COM"),
                              ("R719", "100k", "r100k_0603", "RECT_CMD", "COM"),
                              ("R720", "100k", "r100k_0603", "TRIP_RESET", "COM")])
note("The controller's inputs rest low (100k);\nTRIP_OK is low with 3V3 off", (X[5] - 12.7, Y[2] - 2.54))

# ------------------------------------------------------------------------------------------- interlock, gate side
note("Interlock, gate side: from GATE_CMD falling, the rectifier waits for U709's timer (3.01k, 100 pF) to reach "
     "HALF. U708 holds the timer empty after any GATE_CMD pulse, however short,\nuntil U710 sees it below HALF. "
     "The gate has priority: RECT_REQ needs GATE_CMD low.", (X[0] - 15.24, Y[3] - 27.94))
lvc04("U707", (X[0], Y[3]), "GATE_CMD", "GATE_CMD_N")
lvc74("U708", (X[1], Y[3]), "COM", "COM", "GATE_CMD_N", "GATE_CHG", "GATE_HOLD", "GATE_HOLD_N")
tmux("U709", (X[2], Y[3]), "TMUX1101", "COM", "GATE_TMR", "GATE_HOLD")
passives(X[3], Y[3] - 15.24, [("R721", "3.01k", "r3k01_01_0603", "3V3", "GATE_TMR"),
                              ("C711", "100p", "c100p_np0_0603", "GATE_TMR", "COM"),
                              ("R723", "15k", "r15k_01_0603", "3V3", "HALF"),
                              ("R724", "15k", "r15k_01_0603", "HALF", "COM")])
tlv3201("U710", (X[4], Y[3]), "GATE_TMR", "HALF", "GATE_CHG")
lvc11("U711", (X[5], Y[3]), "GATE_CHG", "GATE_HOLD_N", "TRIP_OK", "GC_OK")
lvc11("U712", (X[6], Y[3]), "RECT_CMD", "GATE_CMD_N", "GC_OK", "RECT_REQ")
lvc11("U713", (X[7], Y[3]), "RECT_REQ", "RECT_OK", "RECT_DLY", "RECT_DRV")
lvc11("U719", (X[8], Y[3]), "GATE_CMD", "TRIP_OK", "RC_OK", "GATE_OUT")

# ------------------------------------------------------------------------------------------- interlock, rectifier side
note("Interlock, rectifier side: from RECT_REQ falling, the gate waits for U716's timer (1k, 100 pF) to reach HALF; "
     "U715 as U708. The rectifier's own limits: U720's ramp (3.01k, 2.2 nF)\nfrom RECT_DLY rising ends it at the "
     "on-time limit (U721) and blanks the zero-current comparator (U722).", (X[0] - 15.24, Y[4] - 27.94))
lvc04("U714", (X[0], Y[4]), "RECT_REQ", "RECT_REQ_N")
lvc74("U715", (X[1], Y[4]), "COM", "COM", "RECT_REQ_N", "RECT_CHG", "RECT_HOLD", "RECT_HOLD_N")
tmux("U716", (X[2], Y[4]), "TMUX1101", "COM", "RECT_TMR", "RECT_HOLD")
passives(X[3], Y[4] - 15.24, [("R722", "1k", "r1k_01_0603", "3V3", "RECT_TMR"),
                              ("C712", "100p", "c100p_np0_0603", "RECT_TMR", "COM"),
                              ("R725", "3.01k", "r3k01_01_0603", "3V3", "RECT_RAMP"),
                              ("C713", "2.2n", "c2n2_np0_0603", "RECT_RAMP", "COM")])
tlv3201("U717", (X[4], Y[4]), "RECT_TMR", "HALF", "RECT_CHG")
lvc11("U718", (X[5], Y[4]), "RECT_CHG", "RECT_HOLD_N", "RECT_REQ_N", "RC_OK")
tmux("U720", (X[6], Y[4]), "TMUX1102", "RECT_RAMP", "COM", "RECT_DLY")
tlv3201("U721", (X[7], Y[4]), "RECT_RAMP", "HALF", "RECT_TIMEOUT")
passives(X[8], Y[4] - 5.08, [("R726", "107k", "r107k_01_0603", "3V3", "V_RBLANK"),
                             ("R727", "3.16k", "r3k16_01_0603", "V_RBLANK", "COM")])

# ------------------------------------------------------------------------------------------- zero current
note("Zero current: the TLV3501 reads VSW through the BSS131 cascode (its gate at 3V3, so VSW_S stays below about "
     "2.5 V with VSW up to 110 V) and the BAT54S clamp;\nZC_N falls once the drain rises past -3.2 mV. U723 stops "
     "the rectifier at that, after the blanking, or at the on-time limit.", (X[0] - 15.24, Y[5] - 27.94))
place("Transistor_FET:BSS138", "Q701", "BSS131", (X[0], Y[5]), "bss131", {"G": "VSW_G", "D": "VSW", "S": "VSW_S"})
passives(X[1], Y[5] - 15.24, [("R728", "1k", "r1k_0603", "3V3", "VSW_G"),
                              ("C714", "10n", "c10n_0603", "VSW_G", "COM"),
                              ("C715", "1n", "c1n_np0_0603", "VSW_S", "COM"),
                              ("R729", "100k", "r100k_0603", "VSW_S", "COM")])
passives(X[2], Y[5] - 15.24, [("R730", "2.2k", "r2k2_0603", "VSW_S", "VSW_C")])
place("Diode:BAT54S", "D701", "BAT54S", (X[2], Y[5] + 5.08), "bat54s", {"1": "COM", "2": "3V3", "3": "VSW_C"})
passives(X[3], Y[5] - 15.24, [("R731", "3k", "r3k_0603", "ZC_REF", "COM"),
                              ("R732", "4.7M", "r4m7_0603", "-5V", "ZC_REF"),
                              ("C716", "10n", "c10n_0603", "ZC_REF", "COM")])
place("Comparator:TLV3501AIDBV", "U724", "TLV3501", (X[4], Y[5]), "tlv3501",
      {"1": "VSW_C", "3": "ZC_REF", "2": "COM", "4": "3V3", "5": "ZC_N", "6": "COM"})
tlv3201("U722", (X[5], Y[5]), "RECT_RAMP", "V_RBLANK", "RECT_BLANK_DONE")
lvc74("U723", (X[6] + 7.62, Y[5]), "RECT_TIMEOUT", "3V3", "ZC_N", "RECT_BLANK_DONE", None, "RECT_OK")

# ------------------------------------------------------------------------------------------- the rectifier's delay
note("RECT_DLY: RECT_REQ through R736 and C717, 48-124 ns to U725's threshold.\nRECT_DRV needs it, so a RECT_REQ "
     "the gate cuts short never reaches the rectifier.\nU726 empties C717 while RECT_REQ is low, so each delay starts "
     "from none.", (X[6] - 15.24, Y[2] - 27.94))
passives(X[6], Y[2] - 5.08, [("R736", "750", "r750r_0603", "RECT_REQ", "RECT_RC"),
                             ("C717", "100p", "c100p_np0_0603", "RECT_RC", "COM")])
tmux("U726", (X[6], Y[2] + 20.32), "TMUX1102", "COM", "RECT_RC", "RECT_REQ")
for unit, at, nets in ((1, Y[2] - 12.7, {"1": "RECT_RC", "7": "RECT_DLY"}), (2, Y[2] + 7.62, {"6": "COM", "2": None}),
                       (3, Y[2] + 27.94, {"3": "COM", "5": None})):
    place("74xGxx:74LVC3G17", "U725", "SN74LVC3G17", (X[7], at), "sn74lvc3g17", nets, unit=unit)
place("74xGxx:74LVC3G17", "U725", "SN74LVC3G17", (X[8], Y[2]), "sn74lvc3g17", {"VCC": "3V3", "GND": "COM"}, unit=4)

s.save(ROOT / "hardware" / "channel" / "trips_output.kicad_sch")
