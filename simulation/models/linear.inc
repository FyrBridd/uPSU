* SPDX-FileCopyrightText: 2026 The Micro Triple Bench PSU contributors
* SPDX-License-Identifier: GPL-3.0-or-later
* Linear stage from MID to the output terminals.
* dac_v: 1/6.6 of the output voltage. dac_i: 2.5 V/A, including the 8 mA sink.
* sense_sel: 0 senses after the ballast, 1 before it. kill: pulls SET to com.
* imon: 0.2 V/A.
.subckt linear mid out com dac_v dac_i sense_sel kill imon
* ripple filter, damped
Lf mid fin 1u
Rlf mid fin 100
Cf1 fin cf1 22u
Rf1 cf1 com 3m
Cf2 fin cf2 47u
Rf2 cf2 com 0.2
* amplifier supplies: MID or 5 V, whichever is higher; -5 V
Vn5 com n5 5
Bsel vsel com V=max(V(mid,com)-0.3,4.7)
* regulator, with a 4.7 uF ceramic at its pins (2.5 uF left at 30 V) and 27 uF of
* polymer at the terminals; polymer keeps its value under bias
Xreg fin ro spin nclim imon lt3081
* protects the SET pin (25 mA, and 10 V to OUT) when OUT is held up from outside, or
* by its own capacitors, while a trip or an amplifier pulls set down
Rspin spin set 1.5k
Co1 ro co1 2.5u
Ro1 co1 com 5m
Rball ro out 50m
Co2 out co2 27u
Ro2 co2 com 30m
Cset set com 4.7n
Rimon imon com 1k
Drev com out drev
* minimum load: 8 mA sink to -5 V
Bsink out com I=8m*min(max(V(out,com)+3,0),1)
* kill transistor
Skill set com kill com swkill
* voltage loop
Bsense sns com V=V(sense_sel,com)>0.5 ? V(ro,com) : V(out,com)
Rv1 sns vfb 56k
Rv2 vfb com 10k
Rdac dac_v vref 10k
Xv vref vfb vsel n5 vo ltc2057hv
Cv vo cv 560p
Rvz cv vfb 36k
Dv set vo dsk
Qv kv bv vo qclamp
Dqv kv vfb dsig
Rbv bv set 100k
* The LT3081 cannot sink current, so OUT may stay above its setting for a while.
* This stops the amplifier pulling SET far below OUT meanwhile, which made OUT hunt.
Qvl kvl bvl out qclamp
Dqvl kvl vref dsig
Rbvl bvl vo 100k
* current loop: IMON x 12.5, then an integrator
Xa imon gfb vsel n5 ig ltc2057hv
Ra1 ig gfb 11.5k
Ra2 gfb com 1k
Ri1 ig ifb 10k
Xi dac_i ifb vsel n5 io ltc2057hv
Ci io ci 10n
Riz ci ifb 500
Di set io dsig
Qi ki bi io qclamp
Dqi ki ifb dsig
Rbi bi set 100k
.model dsig d is=2.5n n=1.75 rs=0.6 cjo=4p tt=4n
* Schottky, so that vo sits close enough to SET for the second clamp to stay off
.model dsk d is=200n n=1.05 rs=1 cjo=10p
.model drev d is=1u n=1.2 rs=30m
* stops an idle amplifier's output from drifting far above SET. The diode in its
* collector stops it conducting backwards when SET is below the DAC voltage.
.model qclamp pnp is=2e-14 bf=250 br=5
.model swkill sw vt=0.5 vh=0.1 ron=5 roff=1e9
.ends
