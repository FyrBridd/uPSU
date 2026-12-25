* SPDX-FileCopyrightText: 2026 The μPSU contributors
* SPDX-License-Identifier: GPL-3.0-or-later
* Linear stage from MID to the output terminals.
* dac_v: 1/6.6 of the output voltage. dac_i: 2.5 V/A, including the 8 mA sink.
* sense_sel: 0 senses after the ballast, 1 before it. kill: pulls SET to com.
* imon: 0.2 V/A.
* At t_lost the 8 mA sink and the amplifiers' supplies go, and the fail-safe load
* (failsafe=1) connects. iq is the regulator's quiescent current to the output.
* vt is the threshold of the fail-safe MOSFET, and must be negative. Its current
* limit is about 7.7 to 16.1 mA over vt = -1.0 to -2.1 V (10.7 mA at -1.4 V).
* From t_lost the amplifiers' outputs are open, because an unpowered amplifier
* cannot be relied on to hold SET.
.subckt linear mid out com dac_v dac_i sense_sel kill imon t_lost=1e9 iq=1.1m failsafe=1 vt=-1.4
* ripple filter, damped
Lf mid fin 1u
Rlf mid fin 100
Cf1 fin cf1 22u
Rf1 cf1 com 3m
Cf2 fin cf2 47u
Rf2 cf2 com 0.2
* the isolated supplies: lost is 1, then 0 from t_lost. A source with breakpoints
* is used, because time in a B source would force small steps.
Vlost lost com PWL(0 1 {t_lost} 1 {t_lost+1u} 0)
* amplifier supplies: MID or +9V3, whichever is higher, each through a Schottky (0.3 V);
* +9V3 is 7.5 V at the least, so 7.2 V; -5 V
Vn5 com n5 PWL(0 5 {t_lost} 5 {t_lost+1u} 0)
Bsel vsel com V=max(V(mid,com)-0.3,7.2)*V(lost,com)
* regulator, with a 4.7 uF ceramic at its pins (2.5 uF left at 30 V) and 22 uF of
* polymer at the terminals; polymer keeps its value under bias
Xreg fin ro spin nclim imon lt3081 iq={iq}
* protects the SET pin (25 mA, and 10 V to OUT) when OUT is held up from outside, or
* by its own capacitors, while a trip or an amplifier pulls set down
Rspin spin set 1.5k
Co1 ro co1 2.5u
Ro1 co1 com 5m
Rball ro out 50m
Co2 out co2 22u
Ro2 co2 com 40m
Cset set com 4.7n
Rimon imon com 1k
Drev com out drev
* minimum load: 8 mA sink to -5 V
Bsink out com I=8m*min(max(V(out,com)+3,0),1)*V(lost,com)
* fail-safe load: BSP129 depletion MOSFET, gate on -5 V, 91 Ohm in the source. It
* conducts only when -5 V is lost. Square law, 6 Ohm at zero gate voltage whatever
* the threshold vt; vov is smoothed so that it draws nothing below the threshold.
Bov ov 0 V=0.5*(V(n5,fs)-vt+sqrt((V(n5,fs)-vt)**2+4e-4))
Bfs out fs I={failsafe}/(12*abs(vt))*V(ov)**2*tanh(2*V(out,fs)/V(ov))
Rfs fs com 91
* kill transistor
Skill set com kill com swkill
* voltage loop
Bsense sns com V=V(sense_sel,com)>0.5 ? V(ro,com) : V(out,com)
Rv1 sns vfb 56k
Rv2 vfb com 10k
Rdac dac_v vref 10k
Xv vref vfb vsel n5 voa ltc2057hv
Sv voa vo lost com swlost
Cv vo cv 560p
* two resistors of the board's kit, 35.9k
Rvz cv vfb 100k
Rvz2 cv vfb 56k
Dv set vo dsk
Qv kv bv vo qclamp
Dqv kv vfb dsig
Rbv bv set 100k
* The LT3081 cannot sink current, so OUT may stay above its setting for a while.
* This stops the amplifier pulling SET far below OUT meanwhile, which made OUT hunt.
* Rqvl limits its collector current to about 1.3 mA when OUT is held up from outside
* while the amplifiers' supply is low: without it the PNP's gain would drive tens of
* mA into the amplifier's input (10 mA at most) and the DAC.
Qvl kvl bvl out qclamp
Rqvl kvl kvr 22k
Dqvl kvr vref dsig
Rbvl bvl vo 100k
* current loop: IMON x 12.5, then an integrator
Xa imon gfb vsel n5 iga ltc2057hv
Sa iga ig lost com swlost
Ra1 ig gfb 11.5k
Ra2 gfb com 1k
Ri1 ig ifb 10k
Xi dac_i ifb vsel n5 ioa ltc2057hv
Si ioa io lost com swlost
Ci io ci 10n
* 500 Ohm
Riz ci ifb 1k
Riz2 ci ifb 1k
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
.model swlost sw vt=0.5 vh=0.1 ron=1m roff=1e12
.model swkill sw vt=0.5 vh=0.1 ron=5 roff=1e9
.ends
