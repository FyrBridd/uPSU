* SPDX-FileCopyrightText: 2026 The μPSU contributors
* SPDX-License-Identifier: GPL-3.0-or-later
* Channel controller: the ADC and the C control core. Pins are analogue and
* referred to com; gate to reset are 0/1 V. The circuit must define the d_cosim
* model "ctlmodel". mid_lo and mid_fs narrow the MID converter range, for loop gain
* measurements only; the shim needs the same values.
.subckt controller vsw vmid vout imon trip gate sr bleed sense enable reset com mid_lo=0 mid_fs=40 seed=1
Evsw nvsw 0 vsw com 1
Bvmid nvmid 0 V=V(vmid,com)-{mid_lo}
Evout nvout 0 vout com 1
Eimon nimon 0 imon com 1
Etrip ntrip 0 trip com 1
Xadc nvsw nvmid nvout nimon astrobe as0 as1 b0 b1 b2 b3 b4 b5 b6 b7 b8 b9 b10 b11 adc4 fa=60 fb={mid_fs} fc=40 fd=0.5 seed={seed}
Atrip [ntrip] [dtrip] tobit
.model tobit adc_bridge(in_low=0.4 in_high=0.6)
Actl [b0 b1 b2 b3 b4 b5 b6 b7 b8 b9 b10 b11 dtrip]
+ [dgate dsr dstrobe ds0 ds1 dbleed dsense denable dreset] null ctlmodel
Aout [dgate dsr dstrobe ds0 ds1 dbleed dsense denable dreset]
+ [agate asr astrobe as0 as1 ableed asense aenable areset] tolevel
.model tolevel dac_bridge(out_low=0 out_high=1 t_rise=10n t_fall=10n)
Egate gate com agate 0 1
Esr sr com asr 0 1
Ebleed bleed com ableed 0 1
Esense sense com asense 0 1
Eenable enable com aenable 0 1
Ereset reset com areset 0 1
.ends
