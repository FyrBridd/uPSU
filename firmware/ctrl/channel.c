/* SPDX-FileCopyrightText: 2026 The Micro Triple Bench PSU contributors
 * SPDX-License-Identifier: GPL-3.0-or-later */
#include "channel.h"

#include <math.h>

#define SINK_A 0.008f
#define VIN_MIN 4.3f           /* full voltage is needed from 4.5 V, so allow for ripple and dips */
#define LOW_VIN_STEPS 2
#define MID_MIN 1.6f
#define MID_MAX 32.5f
#define MID_SLEW 5000.0f       /* V/s */
#define MID_CAPACITANCE 420e-6f /* with the ripple filter */
#define DROPOUT 1.7f           /* keep the DAC this far below MID */
#define LEAD 1.5f              /* how far MID may run ahead of OUT while it rises */
#define CLAMP_MARGIN 0.4f      /* keeps the LT3081's SET-to-OUT diodes off */
#define BLEED_MARGIN 0.5f
#define RESET_STEPS 2          /* trip latch held in reset */
#define CHECK_STEPS 4          /* and time for it to trip again */
#define START_MARGIN 0.3f

void ch_init(ch_t *ch, float headroom_v, float t_s)
{
    *ch = (ch_t){ .headroom_v = headroom_v, .t_s = t_s };
}

void ch_set(ch_t *ch, float v_set, float i_limit, float i_available)
{
    ch->v_set = v_set;
    ch->i_limit = i_limit;
    ch->i_available = i_available;
}

void ch_enable(ch_t *ch, bool on)
{
    if (ch->state == CH_FAULT) return;
    if (on && !ch->on) {
        ch->state = CH_STARTING;
        ch->start_steps = ch->low_vin_steps = 0;
    }
    if (!on) ch->state = CH_OFF;
    ch->on = on;
}

void ch_clear_fault(ch_t *ch)
{
    if (ch->state == CH_FAULT) ch->state = CH_OFF;
}

static void fault(ch_t *ch)
{
    ch->state = CH_FAULT;
    ch->on = false;
}

/* Highest rate at which the source can charge MID while feeding the load. */
static float rise_per_step(const ch_t *ch, float iout)
{
    const float spare = fmaxf(ch->i_available - iout, 0.1f * ch->i_available);
    return fminf(MID_SLEW, spare / MID_CAPACITANCE) * ch->t_s;
}

static void move_mid(ch_t *ch, const ch_meas_t *m, float target)
{
    target = fminf(fmaxf(target, MID_MIN), MID_MAX);
    /* Start a rise from where MID really is, if that is well above the setting.
     * Following smaller differences would chase noise upwards. */
    const float present = m->vmid > ch->vmid_set + BLEED_MARGIN ? m->vmid : ch->vmid_set;
    const float from = fminf(present, target);
    ch->vmid_set = fminf(target, from + rise_per_step(ch, m->iout));
}

static void run_start(ch_t *ch, const ch_meas_t *m)
{
    ch->dac_v = fmaxf(m->vout, 0.0f);
    if (++ch->start_steps <= RESET_STEPS + CHECK_STEPS) return;
    const float target = ch->dac_v + ch->headroom_v;
    move_mid(ch, m, target);
    if (m->vmid > target - START_MARGIN) ch->state = CH_ON;
}

static void run_on(ch_t *ch, const ch_meas_t *m)
{
    const bool limiting = m->iout > 0.97f * ch->i_limit;
    const float reach = m->vout + (limiting ? 0.0f : LEAD);
    /* a falling output still needs MID above it */
    const float wanted = fmaxf(fminf(ch->v_set, reach), fminf(m->vout, ch->v_set + LEAD));
    const float mid_before = ch->vmid_set;
    move_mid(ch, m, fmaxf(wanted, m->vout > ch->v_set ? m->vout : 0.0f) + ch->headroom_v);

    float dac = fmaxf(ch->v_set, m->vout - CLAMP_MARGIN);
    /* MID moves first: rise only as far as it was already set. This never pulls
     * the DAC down, or the output would ratchet downwards in current limit. While
     * limiting, stay a little above OUT so the current loop keeps control. */
    const float margin = limiting ? DROPOUT : ch->headroom_v;
    if (dac > ch->dac_v) dac = fmaxf(ch->dac_v, fminf(dac, mid_before - margin));
    ch->dac_v = fminf(dac, fmaxf(m->vmid - DROPOUT, 0.0f));
}

ch_out_t ch_step(ch_t *ch, const ch_meas_t *m)
{
    const bool running = ch->state == CH_STARTING || ch->state == CH_ON;
    const bool checked = ch->state == CH_ON || ch->start_steps >= RESET_STEPS + CHECK_STEPS;
    if (running) {
        if (m->vin_fresh) ch->low_vin_steps = m->vin < VIN_MIN ? ch->low_vin_steps + 1 : 0;
        if (!isfinite(m->vin + m->vmid + m->vout + m->iout)) fault(ch);
        else if (m->tripped && checked) fault(ch);
        else if (ch->low_vin_steps >= LOW_VIN_STEPS) fault(ch);
    }

    ch_out_t out = { .state = ch->state };
    switch (ch->state) {
    case CH_STARTING: run_start(ch, m); break;
    case CH_ON: run_on(ch, m); break;
    default:
        ch->vmid_set = ch->dac_v = 0.0f;
        break;
    }

    if (ch->state == CH_STARTING || ch->state == CH_ON) {
        const bool testing = ch->state == CH_STARTING && ch->start_steps <= RESET_STEPS + CHECK_STEPS;
        out.gate_enable = !testing;
        out.trip_reset = ch->state == CH_STARTING && ch->start_steps <= RESET_STEPS;
        out.dac_i = ch->i_limit + SINK_A;
    }
    out.state = ch->state;
    out.vmid_set = ch->vmid_set;
    out.dac_v = ch->dac_v;
    out.bleed = m->vmid > ch->vmid_set + BLEED_MARGIN;
    return out;
}
