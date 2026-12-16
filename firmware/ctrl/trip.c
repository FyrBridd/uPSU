/* SPDX-FileCopyrightText: 2026 The Micro Triple Bench PSU contributors
 * SPDX-License-Identifier: GPL-3.0-or-later */
#include "trip.h"

#include <math.h>

#define TRIP_MIN 1.0f
#define TRIP_MAX 33.0f
#define OUT_MARGIN 0.3f /* how far OUT must be below a lower threshold before it applies */
#define FIXED_GAP 0.2f  /* least distance from the setting to a fixed threshold */

float trip_target(const trip_t *t, float v_set)
{
    const float target = t->fixed ? t->v_fixed : 1.1f * v_set + 0.5f;
    return fminf(fmaxf(target, TRIP_MIN), TRIP_MAX);
}

bool trip_allows(const trip_t *t, float v_set)
{
    return !t->fixed || v_set <= t->v_fixed - FIXED_GAP + 1e-4f;
}

float trip_start(trip_t *t, float v_set)
{
    return t->v_now = trip_target(t, v_set);
}

float trip_update(trip_t *t, float v_set, float v_out)
{
    const float target = trip_target(t, v_set);
    /* with a fixed threshold close to the setting, OUT may never be that far below */
    const float margin = fminf(OUT_MARGIN, 0.5f * fmaxf(target - v_set, 0.0f));
    if (target > t->v_now || v_out < target - margin) t->v_now = target;
    return t->v_now;
}
