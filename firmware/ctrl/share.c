/* SPDX-FileCopyrightText: 2026 The Micro Triple Bench PSU contributors
 * SPDX-License-Identifier: GPL-3.0-or-later */
#include "share.h"

#include <math.h>

#define STEP_V 0.005f
#define TOTAL_V 0.2f
#define COMMON_GAIN 0.5f
#define BALANCE_OHM 0.05f /* half the expected ballast and lead resistance of both channels */

static float limit(float x, float most) { return fminf(fmaxf(x, -most), most); }

void share_init(share_t *s) { *s = (share_t){ 0 }; }

void share_step(share_t *s, float i1, float i2, float v_set, float v_terminal, bool overload,
                float *v1_set, float *v2_set)
{
    if (!overload && isfinite(i1 + i2 + v_terminal)) {
        s->common = limit(s->common + limit(COMMON_GAIN * (v_set - v_terminal), STEP_V), TOTAL_V);
        const float both = s->common + s->balance + limit(BALANCE_OHM * (i1 - i2), STEP_V);
        s->balance = limit(both, TOTAL_V) - s->common;
    }
    *v1_set = v_set + s->common;
    *v2_set = v_set + s->common + s->balance;
}
