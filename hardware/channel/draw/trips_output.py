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
(through GC_OK, U711) and holds KILL low. KILL comes from MID through R733, R741 and R742 (39.2k) and is held low by
Q702 (TRIP_OK) and Q703 (+5V) in series, so it rises when the latch is set and when +5V is lost and at rest. V3_BAD,
from U729 on +5V, is high while 3V3 is under VREF_T: Q704 then turns Q703 off, and the rectifier's driver is held off
(flyback sheet), whatever the logic on 3V3 does. That needs +5V at 3.1 V or more (3V3 is bad, below).
The interlock gives the gate priority: GATE_OUT = GATE_CMD and TRIP_OK and RC_OK (U719); RECT_REQ = RECT_CMD and not
GATE_CMD and GC_OK (U712); RECT_DRV = RECT_REQ and RECT_OK and RECT_DLY (U713), RECT_DLY being RECT_REQ through R736
beside R743 and C717 and the Schmitt buffer U725, with U726 emptying C717 while RECT_REQ is low. GC_OK says the gate
timer (R721 beside R739 and R744, C711) has run to HALF since GATE_CMD last fell; RC_OK the same for the rectifier timer
(R722 and R740, C712) since RECT_REQ fell, and RECT_REQ is low. Each timer's switch (U709, U716, TMUX1102, on while SEL
is low) is held on, through an inverter (U727, U728), by a flip-flop (U708, U715) whose PRE-bar the request pulls low, a
level, so a pulse of any width sets it; only the timer's comparator (U710, U717), once the capacitor is below HALF,
clears it. With PRE-bar and CLR-bar both low Q stays high (SCES794G p. 10), so the switch stays on while the request is;
Q-bar is high then too, so it cannot turn a TMUX1102 on in the inverter's place. The timer then starts from empty when
the request ends.
RECT_DLY is there for a race: GATE_CMD can rise while a RECT_REQ is on its way, too late for RC_OK to have fallen
and too early for GATE_CMD_N to have stopped it (at first a 5 ns rectifier command 10 ns before the gate's left
63 ns). RECT_DRV waits for RECT_REQ to have been high longer than any RECT_REQ such a race can leave, so the
rectifier never sees one, and a RECT_REQ that lasts that long has already held GATE_OUT off through RC_OK. The
delay must start from empty: through R736 and R743 alone C717 takes over 100 ns to run down after a long RECT_REQ, and a
RECT_CMD again 90-120 ns later, with GATE_CMD just after, drove the rectifier at once and left the gate 48 ns
behind it. U726 (TMUX1102, on while SEL is low) empties it through R738, long before RC_OK can let the gate in.
The rectifier's own limits: U720 holds RECT_RAMP at COM, through R747 and R748, while RECT_DLY is low; from its rise R725
charges C713 through the same two. U721 stops the rectifier at the on-time limit (the ramp at HALF) by clocking U723;
U722's BLANK_DONE holds U723 clear for the first 160-300 ns; after that ZC_N low (zero current, U724) presets it. U723's Q-bar is RECT_OK.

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
        most (p. 6); 65 µA; bias 5 nA most, CMRR 60 dB and PSRR 65 dB least at 5 V, the last two at 25 C (p. 5); inputs
        clamped to both supplies (p. 4). TLV3501, TI SBOS321E: pins p. 3; offset 6.5 mV most at 25 C (p. 5); inputs to
        0.2 V beyond the rails, clamped beyond 0.3 V (pp. 4-5); delay 6.4 ns most at 20 mV, 12 ns over temperature at
        5 mV (p. 6); 5 mA most (p. 6); on while SHDN is more than 1.7 V below V+ (p. 5).
    TMUX1102, TI SCDS410D: 9.8 Ohm most at 3.3 V (p. 6), 3.7 Ohm typical, no least; S 6 pF (p. 6); tTRAN 22 ns
        most (p. 7); SEL takes 6 V whatever VDD is, and S or D 300 mA at the peak to 85 C, 180 mA at 125 C (p. 4).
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
REF3425 0.096%. A value made of several parts from the kit takes each part's own (tests/hw_common.py Network). The
LM2901AV's bias currents: each input 0-500 nA, the two within 200 nA of each other.

MID over 35 V and OUT over 33 V
    MID: R704 44.2k over R705 3.4k, k = 0.071429, 2.5 V at 35.00 V; R706 3.16k from VREF_T to IN+ against the
    divider's 3.157k. OUT: R707 41.2k + R708 280 over R709 3.4k, k = 0.075758, 33.00 V; R710 3.16k against 3.142k.
    C707, C708 (100 pF): 0.32 µs against spikes. The bias currents' share is at most 200 nA x 3.16k = 0.63 mV.
    High corner: VREF 2.50239 V; + 4 mV offset; + 0.64 mV bias; dividers 0.26% apart: MID 35.270 V, OUT 33.254 V.
    Low corner: MID 34.732 V, OUT 32.748 V. Limits 34.5-35.5 and 32.7-33.3 V. Simulated (the drawn sheet, same corners,
    a slow ramp less the comparator's 1.3 µs): MID 34.733-35.271 V, OUT 32.749-33.254 V.
OUT over THR
    TRIP_PWM (20 kHz, duty = threshold / 35 V) switches U702, on VREF_T, between COM and VREF_T, so the isolator's
    own levels do not matter; 100% is 2.5 V, 35 V at the output. R701 3.01k + R753 1k, C704 100 nF, R702 1k,
    C705 470 nF: 401 µs and 470 µs; ripple at THR_F 1.3 mV p-p at 50% (18 mV at the output), 2.7 mV with each capacitor
    at its least (0.34 µF for C705: 10%, 15% for temperature, and its typical DC-bias curve less an allowance,
    tests/hw_common.py ceramic). R711 44.2k over R712 3.4k, MID's
    divider, k = 0.071429, and R713 2.2k to IN-, so IN- sees 5.357k against IN+'s 5.01k.
    Error terms at the output (x 14.0): offset 4 mV; VREF 0.096%; the dividers 0.26% each way; the buffer's output
    resistance, duty (1 - duty) VREF_T (Rol - Roh) / 4.01k, from +37.5 Ohm to -75 Ohm (12 mV at THR_F at 50%
    the low way, 1.3 mV at 1 V); the bias currents (at most 1.2 mV); the link's pulse width distortion, 7.9 ns at 20 kHz
    (0.4 mV); half the ripple.
    Worst, against +-(2% + 100 mV): 1 V 0.895-1.093; 2 V 1.870-2.110; 5 V 4.801-5.156; 10 V 9.710-10.220;
    17.5 V 17.13-17.78; 25 V 24.62-25.31; 33 V 32.69-33.29. The least margin is 0.8 mV, at 5 V. Simulated (1, 10, 33 V; the model's buffer
    has no output resistance and the PWM no distortion, so these are narrower): 0.911-1.053, 9.908-10.138,
    32.762-33.054 V.
    TRIP_PWM lost at 0.2 ms, 4.13 V set, OUT at 3.3 V: KILL at about 0.90 ms at nominal (by hand; 0.99 ms
    simulated with R701 alone at 4.7k), by 1.2 ms wanted, both in the test's time: 0.70 and 1.0 ms after the loss.
    The nominal test's gate window (tests/test_trips.py) opened at 1 ms; by ruling it opens at the limit, 1.2 ms. With every part of the path at its slow end, C704 and C705 each 10% high and a
    further 15% for temperature, 1.193 ms (tests/test_hw_trips_output.py); it was 1.332 ms with R701 alone at 4.7k.
    Why 4.01k: the resistor is held from both sides. The kit's next single value under 4.7k, 3.4k, gives 1.082 ms, but
    the buffer's output resistance and the ripple then take the least threshold out of its band: 4.782 V at 5 V set and
    9.681 V at 10 V. 3.16k, 3.01k and 2.2k are worse; 4.2k would be late again, at 1.228 ms.
    THR: R703 100k from THR_PWM to C706 100 nF, 10 ms, for the controller's PB0; its leakage, 150 nA at most, flows
    through R703 alone and does not touch THR_F.
+9V3 under 6.2 V
    R714 22.1k over R715 15k: VREF_T at 6.18 V of +9V3 (about 6.15-6.22 V at worst). The raw rail is 7.5-10.2 V;
    below 6.2 V the trips' common-mode range (VCC - 2 V) begins to close on VREF_T, so the latch is set while the
    LM2901AV still works (it runs from 2 V).
Each trip acts within 5 µs: the LM2901AV's response (1.3 µs typical, no maximum), the filters' 0.1-0.3 µs and the
    logic. Simulated, a step through each level with the comparator at 1.3 µs: TRIPPED after 1.55-1.65 µs,
    GATE_OUT 1.56-1.66 µs, KILL past 2.5 V 2.04-2.21 µs.

Trip latch and KILL
    POR_N (U704) holds the latch set from 3V3 at 1.1 V until 120 ms after it passes 2.93 V; OUTPUT_ENABLE falls
    whenever RUN is cleared on the input side or 3V3P dips (the isolator's outputs go low with side 1 unpowered:
    the F option), so the latch is set and stays set when it returns, until the firmware resets it.
    R717 holds TRIP_OK, so Q702's gate, low while U706 is unpowered.
    KILL: R733, R741 and R742, 22k + 15k + 2.2k = 39.2k, from MID; with 3V3 or +5V missing and at rest it is MID less
    the leakage of the off parts (Q702 or Q703, 5 µA at 150 C; D702 0.2 µA at 7 V): 5 µA x 39.2k = 0.2 V, so 2.8 V at MID 3 V; above
    about 10 V D702 holds it at 9.4-10.6 V. Held low it draws MID / 39.2k, 0.92 mA at 35.5 V at most; R733 takes 18 mW.
    Q703's gate: R734 10k from +5V over R735 100k, 4.5 V. Simulated, with 5 µA of leakage and the BSS138s at 1.5 V: 2.80
    V at MID 3 V and 9.84 V at 32 V with 3V3, +5V or both missing and at rest; 0.018 V held low; 10.47 V at MID 40 V with
    D702 at 10.6 V. With 3V3 bad and +5V part-way down KILL is not guaranteed (below).
3V3 is bad (protection gaps design, section 7.1)
    Under 1.7 V nothing on 3V3 is counted on, and a lost 3V3 rests at 1.43 V; over 2.87 V the supervisor may not have
    set the latch. U729 (TLV3201 on +5V) compares 3V3 with VREF_T: 2.5 V, whatever +5V is. A divider from +5V would fall
    with a sagging +5V. Level 2.483-2.517 V: VREF_T 2.4 mV, offset 4 mV, 5 nA in each 1M of opposite sign 10.2 mV,
    hysteresis 0.6 mV (typical only), rejection 0.2 mV.
    R745, R746 1M: a lost +5V takes 3V3's and VREF_T's current through U729's input clamps, and Q703's gate must stay
    under 0.146 V. With U402's own pull-up through U729's output it is at 0.101 V (0.070 V without this circuit),
    near-nominal: 0.104 V with each resistor at its own worst end.
    C747 100 pF: against edges coupled into a 1M node. 0.113 ms at the longest, so at 3V3's fastest fall, 3.9 V/ms, U729
    acts at 2.05 V. The 3.9 V/ms rests on typical bias curves less an allowance; up to 6.9 V/ms it acts by 1.7 V. After
    an instant step it takes 36-87 µs to 1.7 V or less, and 0.84 ms to 0.5 mV under the level; until then KILL and the
    rectifier rest on the logic (known open).
    With 3V3 under 1.65 V and +5V between 0.160 V, where Q703 turns off by itself, and 3.10 V, from where V3_BAD is sure
    to turn it off, KILL is not guaranteed (known open: tests/test_hw_board.py).
    V3_BAD's pull-down, R436 beside R437 (751 Ohm), is on the flyback sheet. High, V3_BAD is 2.99 V at least: U729 gives
    4 mA or is within 0.35 V of +5V (pp. 5, 6); Q704 is rated from 2.75 V and U402 reads 2.4 V as high. Q703's gate is
    then at 5 mV. No hysteresis is added: at the level the latch is held set, so nothing follows a V3_BAD that chatters.
Why Q702 and Q703 are not linear.py's BSS138BK, nor Q801 a BSS138LT1G
    One type cannot do both. Q801 must be fully on at KILL's 2.5 V: the BSS138BK's on-resistance is given from 2.5 V
    (Nexperia Rev 1 p. 6), the BSS138LT1G's only from 2.75 V. Q703 must be off with +5V lost, its gate then at 0.101 V
    (tests/test_hw_board.py): it may sink 12.4 µA for KILL to reach 2.5 V at MID 3 V. A BSS138BK at its least threshold
    (Fig. 12: 0.286 V at 0.25 mA, 90 C), less Fig. 7's 0.178 V from there to 12.4 µA, in proportion to absolute
    temperature 0.217 V at 90 C, does that at 0.069 V: too low. The BSS138LT1G's limit is 0.146 V. The BSS138BK's
    leakage (10 µA at 150 C) would also bring KILL down from 2.79 to 2.60 V at MID 3 V.

Interlock: at least 100 ns between the gate at the primary MOSFET and RECT_DRV, both ways
    A, from GATE_OUT falling to RECT_DRV rising, must cover the link (90 ns most), trips_input's GATE_P to
    GATE_DRV as it falls (SN74LVC1G0832 5.9 ns + two SN74LVC1G11, 6.2 ns each, the second with the input side's
    least period) and the UCC27517A (26 ns): 234.3 ns at least.
    B, from RECT_DRV falling to GATE_OUT rising, needs 100 - 40 - 3.1 - 4 = 52.9 ns at least.
    Timers: R721 3.01k (0.1%) with C711 100 pF (1% C0G), R722 1k with C712 100 pF, to HALF (R723, R724 15k 0.1%: 0.5 of
    3V3, so 3V3 drops out). Added capacitance 6 pF (the switch's S) to 16 pF (the comparator and the board). After the
    shortest request the switch still has 6.4 ns from HALF on (U710 3, U708 1.7, U727 0.7, itself 1 ns): it leaves Ron
    / (R + Ron), 9.8 Ohm most, and 0.2% of 3V3 more at the start. R739 and R744, 100k + 100k, and R740 22k (1%), across
    R721 and R722, take back the 3.3 ns that U727 and U728 add to each dead time at its most: Q402's body diode carries
    through them, and the efficiency is known open (tests/test_power_stage.py). Comparator offset 4 mV, hysteresis none
    to 0.6 mV. A's and B's least below rest on three figures that are not datasheet limits: the switch's 6 pF, typical,
    and the least delays of U710 and U717 (3 ns) and of the switches (1 ns), assumed, as the datasheets give none
    (typical 38 ns at the lowest and 14 ns). Without the 6 pF, A and B are 249.0 and 67.2 ns, and pass. With both delays
    at 0 as well A is 226.8 ns, 7.5 ns short of its 234.3; the comparator and the switch taking 0.6 ns between them
    is enough. To be settled by measuring A on the first board (bench).
    RECT_DLY: R736 1k beside R743 3.01k (0.1%: 750.6 Ohm +-0.26%) and the driver's 75 Ohm at most, C717 100 pF (1% C0G)
    and 6-16 pF (U726's S, U725's input and the board), from empty to U725's rising threshold: 1.5 V / 3.377 V = 0.444
    of 3V3 at the least; at the most the line between the 3 V and 4.5 V rows at 3.248 V, 2.01 V, 0.620. With U725's
    delay, and at the most U726's 22 ns to let go, 47.3-122.3 ns. At the least U726's delay is not counted: C717 already
    charges against R738 while the switch is still on.
    Emptying: U726 turns on 22 ns at most after RECT_REQ falls and takes C717 (117 pF most) down through R738 (100 Ohm)
    and 9.8 Ohm; with R736 and R743 into RECT_REQ's 37.5 Ohm low, 0.055 V are left at 66.4 ns, under U725's falling
    threshold (0.84 V at 3 V, 0.81 V at 3.248 V), and the delay from there is 46.0 ns at the least, over the 33.4 ns
    below. The gate can follow a new RECT_REQ only once RC_OK is back, 75.9 ns at the least after RECT_REQ fell (U714
    0.7, U715 1.7, U728 0.7, the timer 71.5, U718 1.3 ns), or 9.5 ns before that, while U714 and U718 have yet to pull
    it low: 66.4 ns. A RECT_REQ sooner than that comes while RC_OK is low and has the full B after it, so the
    rectifier's driving at once does no harm.
    The longest RECT_REQ a race can leave, delays at their most: one that rose before GATE_CMD by more than
    SN74LVC1G04 + SN74LVC1G11 (U714, U718: 9.5 ns) has pulled RC_OK low already; one that rises later is cut once
    GATE_CMD_N falls, 9.5 ns after GATE_CMD; and a GATE_CMD pulse shorter than U708 and U711 take to answer lets it
    rise again until GC_OK falls (3.3 + 8.2 + 6.2 + 6.2 = 23.9 ns). So 9.5 + 23.9 = 33.4 ns, under the 47.3 ns least.
    A = two SN74LVC1G04 + SN74LVC1G74 + timer + RECT_DLY's delay + three SN74LVC1G11 - one: 263.7-474.8 ns.
    B = two SN74LVC1G04 + SN74LVC1G74 + timer + two SN74LVC1G11, from RECT_REQ falling, less U713 (RECT_DRV falls one
    SN74LVC1G11 after RECT_REQ, taken at its slowest): 71.0-181.5 ns.
    So the dead times firmware sees are A and B, not its own 50 ns (efficiency: about 0.4-0.6 µs of each 5 µs cycle
    without the rectifier, its body diode carrying). Simulated with the link and trips_input, delays at either
    end, link at 40 and 90 ns, with the firmware's 50 ns dead times, overlapping commands, commands that rise
    together, short pulses (5-80 ns) of either and the rectifier's end swept across the gate's start: at least
    133.8 ns (low corner, 40 ns link), 153.5 ns (low, 90 ns), 235.8 ns (high, 40 ns), 286.3 ns (high, 90 ns).
    And with each part at its own end (eight mixes: the logic, each timer, HALF, the ramp, RECT_DLY's RC and switch
    and U725's two thresholds), each command again 6-300 ns after it ended with the other just before or after,
    and 40 µs of both changing at random on the controller's 5.9 ns ticks: at least 131.6 ns (all low but
    RECT_DLY's RC and switch, 40 ns).
    The rectifier's own driver adds 4-26 ns after RECT_DRV falls; with B at its least, 71.0 + 40 + 3.1 + 4 =
    118 ns before the primary turns on, so the rectifier's gate is off with 92 ns to spare even then (bench).
The switches' discharge peaks, at 90 C against 285 mA (the line between SCDS410D's two points, p. 4)
    U726 through R738: 3.377 V / (100 Ohm - 1.65%) = 34 mA at most, whatever the switch's own resistance.
    U720 through R747 + R748, 2 x 10 Ohm (1%, 400 ppm/K: 3.6%): 175 mA from C713 at most, whatever its own resistance,
    and 1.1 mA from R725, which is on U720's side of the two so that it does not hold C713 up through them.
    KNOWN OPEN: U709 and U716 empty C711 and C712 from 3V3 with nothing in series: 3.377 V / 3.7 Ohm = 913 mA, for a
    nanosecond. It was so with the TMUX1101s too. One 10 Ohm part leaves 350 mA if the switch has none, two in series
    175 mA. Each has a position for the two: JP701 and JP702, solder jumpers drawn bridged, between the switch and the
    timer, with R749 + R750 and R751 + R752 across them, not fitted. Cut the bridge and fit them, once A is measured: they
    bring A's least to 234.8 ns against 234.3 and B's to 60.1 against 52.9, but A's only with the switch's typical 6 pF
    counted: 221.7 ns without it.
Why no SN74LVC1G3157 here (SCES424O: 128 mA at any time, p. 5; 17.3 pF on, p. 9; on 8 ns most, p. 10)
    From 3V3 it takes three 10 Ohm parts in series: 117.9 mA at U709 and 116.8 mA at U716. Its on-resistance is 9 Ohm
    at most only with 0 V at its input (p. 7); over the signal range it is 25 Ohm (DCK, 3 V, p. 8), and the capacitors
    start well above 0 V. With 25 Ohm the shortest request leaves so much on C711 that A's least is 203.9 ns against
    the 228.1 needed then (234.3 now); even with 9 Ohm it is 228.2 ns, which only the open switch's typical 5.2 pF
    brought over. A longer R721 would lengthen the dead time that the known-open efficiency pays for. On the ramp
    the three leave 57 ns of blanking of the 150 needed, or 124 ns with R725 on the switch's side of them. U726 could
    take one with R738, but then it would be a part type for one place, so all four are the TMUX1102 the board has.
Rectifier on-time and blanking
    From RECT_DLY rising, so the rectifier's own on-time: R725 3.01k and R747 + R748 20 Ohm from 3V3 into C713 2.2 nF
    (+ 10-20 pF, U720's D and the comparators): tau 6.70 µs; to HALF 4.64 µs. Worst 4.519-4.858 µs with the delays, less U713's at its
    other extreme (limit 4.9 µs; 4.3 µs is above anything firmware sends). Blanking: R726 107k over R727 3.16k,
    0.02869 of 3V3: 194 ns; worst 157.0-304.9 ns from an empty ramp (below). Simulated: 4.497-4.822 µs; with no current from the start the
    rectifier is driven for 167 ns at the low corner (both simulated without R747 and R748, which add 0.7%).
    U720 empties C713 in a time constant of 69 ns at most (22 ns without the two): 243 ns from 3V3 to V_RBLANK, where
    U723 is let go and RECT_OK may rise. Between two drives with a pulse at GATE_OUT between them it has 281 ns and the
    pulse, at least. The next blanking is 150 ns or more after a pulse of 188 ns by the sum; the test holds 200 ns.
    Known open, for the owner: after a shorter pulse it is less, from a ramp that had reached 3V3: 47 ns after almost no
    pulse, and nothing here bounds the pulse from below; 132 ns after 100 ns at GATE_OUT, firmware's shortest, or 116 ns
    if that is GATE_CMD's, 50 ns after RECT_CMD's fall, as RC_OK then cuts its front off. Simulated at the low corner,
    with no current at the blanking's end, the rectifier goes off early and is not driven again in that cycle. Its drives
    were 102-159 ns wide in those runs, longer than the sums. If RECT_CMD comes back with no pulse at GATE_OUT the
    blanking can be missing, or RECT_OK stays low: seen in trial runs, held by no test. The dead times A and B do not
    contain the ramp.
Zero current
    Q701 (BSS131) passes VSW to VSW_S while VSW is low and stops it at its gate (3V3 through R728 1k, C714 10 nF)
    less its threshold: VSW_S stays under about 2.5 V with VSW at 110 V. C715 1 nF and R729 100k hold VSW_S while
    VSW rises; R730 2.2k and D701 (BAT54S to COM and 3V3) keep U724's input within its supply +-0.3 V: at VSW =
    -1 V, (1 - 0.28) / 2.2k = 0.33 mA, 0.28 V most across the lower diode. U724's +IN is -3.20 mV (R732 4.7M from
    -5V over R731 3.01k); its offset, 6.5 mV at 25 C, puts the point anywhere from -9.7 to +3.3 mV of drain voltage;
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
    gate (R734) and U729, whose inputs pass 3.4 µA from 3V3 and 2.5 µA from VREF_T (R745, R746) into a lost +5V, and
    their bias current, 5 nA, into a lost 3V3; -5V only R732 (4.7 MOhm). With 3V3 off, Q701's gate is at COM, so VSW_S
    stays at COM (R729) and D701's upper diode carries only Coss's charge. GATE_OUT and the other outputs drive the
    ISO7762F (link sheet) and the UCC27517A (takes -6 to 20 V whatever its VDD), both on the same 3V3. R737 (100 kOhm
    from 3V3 to COM) is for a lost 3V3 (tests/test_hw_board.py): the 200 nF that U727 and U728 bring would have it fall
    from 2.25 to 1.7 V in 33.01 ms instead of 32.90, and with R737 it was 32.41 ms, held at 1.435 V instead of 1.441 V;
    with the control sheet's dividers from the kit it was 32.19 ms and 1.430 V, and with the capacitor kit, whose 3 x 10
    µF hold up 3V3 less than 2 x 22 µF did, 25.98 ms. Only one side powered: GATE_OUT is low (U719 unpowered, the
    isolator's F default), and KILL holds the output off from MID.

Loads
    3V3: TLV3501 5 mA; four TLV3201 0.26 mA; 15 LVC parts, four switches and U704 0.18 mA; HALF 0.11 mA, V_RBLANK 30
    µA, R737 34 µA; the timers while held: R721 1.1 mA (while GATE_CMD is high), R722 3.5 mA (while RECT_REQ is high),
    R725 1.1 mA (while RECT_DLY is low); R736 and R743 4.4 mA for the 75 ns it charges C717; FAULT_N 0.33 mA when a
    fault is present. About 10 mA at most.
    +9V3: REF3425 95 µA and its load (U702 and the filters' 0.6 mA most, R706 and R710 none at rest); LM2901AV
    2.5 mA; R714-R715 0.25 mA. About 3.4 mA. +5V: R734-R735 0.45 mA, U729 65 µA: 0.52 mA; while 3V3 is
    bad V3_BAD's pull-down takes up to 6.9 mA more. -5V: 1.1 µA.
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "hardware" / "tools"))

import sheet  # noqa: E402

s = sheet.Sheet("Trips, isolated side: levels, latch, KILL, interlock, rectifier", paper="A1")
tps = iter(range(701, 760))

SHAPES = {"COM": "passive", "+9V3": "passive", "+5V": "passive", "-5V": "passive", "3V3": "passive",
          "MID": "passive", "OUT": "passive", "VSW": "passive", "GATE_CMD": "input", "RECT_CMD": "input",
          "TRIP_RESET": "input", "TRIP_PWM": "input", "OUTPUT_ENABLE": "input", "GATE_OUT": "output",
          "RECT_DRV": "output", "TRIPPED": "output", "KILL": "output", "THR": "output", "V3_BAD": "output"}
ROT = {"r": 0, "u": 90, "l": 180, "d": 270}
STEP = {"r": (1, 0), "u": (0, -1), "l": (-1, 0), "d": (0, 1)}


def mv(p, dx=0.0, dy=0.0):
    return round(p[0] + dx, 2), round(p[1] + dy, 2)


def label(net, at, d):
    """A port for a net that leaves the sheet, a local label otherwise; its text runs in direction d."""
    if net in SHAPES:
        s.port(net, at, rot=ROT[d], shape=SHAPES[net])
    else:
        s.local(net, at, rot=ROT[d])


def stub(pin, net, d, length=2.54):
    """The pin's wire in direction d to its net's label."""
    end = mv(pin, STEP[d][0] * length, STEP[d][1] * length)
    s.wire(pin, end)
    label(net, end, d)
    return end


def path(*points, dots=()):
    """A wire through the points, broken and given a junction at each of dots, which must lie on it."""
    points = [mv(p) for p in points]
    dots = [mv(p) for p in dots]
    for at in dots:
        for i, (a, b) in enumerate(zip(points, points[1:])):
            if at not in (a, b) and min(a[0], b[0]) <= at[0] <= max(a[0], b[0]) \
                    and min(a[1], b[1]) <= at[1] <= max(a[1], b[1]):
                points.insert(i + 1, at)
                break
        else:
            assert at in points, f"{at} is not on the wire"
    s.wire(*points)
    for at in dots:
        s.junction(at)


def two(ref, value, key, p1, d="d", dnp=False):
    """A resistor or capacitor with pin 1 at p1 and pin 2 7.62 mm away in direction d."""
    lib = {"R": "Device:R", "C": "Device:C"}[ref[0]]
    p = s.part(lib, ref, value, mv(p1, STEP[d][0] * 3.81, STEP[d][1] * 3.81),
               rot={"d": 0, "u": 180, "r": 90, "l": 270}[d], part=key, dnp=dnp)
    assert p["1"] == mv(p1), (ref, p["1"], p1)
    return p


def to_ground(ref, value, key, p1):
    """A capacitor or resistor hanging from p1 down to COM."""
    p = two(ref, value, key, p1)
    stub(p["2"], "COM", "d")
    return p


def hung(top, ref, value, key, p1):
    """A resistor hanging from its supply's port down to p1."""
    stub(mv(p1, 0, -7.62), top, "u")
    return two(ref, value, key, mv(p1, 0, -7.62))


def chain(top, parts, p1):
    """Resistors in series, (ref, value, key) from the top, from their supply's port down to p1."""
    y = -7.62 * len(parts)
    stub(mv(p1, 0, y), top, "u")
    for i, part in enumerate(parts):
        two(*part, mv(p1, 0, y + 7.62 * i))


def tp(net, at):
    """A test point with a short wire down to its net's label."""
    s.part("Connector:TestPoint", f"TP{next(tps)}", "", at)
    stub(at, net, "d", 2.54)


def dec(pin, cap, net="3V3", dx=10.16, rise=20.32):
    """The supply pin's riser up to its net, and its 100 nF beside it, from the riser to COM."""
    top, j = mv(pin, 0, -rise), mv(pin, 0, -rise + 5.08)
    path(pin, top, dots=[j])
    label(net, top, "u")
    s.wire(j, mv(j, dx))
    c = two(cap, "100n", "c100n_0603", mv(j, dx))
    stub(c["2"], "COM", "r" if dx > 0 else "l")
    return c


def gnd(pin):
    stub(pin, "COM", "d")


def and3(ref, at, cap, vcc="3V3"):
    """An SN74LVC1G11 with its 100 nF; inputs 6, 1, 3 on the left from the top, output 4."""
    u = s.part("74xGxx:74LVC1G11", ref, "SN74LVC1G11", at, part="sn74lvc1g11")
    dec(u["5"], cap, vcc)
    gnd(u["2"])
    return u


def inv(ref, at, cap, dx=10.16, rise=20.32):
    u = s.part("74xGxx:74LVC1G04", ref, "SN74LVC1G04", at, part="sn74lvc1g04")
    s.no_connect(u["1"])
    dec(u["5"], cap, dx=dx, rise=rise)
    gnd(u["3"])
    return u


def ff(ref, at, cap):
    u = s.part("74xGxx:74AUC1G74", ref, "SN74LVC1G74", at, part="sn74lvc1g74")
    dec(u["VCC"], cap)
    gnd(u["GND"])
    return u


def cmp(ref, at, cap, vcc="3V3"):
    u = s.part("upsu:TLV3201", ref, "TLV3201", at, part="tlv3201")
    dec(u["VCC"], cap, vcc)
    gnd(u["GND"])
    return u


def switch(ref, at, which, cap, mirror=None, rise=20.32, dx=10.16):
    u = s.part(f"Analog_Switch:{which}DBV", ref, which, at, mirror=mirror, part=which.lower())
    dec(u["5"], cap, dx=dx, rise=rise)
    gnd(u["3"])
    return u


s.note("Trips, isolated side (design 4.4): nothing here needs firmware. Every net that leaves is a port; "
       "COM is the isolated side's ground.", (25.4, 22.86), size=2)
s.note("3V3: one 100 nF beside each part's supply pin (C721 at U704, C722 at U705 and so on to C743 at U726,\n"
       "C744 at U727, C745 at U728). +5V: C746 at U729.\n"
       "+9V3: C701 at U701's input, C710 at U703. VREF_T: C702 (1 µF) at U701's output, C703 at U702.", (25.4, 30.48))

# ------------------------------------------------------------------------------------------- test points
TEST_POINTS = ["VREF_T", "MID_S", "OUT_S33", "OUT_S", "THR_F", "P9_S", "FAULT_N", "TRIP_SET_N", "POR_N", "TRIPPED",
               "TRIP_OK", "KILL", "HALF", "GATE_HOLD", "GATE_TMR", "GATE_CHG", "GC_OK", "RECT_HOLD", "RECT_TMR",
               "RECT_CHG", "RC_OK", "RECT_REQ", "RECT_RC", "RECT_DLY", "RECT_RAMP", "RECT_TIMEOUT", "RECT_BLANK_DONE",
               "RECT_OK", "VSW_C", "ZC_N", "GATE_OUT", "RECT_DRV"]
s.note("Test points, one on every trip signal", (640.08, 30.48))
for i, net in enumerate(TEST_POINTS):
    tp(net, (642.62 + 10.16 * (i % 16), 43.18 + 38.1 * (i // 16)))

# ------------------------------------------------------------------------------------------- reference, threshold
s.note("The trips' own 2.5 V (REF3425; nothing here meets VREF) and TRIP_PWM,\nswitched between COM and VREF_T by U702, "
       "filtered to THR_F (401 µs + 470 µs)", (25.4, 48.26))
u = s.part("upsu:REF3425", "U701", "REF3425", (63.5, 76.2), part="ref3425")
y = 71.12
path((27.94, y), u["IN"], dots=[(38.1, y), (48.26, y)])
label("+9V3", (27.94, y), "l")
path(u["EN"], mv(u["EN"], -2.54), (48.26, y))
c = two("C701", "100n", "c100n_0603", (38.1, y))
yg = 91.44
path(c["2"], (38.1, yg))
path(u["GND_F"], (63.5, yg))
path(u["GND_S"], (66.04, yg), (30.48, yg), dots=[(63.5, yg), (38.1, yg)])
label("COM", (30.48, yg), "l")
path(u["OUT_S"], mv(u["OUT_S"], 2.54), mv(u["OUT_F"], 2.54))
b = s.part("74xGxx:74LVC1G11", "U702", "SN74LVC1G11", (132.08, 76.2), part="sn74lvc1g11")
path(u["OUT_F"], b["6"], dots=[mv(u["OUT_F"], 2.54), (86.36, y)])
to_ground("C702", "1u", "c1u_0603", (86.36, y))
s.local("VREF_T", (96.52, y))
stub(b["1"], "TRIP_PWM", "l", 7.62)
stub(b["3"], "VREF_T", "l")
dec(b["5"], "C703", "VREF_T")
gnd(b["2"])
o = b["4"]
path(o, (162.56, o[1]), dots=[(149.86, o[1])])
s.local("THR_PWM", (152.4, o[1]))
# 4.01k: at 4.7k a lost TRIP_PWM trips too late, and at 3.4k, the kit's next, the threshold's worst case leaves its band
two("R701", "3.01k", "r3k01_01_0603", (162.56, o[1]), "r")
r = two("R753", "1k", "r1k_01_0603", (170.18, o[1]), "r")
path(r["2"], (193.04, o[1]), dots=[(182.88, o[1])])
s.local("THR_1", (184.15, o[1]))
to_ground("C704", "100n", "c100n_0603", (182.88, o[1]))
r = two("R702", "1k", "r1k_01_0603", (193.04, o[1]), "r")
path(r["2"], (213.36, o[1]), dots=[(203.2, o[1])])
# a type of its own: at the parts' most a lost TRIP_PWM raises KILL at 1.193 ms of 1.2 ms, and two 1 µF in series would
# be later: by 0.056 ms with R701 alone at 4.7k (read from one run of the rejected pair; no test holds it)
to_ground("C705", "470n", "c470n_0603", (203.2, o[1]))
label("THR_F", (213.36, o[1]), "r")
y = 101.6
path((149.86, o[1]), (149.86, y), (157.48, y))
r = two("R703", "100k", "r100k_0603", (157.48, y), "r")
path(r["2"], (182.88, y), dots=[(172.72, y)])
to_ground("C706", "100n", "c100n_0603", (172.72, y))
label("THR", (182.88, y), "r")

# ------------------------------------------------------------------------------------------- fixed trips
s.note("Dividers for MID over 35 V, OUT over 33 V, OUT over THR and +9V3 under 6.2 V (0.1%);\n"
       "MID_REF and OUT33_REF match the dividers' resistance, so the bias currents cancel", (220.98, 48.26))
s.note("U703 (LM2901AV, on +9V3): open collector, 4 mV over temperature (the offset is x14 at MID and OUT); any "
       "comparator pulls FAULT_N low", (220.98, 55.88))
XD, XC, XB = 241.3, 304.8, 320.04      # the dividers, the comparators, FAULT_N


def comparator(unit, yc):
    p = s.part("Comparator:LM339", "U703", "LM2901AV", (XC, yc), unit=unit, part="lm2901av")
    s.wire(p[{1: "2", 2: "1", 3: "13", 4: "14"}[unit]], (XB, yc))
    return p


def reference(ref, plus, net):
    """VREF_T through ref to the + input, its own name on the wire."""
    y = plus[1] - 5.08
    r = two(ref, "3.16k", "r3k16_01_0603", (264.16, y), "r")
    stub(r["1"], "VREF_T", "l")
    path(r["2"], (292.1, y), (292.1, plus[1]), plus)
    s.local(net, (274.32, y))


# MID over 35 V: U703B
yc = 88.9
p = comparator(2, yc)
ym = p["6"][1]
r = hung("MID", "R704", "44.2k", "r44k2_01_0603", (XD, ym))
to_ground("R705", "3.4k", "r3k4_01_0603", (XD, ym))
path((XD, ym), p["6"], dots=[(XD, ym), (XD + 10.16, ym)])
to_ground("C707", "100p", "c100p_np0_0603", (XD + 10.16, ym))
s.local("MID_S", (XD + 15.24, ym))
reference("R706", p["7"], "MID_REF")
# OUT over 33 V: U703A
yc = 137.16
p = comparator(1, yc)
ym = p["4"][1]
stub((XD, ym - 17.78), "OUT", "u")
r = two("R707", "41.2k", "r41k2_01_0603", (XD, ym - 17.78))
s.wire(r["2"], (XD, ym - 7.62))
s.local("OUT_S33T", (XD, ym - 8.89), rot=180)
two("R708", "280", "r280r_01_0603", (XD, ym - 7.62))
to_ground("R709", "3.4k", "r3k4_01_0603", (XD, ym))
path((XD, ym), p["4"], dots=[(XD, ym), (XD + 10.16, ym)])
to_ground("C708", "100p", "c100p_np0_0603", (XD + 10.16, ym))
s.local("OUT_S33", (XD + 15.24, ym))
reference("R710", p["5"], "OUT33_REF")
# OUT over THR: U703D
yc = 172.72
p = comparator(4, yc)
ym = p["8"][1]
hung("OUT", "R711", "44.2k", "r44k2_01_0603", (XD, ym))
to_ground("R712", "3.4k", "r3k4_01_0603", (XD, ym))
path((XD, ym), (XD + 17.78, ym), dots=[(XD, ym)])
s.local("OUT_D", (XD + 10.16, ym))
r = two("R713", "2.2k", "r2k2_0603", (XD + 17.78, ym), "r")
path(r["2"], p["8"], dots=[(XD + 33.02, ym)])
to_ground("C709", "100p", "c100p_np0_0603", (XD + 33.02, ym))
s.local("OUT_S", (XD + 38.1, ym))
stub(p["9"], "THR_F", "l")
# +9V3 under 6.2 V: U703C, the divider on +
yc = 213.36
p = comparator(3, yc)
ym = p["11"][1]
hung("+9V3", "R714", "22.1k", "r22k1_01_0603", (XD, ym))
to_ground("R715", "15k", "r15k_01_0603", (XD, ym))
path((XD, ym), p["11"], dots=[(XD, ym)])
s.local("P9_S", (XD + 15.24, ym))
stub(p["10"], "VREF_T", "l")
# FAULT_N: the open collectors together, R716 to 3V3
r = hung("3V3", "R716", "10k", "r10k_0603", (XB, 83.82))
path(r["2"], (XB, 213.36), dots=[(XB, 88.9), (XB, 111.76), (XB, 137.16), (XB, 172.72)])
path((XB, 111.76), (330.2, 111.76))
s.local("FAULT_N", (330.2, 111.76))
p = s.part("Comparator:LM339", "U703", "LM2901AV", (345.44, 160.02), unit=5, part="lm2901av")
dec(p["3"], "C710", "+9V3")
gnd(p["12"])

# ------------------------------------------------------------------------------------------- the trip latch
s.note("Trip latch: set while FAULT_N, OUTPUT_ENABLE or POR_N is low; cleared only by a rising edge of TRIP_RESET with "
       "none of them low.\nTRIP_OK (Q-bar) holds GATE_OUT, the rectifier and KILL off.", (381.0, 48.26))
u = s.part("Power_Supervisor:LM809", "U704", "TPS3809K33", (393.7, 91.44), part="tps3809k33")
v = u["VCC"]
path(v, mv(v, 0, -15.24), dots=[mv(v, 0, -10.16)])
label("3V3", mv(v, 0, -15.24), "u")
path(mv(v, 0, -10.16), mv(v, 10.16, -10.16))
c = two("C721", "100n", "c100n_0603", mv(v, 10.16, -10.16))
stub(c["2"], "COM", "r")
gnd(u["GND"])
a = and3("U705", (444.5, 96.52), "C722")
s.wire(u["~{RESET}"], a["6"])
s.local("POR_N", (406.4, a["6"][1]))
stub(a["1"], "FAULT_N", "l")
stub(a["3"], "OUTPUT_ENABLE", "l")
f = ff("U706", (500.38, 101.6), "C723")
path(a["4"], (469.9, a["4"][1]), (469.9, 81.28), mv(f["~{PRE}"], 0, -7.62), f["~{PRE}"])
s.local("TRIP_SET_N", (472.44, 81.28))
stub(f["D"], "COM", "l")
y = f["C"][1]
path((467.36, y), f["C"], dots=[(477.52, y)])
label("TRIP_RESET", (467.36, y), "l")
to_ground("R720", "100k", "r100k_0603", (477.52, y))
path(f["~{CLR}"], mv(f["~{CLR}"], 0, 2.54), mv(f["~{CLR}"], -5.08, 2.54))
label("3V3", mv(f["~{CLR}"], -5.08, 2.54), "l")
stub(f["Q"], "TRIPPED", "r", 20.32)
y = f["~{Q}"][1]
path(f["~{Q}"], (543.56, y), dots=[(523.24, y)])
to_ground("R717", "100k", "r100k_0603", (523.24, y))
s.local("TRIP_OK", (543.56, y))
s.note("The controller's inputs rest low (100k);\nTRIP_OK is low with 3V3 off", (467.36, 134.62))

# ------------------------------------------------------------------------------------------- KILL
s.note("KILL from MID: high unless both TRIP_OK and +5V hold it low,\nso with 3V3 or +5V missing it holds SET down; "
       "D702 keeps it under 10.6 V. R733, R741 and R742 are one 39.2k", (561.34, 114.3))
xk, yk = 594.36, 152.4
xq = xk + 20.32
chain("MID", (("R733", "22k", "r22k_0603"), ("R741", "15k", "r15k_01_0603"), ("R742", "2.2k", "r2k2_0603")), (xk, yk))
d = s.part("Device:D_Zener", "D702", "BZT52C10", (xk - 15.24, yk + 3.81), rot=270, part="bzt52c10")
gnd(d["A"])
path(d["K"], (xq + 30.48, yk), dots=[(xk, yk), (xq, yk)])
label("KILL", (xq + 30.48, yk), "r")
q = s.part("Transistor_FET:BSS138", "Q702", "BSS138", (xq + 2.54, yk + 5.08), mirror="y", part="bss138")
stub(q["G"], "TRIP_OK", "r")
q2 = s.part("Transistor_FET:BSS138", "Q703", "BSS138", (xq + 2.54, yk + 20.32), mirror="y", part="bss138")
s.wire(q["S"], q2["D"])
s.local("KILL_M", (xq, yk + 12.7), rot=180)
gnd(q2["S"])
xv = xq + 25.4
hung("+5V", "R734", "10k", "r10k_0603", (xv, yk + 20.32))
to_ground("R735", "100k", "r100k_0603", (xv, yk + 20.32))
path(q2["G"], (xv, yk + 20.32), dots=[(xv, yk + 20.32)])
s.local("KILL_5V", (xq + 12.7, yk + 20.32))

# ------------------------------------------------------------------------------------------- 3V3 is bad
s.note("V3_BAD: high while 3V3 is under VREF_T's 2.5 V. U729 runs from +5V, so it still answers with\n3V3 at 0. High, "
       "it takes Q703's gate to COM, so KILL rises, and holds the rectifier's driver off (U402's IN-,\nflyback sheet, "
       "with V3_BAD's pull-down). R745 and R746 keep 3V3 and VREF_T from feeding a lost +5V.", (706.12, 119.38))
u = cmp("U729", (764.54, 160.02), "C746", "+5V")
xr, yr = u["IN+"][0] - 22.86, u["IN+"][1] - 10.16
r = two("R746", "1M", "r1m_0603", (xr, yr), "r")
stub(r["1"], "VREF_T", "l")
path(r["2"], (u["IN+"][0] - 2.54, yr), mv(u["IN+"], -2.54), u["IN+"])
r = two("R745", "1M", "r1m_0603", (xr, u["IN-"][1]), "r")
stub(r["1"], "3V3", "l")
path(r["2"], u["IN-"], dots=[mv(u["IN-"], -10.16)])
to_ground("C747", "100p", "c100p_np0_0603", mv(u["IN-"], -10.16))
o = u["OUT"]
path(o, mv(o, 27.94), dots=[mv(o, 5.08)])
label("V3_BAD", mv(o, 27.94), "r")
tp("V3_BAD", mv(o, 12.7, -12.7))
q3 = s.part("Transistor_FET:BSS138", "Q704", "BSS138", mv(o, 15.24, 22.86), part="bss138")
path(mv(o, 5.08), (o[0] + 5.08, q3["G"][1]), q3["G"])
stub(q3["D"], "KILL_5V", "u")
gnd(q3["S"])


# ------------------------------------------------------------------------------------------- the two timers
def timer(y, names, refs, pull=None):
    """One side of the interlock, on the line y: the request inverted (inv) presets the hold flip-flop (ff),
    whose Q, inverted (hi), turns the switch (sw, on while SEL is low) on to hold the timer (r, c) empty; the
    comparator (cm) clears ff once the timer is below HALF, and the AND gate (ok) says the timer has run. names:
    request, request_n, hold, hold_n, empty_n, timer, charged, ok, and the AND's top input; refs: inv, ff, sw, cm, ok
    and hi, their caps, the resistor that is r, the one or more in series across it, c, and the position between sw and
    the timer: a bridged solder jumper and the two resistors, not fitted, that go in series across it."""
    req, req_n, hold, hold_n, empty_n, tmr, chg, ok, top = names
    (ui, uf, us, uc, uo, uh), caps, r1, r2, (cr, cv, ck), (jumper, *spare) = refs
    label(req, (35.56, y), "l")
    i = inv(ui, (60.96, y), caps[0])
    if pull:
        path((35.56, y), i["2"], dots=[(38.1, y)])
        to_ground(pull, "100k", "r100k_0603", (38.1, y))
    else:
        s.wire((35.56, y), i["2"])
    f = ff(uf, (104.14, y + 5.08), caps[1])
    o = i["4"]
    path(o, (81.28, y), (81.28, y - 15.24), mv(f["~{PRE}"], 0, -7.62), f["~{PRE}"])
    s.local(req_n, (83.82, y - 15.24))
    path(f["D"], (88.9, y), (88.9, y + 12.7))
    path(f["C"], (88.9, y + 10.16))
    s.junction((88.9, y + 10.16))
    label("COM", (88.9, y + 12.7), "d")
    stub(f["~{Q}"], hold_n, "d")
    w = switch(us, (144.78, y), "TMUX1102", caps[2], mirror="y")
    path(w["1"], mv(w["1"], -2.54), mv(w["1"], -2.54, 2.54))
    label("COM", mv(w["1"], -2.54, 2.54), "d")
    xs = w["4"][0] + 5.08
    h = inv(uh, (144.78, y + 30.48), caps[5], dx=-10.16, rise=7.62)
    path(f["Q"], (119.38, y), (119.38, y + 30.48), h["2"])
    s.local(hold, (119.38, y + 27.94), rot=180)
    stub(h["4"], empty_n, "r")
    path(w["4"], (xs, w["4"][1]), (xs, y + 5.08))
    label(empty_n, (xs, y + 5.08), "d")
    c = cmp(uc, (205.74, y + 2.54), caps[3])
    # the position: r and c stay on the timer's side of it, so that only the switch's current is in it
    xa, xb, xn = 162.56, 172.72, 181.61
    j = s.part("Jumper:SolderJumper_2_Bridged", jumper, "bridged", (167.64, y), part="sj_bridged")
    assert (j["A"], j["B"]) == ((xa, y), (xb, y))
    path(w["2"], j["A"], dots=[(xa, y)])
    first = two(spare[0], "10", "r10r_0603", (xa, y - 5.08), "u", dnp=True)
    second = two(spare[1], "10", "r10r_0603", (xb, y - 12.7), "d", dnp=True)
    path((xa, y), first["1"])
    path(first["2"], second["1"])
    path(second["2"], (xb, y))
    path(j["B"], c["IN+"], dots=[(xb, y), (xn, y), (xn + 12.7, y)])
    hung("3V3", *r1, (xn, y - 2.54))
    s.wire((xn, y - 2.54), (xn, y))
    chain("3V3", r2, (xn + 12.7, y))
    to_ground(cr, cv, ck, (xn, y))
    s.local(tmr, (xn + 1.27, y))
    stub(c["IN-"], "HALF", "l")
    a = and3(uo, (266.7, y), caps[4])
    xj = 220.98
    path(c["OUT"], a["1"], dots=[(xj, y)])
    path((xj, y), (xj, y + 50.8), (f["~{CLR}"][0], y + 50.8), f["~{CLR}"])
    s.local(chg, (104.14, y + 50.8))
    stub(a["3"], hold_n, "l")
    stub(a["6"], top, "l")
    return a


# ------------------------------------------------------------------------------------------- interlock, gate side
y2 = 284.48
s.note("Interlock, gate side: from GATE_CMD falling, the rectifier waits for U709's timer (3.01k and 2 x 100k, 100 pF) "
       "to reach HALF. U708 holds the timer empty after any GATE_CMD pulse, however short,\nuntil U710 sees it below HALF. "
       "The gate has priority: RECT_REQ needs GATE_CMD low. JP701 is drawn closed; cut it and fit R749 and R750 to slow "
       "U709's discharge of C711.", (25.4, 243.84))
a = timer(y2, ("GATE_CMD", "GATE_CMD_N", "GATE_HOLD", "GATE_HOLD_N", "GATE_EMPTY_N", "GATE_TMR",
                "GATE_CHG", "GC_OK", "TRIP_OK"),
          (("U707", "U708", "U709", "U710", "U711", "U727"),
           ("C724", "C725", "C726", "C727", "C728", "C744"),
           ("R721", "3.01k", "r3k01_01_0603"), (("R739", "100k", "r100k_0603"), ("R744", "100k", "r100k_0603")),
           ("C711", "100p", "c100p_np0_0603"), ("JP701", "R749", "R750")), pull="R718")
b = and3("U712", (345.44, y2 + 5.08), "C729")
s.wire(a["4"], b["6"])
s.local("GC_OK", (281.94, y2))
y = b["1"][1]
path((294.64, y), b["1"], dots=[(299.72, y)])
label("RECT_CMD", (294.64, y), "l")
to_ground("R719", "100k", "r100k_0603", (299.72, y))
stub(b["3"], "GATE_CMD_N", "l")
c = and3("U713", (414.02, y2 + 5.08), "C730")
s.wire(b["4"], c["1"])
s.local("RECT_REQ", (363.22, y))
stub(c["6"], "RECT_DLY", "l")
stub(c["3"], "RECT_OK", "l")
stub(c["4"], "RECT_DRV", "r", 7.62)
g = and3("U719", (487.68, y2), "C736")
stub(g["6"], "RC_OK", "l")
stub(g["1"], "GATE_CMD", "l")
stub(g["3"], "TRIP_OK", "l")
stub(g["4"], "GATE_OUT", "r", 7.62)
# HALF, for U710, U717 and U721
xh = 541.02
hung("3V3", "R723", "15k", "r15k_01_0603", (xh, y2))
to_ground("R724", "15k", "r15k_01_0603", (xh, y2))
path((xh, y2), (xh + 10.16, y2), dots=[(xh, y2)])
s.local("HALF", (xh + 10.16, y2))
# what the two inverters' capacitors add to 3V3's fall
xb = 571.5
stub((xb, y2 - 3.81), "3V3", "u")
to_ground("R737", "100k", "r100k_0603", (xb, y2 - 3.81))
s.note("R737 loads 3V3 so that, lost, it falls no slower\nfor the two inverters' 100 nF (C744, C745)",
       (xb + 10.16, y2 - 2.54))

# ------------------------------------------------------------------------------------------- interlock, rectifier side
y3 = 384.81
s.note("Interlock, rectifier side: from RECT_REQ falling, the gate waits for U716's timer (1k and 22k, 100 pF) "
       "to reach HALF; U715 as U708. The rectifier's own limits: U720's ramp (3.01k, 2.2 nF)\nfrom RECT_DLY "
       "rising ends it at the on-time limit (U721) and blanks the zero-current comparator (U722). JP702, R751 and R752 as "
       "JP701, R749 and R750.", (25.4, 340.36))
a = timer(y3, ("RECT_REQ", "RECT_REQ_N", "RECT_HOLD", "RECT_HOLD_N", "RECT_EMPTY_N", "RECT_TMR",
                "RECT_CHG", "RC_OK", "RECT_REQ_N"),
          (("U714", "U715", "U716", "U717", "U718", "U728"),
           ("C731", "C732", "C733", "C734", "C735", "C745"),
           ("R722", "1k", "r1k_01_0603"), (("R740", "22k", "r22k_0603"),),
           ("C712", "100p", "c100p_np0_0603"), ("JP702", "R751", "R752")))
stub(a["4"], "RC_OK", "r", 5.08)
# the ramp from RECT_DLY rising, the on-time limit and the blanking
XR = 340.36
w = switch("U720", (XR - 20.32, y3), "TMUX1102", "C737", dx=-10.16)
stub(w["2"], "COM", "l", 5.08)
stub(w["4"], "RECT_DLY", "l", 5.08)
t = cmp("U721", (XR + 60.96, y3 + 2.54), "C738")
xr, xjr = XR + 25.4, XR + 35.56
# R725 on U720's side of the two: while U720 holds the ramp, R725's current does not lift C713 through them
r1 = two("R747", "10", "r10r_0603", (XR + 2.54, y3), "r")
r2 = two("R748", "10", "r10r_0603", (XR + 12.7, y3), "r")
path(w["1"], r1["1"], dots=[(XR - 3.81, y3)])
hung("3V3", "R725", "3.01k", "r3k01_01_0603", (XR - 3.81, y3))
s.wire(r1["2"], r2["1"])
path(r2["2"], t["IN+"], dots=[(xr, y3), (xjr, y3)])
to_ground("C713", "2.2n", "c2n2_np0_0603", (xr, y3))
s.local("RECT_RAMP", (xjr + 1.27, y3))
stub(t["IN-"], "HALF", "l")
yb = y3 + 40.64
k = cmp("U722", (XR + 73.66, yb), "C739")
path((xjr, y3), (xjr, k["IN+"][1]), k["IN+"])
xdv = XR + 15.24
hung("3V3", "R726", "107k", "r107k_01_0603", (xdv, yb))
to_ground("R727", "3.16k", "r3k16_01_0603", (xdv, yb))
path((xdv, yb), k["IN-"], dots=[(xdv, yb)])
s.local("V_RBLANK", (xdv + 7.62, yb))
f = ff("U723", (XR + 111.76, y3), "C740")
path(t["OUT"], (XR + 93.98, y3), (XR + 93.98, f["C"][1]), f["C"])
s.local("RECT_TIMEOUT", (XR + 73.66, y3))
path(f["D"], mv(f["D"], -2.54), mv(f["D"], -2.54, -2.54))
label("3V3", mv(f["D"], -2.54, -2.54), "u")
path(f["~{PRE}"], mv(f["~{PRE}"], 0, -5.08), mv(f["~{PRE}"], -5.08, -5.08))
label("ZC_N", mv(f["~{PRE}"], -5.08, -5.08), "l")
path(k["OUT"], (f["~{CLR}"][0], k["OUT"][1]), f["~{CLR}"])
s.local("RECT_BLANK_DONE", (XR + 86.36, k["OUT"][1]))
s.no_connect(f["Q"])
stub(f["~{Q}"], "RECT_OK", "r", 5.08)

# ------------------------------------------------------------------------------------------- zero current
s.note("Zero current: the TLV3501 reads VSW through the BSS131 cascode (its gate at 3V3, so VSW_S stays below about "
       "2.5 V with VSW up to 110 V) and the BAT54S clamp;\nZC_N falls once the drain rises past -3.2 mV. U723 stops "
       "the rectifier at that, after the blanking, or at the on-time limit.\n"
       "D701's pin named COM is the BAT54S's middle pin, on VSW_C, not the net COM.", (25.4, 449.58))
y4 = 492.76
q = s.part("Transistor_FET:BSS138", "Q701", "BSS131", (71.12, y4), part="bss131")
stub(q["D"], "VSW", "u", 10.16)
path(q["G"], (48.26, y4), dots=[(48.26, y4)])
s.local("VSW_G", (55.88, y4))
hung("3V3", "R728", "1k", "r1k_01_0603", (48.26, y4))
to_ground("C714", "10n", "c10n_np0_0603", (48.26, y4))
ys = y4 + 12.7
path(q["S"], (73.66, ys), (96.52, ys), dots=[(81.28, ys), (91.44, ys)])
s.local("VSW_S", (73.66, y4 + 10.16), rot=180)
to_ground("C715", "1n", "c1n_np0_0603", (81.28, ys))
to_ground("R729", "100k", "r100k_0603", (91.44, ys))
r = two("R730", "2.2k", "r2k2_0603", (96.52, ys), "r")
z = s.part("Comparator:TLV3501AIDBV", "U724", "TLV3501", (160.02, ys - 2.54), part="tlv3501")
path(r["2"], z["-"], dots=[(124.46, ys)])
d = s.part("Diode:BAT54S", "D701", "BAT54S", (124.46, ys - 5.08), part="bat54s")
s.local("VSW_C", (137.16, ys))
path(d["K"], mv(d["K"], 2.54), mv(d["K"], 2.54, -5.08))
label("3V3", mv(d["K"], 2.54, -5.08), "u")
stub(d["A"], "COM", "l")
yz = ys - 40.64
path((121.92, yz), (152.4, yz), z["+"], dots=[(132.08, yz), (142.24, yz)])
s.local("ZC_REF", (143.51, yz))
r = two("R732", "4.7M", "r4m7_0603", (121.92, yz + 7.62), "u")
stub(r["1"], "-5V", "d")
to_ground("R731", "3.01k", "r3k01_01_0603", (132.08, yz))
to_ground("C716", "10n", "c10n_np0_0603", (142.24, yz))
path(z["V-"], mv(z["V-"], 0, 2.54), mv(z["SHDN"], 0, 2.54), z["SHDN"], dots=[mv(z["V-"], 0, 2.54)])
gnd(mv(z["V-"], 0, 2.54))
dec(z["V+"], "C741")
stub(z["5"], "ZC_N", "r", 5.08)

# ------------------------------------------------------------------------------------------- the rectifier's delay
s.note("RECT_DLY: RECT_REQ through R736 beside R743 and C717, 47-122 ns to U725's threshold.\nRECT_DRV needs it, so a "
       "RECT_REQ the gate cuts short never reaches the rectifier.\nU726 empties C717 through R738 while RECT_REQ is "
       "low, so each delay starts from none.", (228.6, 449.58))
x0, y5 = 228.6, 474.98
label("RECT_REQ", (x0, y5), "l")
r = two("R736", "1k", "r1k_01_0603", (x0 + 12.7, y5), "r")
r2 = two("R743", "3.01k", "r3k01_01_0603", (x0 + 12.7, y5 - 10.16), "r")
path((x0, y5), r["1"], dots=[(x0 + 5.08, y5), (x0 + 10.16, y5)])
path((x0 + 10.16, y5), (x0 + 10.16, y5 - 10.16), r2["1"])
path(r2["2"], (x0 + 22.86, y5 - 10.16), (x0 + 22.86, y5))
g = s.part("74xGxx:74LVC3G17", "U725", "SN74LVC3G17", (x0 + 73.66, y5), unit=1, part="sn74lvc3g17")
path(r["2"], g["1"], dots=[(x0 + 22.86, y5), (x0 + 27.94, y5), (x0 + 38.1, y5)])
to_ground("C717", "100p", "c100p_np0_0603", (x0 + 27.94, y5))
s.local("RECT_RC", (x0 + 40.64, y5))
stub(g["7"], "RECT_DLY", "r", 5.08)
w = switch("U726", (x0 + 45.72, y5 + 33.02), "TMUX1102", "C743", rise=15.24)
r = two("R738", "100", "r100r_0603", (x0 + 38.1, y5 + 10.16))
s.wire((x0 + 38.1, y5), r["1"])
s.wire(r["2"], w["2"])
s.local("RECT_RC_SW", (x0 + 38.1, y5 + 27.94), rot=180)
path((x0 + 5.08, y5), (x0 + 5.08, w["4"][1]), w["4"])
stub(w["1"], "COM", "r")
for unit, yy, i, o in ((2, y5 + 20.32, "6", "2"), (3, y5 + 40.64, "3", "5")):
    g = s.part("74xGxx:74LVC3G17", "U725", "SN74LVC3G17", (x0 + 111.76, yy), unit=unit, part="sn74lvc3g17")
    path(g[i], mv(g[i], -2.54), mv(g[i], -2.54, 2.54))
    label("COM", mv(g[i], -2.54, 2.54), "d")
    s.no_connect(g[o])
g = s.part("74xGxx:74LVC3G17", "U725", "SN74LVC3G17", (x0 + 142.24, y5 + 20.32), unit=4, part="sn74lvc3g17")
dec(g["VCC"], "C742")
gnd(g["GND"])

s.save(ROOT / "hardware" / "channel" / "trips_output.kicad_sch")
