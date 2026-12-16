* SPDX-FileCopyrightText: 2026 The Micro Triple Bench PSU contributors
* SPDX-License-Identifier: GPL-3.0-or-later
* Three DACs on one 16-bit bus. A latch pulse copies the bus to one output.
* Bus pins and latches are 0/1 V. Outputs: a and b 0 to 5 V, c 0 to 34 V.
.subckt dac3 d0 d1 d2 d3 d4 d5 d6 d7 d8 d9 d10 d11 d12 d13 d14 d15 la lb lc a b c com
* binary-weighted resistors: bus = code / 65535
R0 d0 bus 3276800
R1 d1 bus 1638400
R2 d2 bus 819200
R3 d3 bus 409600
R4 d4 bus 204800
R5 d5 bus 102400
R6 d6 bus 51200
R7 d7 bus 25600
R8 d8 bus 12800
R9 d9 bus 6400
R10 d10 bus 3200
R11 d11 bus 1600
R12 d12 bus 800
R13 d13 bus 400
R14 d14 bus 200
R15 d15 bus 100
Ebus level 0 bus 0 1
Sa level ha la 0 swdac
Ca ha 0 100p ic=0
Ra ha 0 1e12
Sb level hb lb 0 swdac
Cb hb 0 100p ic=0
Rb hb 0 1e12
Sc level hc lc 0 swdac
Cc hc 0 100p ic=0
Rc hc 0 1e12
Ea a com ha 0 5
Eb b com hb 0 5
Ec c com hc 0 34
.model swdac sw vt=0.5 vh=0.1 ron=10 roff=1e12
.ends
