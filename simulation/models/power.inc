* SPDX-FileCopyrightText: 2026 The μPSU contributors
* SPDX-License-Identifier: GPL-3.0-or-later
* Flyback power stage from the input connector to MID. The secondary return is
* com; the rectifier is in that return, so its gate is referred to com.
* gate, sr and bleed are 0/1 V drives referred to gndp and com respectively.
* ipri: primary current, 1 V/A to gndp, read across the current resistor and its
* inductance. vsw: secondary winding voltage, to com;
* it equals 1.667 x VIN while the primary switch is on.
* The input network's parameters have two sets. The defaults, described below, are the first channel board's input sheet
* (now hardware/base/), the stand-in for the base board. The other is the module on its test carrier, which has no
* filter inductor; tests/test_mid_loop.py's carrier_input() gives it. There vin is the carrier's VIN: Cin0 and rin0 are
* its bulk capacitor and series resistor; r102, rl101 and ll101 are J101's VIN pins, its GNDP pins and their loop; vf
* is the module's VIN; and there is no bulk capacitor after the pins, so cin1 is 1 pF.
* mcin0 is Cin0 as a multiple of 1.97 uF. The 1.97u stays a number in its line: ngspice reads it one digit in the last
* place lower through a parameter, and with that one run of the first set stops with "timestep too small".
.subckt power vin gndp mid com gate sr bleed ipri vsw vin0=20 mid0=0 cmid=300u rsh=10m lsh=1n ll101=470n rl101=4.68m
+ mcin0=1 rin0=2m r102=10m cin1=100u rin1=128m
* input path: vin is the source's side of L101, the input sheet's filter inductor (SPM6530T-R47M170, 470 nH,
* at most 3.63 mOhm, hot x 1.29: 4.68 mOhm; TDK SPM6530 p. 1). vf is the drawn VIN after it.
* C117 on the source's side: 4.7 uF X7R 50 V 1206 (FH 1206B475K500NT), 2 mOhm. FH publishes no curve of
* capacitance against DC voltage, so the figure under bias is an equivalent part's: Samsung CL31B475KBHNNN
* (same size, voltage, dielectric and value), Samsung Electro-Mechanics Component Library, DC Bias graph at
* 25 C and 1 kHz, read 2026-12-20: 4.91 uF at 0 V, 2.87 uF at 20 V, 1.97 uF at 29.4 V. The model takes the
* 29.4 V figure, the smaller. Without C117 the inductor meets the bench source's ideal diode at a node with no
* capacitance.
Cin0 vin c0 1.97u ic={vin0} m={mcin0}
Rin0 c0 gndp {rin0}
* R102: the input sheet's 10 mOhm current resistor, between C117 and L101
Rr102 vin vr {r102}
Ll101 vr vl {ll101} ic=0
Rl101 vl vf {rl101}
* input capacitors. Cin1 and Rin1: C101 on the input sheet, 100 uF hybrid with at most 28 mOhm ESR, in
* series with R101, 100 mOhm, which damps the bench leads. Vcin1 reads the current in that branch.
* Cin2: the ceramics on VIN, 15 uF left at 29.4 V.
Cin1 vf ci {cin1} ic={vin0}
Rin1 ci cr {rin1}
Vcin1 cr gndp 0
Cin2 vf gndp 15u ic={vin0}
* primary
Vpri vf p1 0
Xt1 p1 drain s1 mid t1
* the current resistor rsh and its inductance lsh are in the source path, so they
* carry the discharge of the drain capacitance too
X1 drain sh gate gndp fet
* 1 ohm in series with Cdrain: the loss in the MOSFET's output capacitance, which damps its ring
Cdrain drain cd 300p ic=0
Rcd cd sh 1
Dbody sh drain dfet
Rsh sh shl {rsh}
Lsh shl gndp {lsh}
Bipri ipri gndp V=V(sh,gndp)/{rsh}
* primary clamp: 48 V clamp (a 47 V suppressor and two diodes) from the drain to VIN
Dcl drain cl dfast
Dz cl czz dfast
Vz czz vf 47
* secondary
X2 s1 srs sr com fet
* reads the rectifier's channel current; positive is the wrong way
Vsr srs com 0
Dsr com s1 dfet
Csr s1 com 200p ic=0
Rsn s1 sn 68
Csn sn com 680p ic=0
Evsw vsw com s1 mid 1
* MID capacitors and the switched bleed: 54 Ohm, two 27 Ohm parts in series on the flyback sheet
Cmid mid cm {cmid} ic={mid0}
Rmid cm com 9.3m
Ccer mid com 12u ic={mid0}
S3 mid bl bleed com swbleed
Rbleed bl com 54
* barrier
Ciso gndp com 100p ic=0
Riso gndp com 1e9
.model swbleed sw vt=0.5 vh=0.2 ron=0.1 roff=1e8
.model dfet d is=1e-11 n=1.2 rs=8m
.model dfast d is=1e-9 n=1 rs=0.1
.ends
* MOSFET channel: 1 MOhm to 10 mOhm as the 0/1 V drive rises. The smooth change
* converges where a hysteresis switch sometimes does not.
.subckt fet d s g com
B1 d s I=V(d,s)*exp(-13.8155+18.4207*min(max(V(g,com),0),1))
.ends
