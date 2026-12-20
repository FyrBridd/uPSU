* SPDX-FileCopyrightText: 2026 The μPSU contributors
* SPDX-License-Identifier: GPL-3.0-or-later
* Four sample-and-holds that share one 12-bit converter, as in a small
* microcontroller. All four track while strobe is high and hold while it is low.
* s1 s0 select the channel: 0 to 3 for a to d. strobe, s0 and s1 are 0/1 V.
* b0...b11 are digital nodes. fa...fd are full scales in volts; noise is the RMS
* noise on channel b, in LSB. Its 2.377 us interval never lands on a round stop
* time, where ngspice fails to converge.
* The noise is white: a Gaussian sample every 2.377 us, joined by straight lines,
* as ngspice's TRNOISE makes it. TRNOISE does not follow .options seed in ngspice
* 45.2, so each sample here comes from a hash of its index and seed (two uniform
* numbers, then Box-Muller): the same seed gives the same noise in every run.
.func adc_u(k, s) {sin(k*12.9898+s*78.233)*43758.5453-floor(sin(k*12.9898+s*78.233)*43758.5453)}
.func adc_g(k, s) {sqrt(-2*ln(max(1-adc_u(k, s), 1e-12)))*cos(6.283185307*adc_u(k, s+0.5))}
.subckt adc4 a b c d strobe s0 s1 b0 b1 b2 b3 b4 b5 b6 b7 b8 b9 b10 b11 fa=20 fb=20 fc=20 fd=20 noise=1 seed=1
Bnoise ns 0 V={noise/4096}*((1-(time/2.377u-floor(time/2.377u)))*adc_g(floor(time/2.377u), {seed})
+ +(time/2.377u-floor(time/2.377u))*adc_g(floor(time/2.377u)+1, {seed}))
Ba ta 0 V=V(a)/{fa}
Bb tb 0 V=V(b)/{fb}+V(ns)
Bc tc 0 V=V(c)/{fc}
Bd td 0 V=V(d)/{fd}
Xa ta strobe ha hold
Xb tb strobe hb hold
Xc tc strobe hc hold
Xd td strobe hd hold
* code: 0 to 1 full scale, centred in its step. Larger jumps upset the solver.
Bcode code 0 V=(floor(4096*min(max(V(s1)>0.5 ? (V(s0)>0.5 ? V(hd) : V(hc)) : (V(s0)>0.5 ? V(hb) : V(ha)),0),0.9999))+0.5)/4096
B0 a0 0 V=floor(V(code)*4096)-2*floor(V(code)*2048)
B1 a1 0 V=floor(V(code)*2048)-2*floor(V(code)*1024)
B2 a2 0 V=floor(V(code)*1024)-2*floor(V(code)*512)
B3 a3 0 V=floor(V(code)*512)-2*floor(V(code)*256)
B4 a4 0 V=floor(V(code)*256)-2*floor(V(code)*128)
B5 a5 0 V=floor(V(code)*128)-2*floor(V(code)*64)
B6 a6 0 V=floor(V(code)*64)-2*floor(V(code)*32)
B7 a7 0 V=floor(V(code)*32)-2*floor(V(code)*16)
B8 a8 0 V=floor(V(code)*16)-2*floor(V(code)*8)
B9 a9 0 V=floor(V(code)*8)-2*floor(V(code)*4)
B10 a10 0 V=floor(V(code)*4)-2*floor(V(code)*2)
B11 a11 0 V=floor(V(code)*2)
Abits [a0 a1 a2 a3 a4 a5 a6 a7 a8 a9 a10 a11] [b0 b1 b2 b3 b4 b5 b6 b7 b8 b9 b10 b11] tobits
.model tobits adc_bridge(in_low=0.4 in_high=0.6)
.ends
.subckt hold in strobe out
S1 in out strobe 0 swhold
C1 out 0 1n ic=0
R1 out 0 1e12
.model swhold sw vt=0.5 vh=0.1 ron=10 roff=1e12
.ends
