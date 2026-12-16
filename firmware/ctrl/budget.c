/* SPDX-FileCopyrightText: 2026 The Micro Triple Bench PSU contributors
 * SPDX-License-Identifier: GPL-3.0-or-later */
#include "budget.h"

#define SOURCE_MARGIN 0.95f

float budget_current(const budget_t *b, float v_set, float i_request)
{
    float power = (b->source_w * SOURCE_MARGIN - b->housekeeping_w) * b->efficiency;
    float amps = power / (v_set + b->headroom_v) - b->min_load_a;
    if (!(v_set >= 0.0f) || !(amps > 0.0f) || !(i_request > 0.0f)) return 0.0f; /* also catches NaN */
    return amps < i_request ? amps : i_request;
}
