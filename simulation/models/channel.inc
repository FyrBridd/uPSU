* SPDX-FileCopyrightText: 2026 The μPSU contributors
* SPDX-License-Identifier: GPL-3.0-or-later
* One complete channel. gndp and com are the isolated input and output grounds.
* The circuit must define the d_cosim model "chmodel", with "channel" among its
* sim_args. vos is an error in the voltage setting; seed sets the ADC's noise. Probe points inside: mid, ipri, kill, gatep, dac_v, dac_i, thr.
.subckt channel vin gndp out com vin0=20 mid0=0 vos=0 seed=1
Xpow vin gndp mid com gatep srs bleed ipri vsw power vin0={vin0} mid0={mid0}
* the gate signal crosses the digital isolator
Egate gatep gndp gates com 1
Xtrip mid out com ipri gndp vsw thr gate sr reset gates srs kill tripped trips
Vos dac_vx dac_v {vos/6.6}
Xlin mid out com dac_vx dac_i sense kill imon linear
Xctl vsw mid out imon tripped gate sr bleed sense enable reset dac_v dac_i thr com chcontroller seed={seed}
.ends
* The ADC, the DACs and both C control cores. Control pins are 0/1 V.
.subckt chcontroller vsw vmid vout imon trip gate sr bleed sense enable reset dac_v dac_i thr com seed=1
Evsw nvsw 0 vsw com 1
Evmid nvmid 0 vmid com 1
Evout nvout 0 vout com 1
Eimon nimon 0 imon com 1
Etrip ntrip 0 trip com 1
Xadc nvsw nvmid nvout nimon astrobe as0 as1 b0 b1 b2 b3 b4 b5 b6 b7 b8 b9 b10 b11 adc4 fa=60 fb=40 fc=40 fd=0.5 seed={seed}
Atrip [ntrip] [dtrip] tobit
.model tobit adc_bridge(in_low=0.4 in_high=0.6)
Actl [b0 b1 b2 b3 b4 b5 b6 b7 b8 b9 b10 b11 dtrip]
+ [dgate dsr dstrobe ds0 ds1 dbleed dsense denable dreset
+ dl0 dl1 dl2 q0 q1 q2 q3 q4 q5 q6 q7 q8 q9 q10 q11 q12 q13 q14 q15] null chmodel
Aout [dgate dsr dstrobe ds0 ds1 dbleed dsense denable dreset
+ dl0 dl1 dl2 q0 q1 q2 q3 q4 q5 q6 q7 q8 q9 q10 q11 q12 q13 q14 q15]
+ [agate asr astrobe as0 as1 ableed asense aenable areset
+ l0 l1 l2 d0 d1 d2 d3 d4 d5 d6 d7 d8 d9 d10 d11 d12 d13 d14 d15] tolevel
.model tolevel dac_bridge(out_low=0 out_high=1 t_rise=10n t_fall=10n)
Xdac d0 d1 d2 d3 d4 d5 d6 d7 d8 d9 d10 d11 d12 d13 d14 d15 l0 l1 l2 dac_v dac_i thr com dac3
Egate gate com agate 0 1
Esr sr com asr 0 1
Ebleed bleed com ableed 0 1
Esense sense com asense 0 1
Eenable enable com aenable 0 1
Ereset reset com areset 0 1
.ends
