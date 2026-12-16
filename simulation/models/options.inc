* SPDX-FileCopyrightText: 2026 The Micro Triple Bench PSU contributors
* SPDX-License-Identifier: GPL-3.0-or-later
* Solver settings for switching circuits. Gear integration avoids false ringing
* at hard edges. The step-size check uses reltol x chgtol, so smaller values make
* the solver follow microvolt ringing, which is slow and sometimes fails.
.options method=gear reltol=2e-3 abstol=1e-6 vntol=1e-5 chgtol=1e-9 itl4=200
.options seed=1
