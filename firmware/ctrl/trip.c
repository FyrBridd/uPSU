#include "trip.h"

#include <math.h>

#define TRIP_MIN 1.0f
#define TRIP_MAX 33.0f
#define OUT_MARGIN 0.3f

float trip_target(const trip_t *t, float v_set)
{
    const float target = t->fixed ? t->v_fixed : 1.1f * v_set + 0.5f;
    return fminf(fmaxf(target, TRIP_MIN), TRIP_MAX);
}

bool trip_allows(const trip_t *t, float v_set)
{
    return !t->fixed || v_set <= t->v_fixed;
}

float trip_update(trip_t *t, float v_set, float v_out)
{
    const float target = trip_target(t, v_set);
    if (target > t->v_now || v_out < target - OUT_MARGIN) t->v_now = target;
    return t->v_now;
}
