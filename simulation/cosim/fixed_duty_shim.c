/* SPDX-FileCopyrightText: 2026 The μPSU contributors
 * SPDX-License-Identifier: GPL-3.0-or-later */
/* Drives the power stage at a fixed duty, with no control loop.
 * Arguments: "duty=0.49", and the dead times "after=" (gate off to rectifier on) and "before=" (rectifier off
 * to gate on), s. Outputs: gate, rectifier gate. One unused input. */
#include <stdlib.h>
#include <string.h>
#include "ngspice/cmtypes.h"
#include "ngspice/cosim.h"

#define PERIOD 5e-6
/* The dead times the drawn interlock (hardware/channel/trips_output.kicad_sch) makes at GATE_DRV and RECT_DRV with
 * the models' own delays and the link at 70 ns, from commands 50 ns apart: measured on the drawn chain, the input
 * side's least gate period included. Both drivers are the same model, so these are the dead times at the MOSFETs too.
 * tests/test_power_stage.py measures the chain again and checks them against the drawn circuit's hand sums. */
#define AFTER 266.8e-9
#define BEFORE 225.8e-9

enum { GATE, SR, N_OUT };
typedef struct { int phase; double next, start, duty, after, before; } shim_t;

static void set_output(struct co_info *info, unsigned pin, int high)
{
    Digital_t value = { high ? ONE : ZERO, STRONG };
    info->out_fn(info, pin, &value);
}

static void on_input(struct co_info *info, unsigned pin, Digital_t *value) {}

static void on_step(struct co_info *info)
{
    shim_t *s = info->handle;
    if (s->next > info->vtime) return;
    info->vtime = s->next;
    switch (s->phase) {
    case 0:
        s->start = s->next;
        s->next = s->start + s->duty * PERIOD;
        set_output(info, GATE, 1);
        break;
    case 1:
        s->next += s->after;
        set_output(info, GATE, 0);
        break;
    case 2:
        s->next = s->start + PERIOD - s->before;
        set_output(info, SR, 1);
        break;
    default:
        s->next = s->start + PERIOD;
        set_output(info, SR, 0);
    }
    s->phase = (s->phase + 1) % 4;
}

static void on_exit_sim(struct co_info *info) { free(info->handle); }

void Cosim_setup(struct co_info *info)
{
    shim_t *s = calloc(1, sizeof *s);
    s->next = 1e-6;
    s->after = AFTER;
    s->before = BEFORE;
    for (unsigned i = 0; i < info->sim_argc; i++)
        if (!strncmp(info->sim_argv[i], "duty=", 5)) s->duty = atof(info->sim_argv[i] + 5);
        else if (!strncmp(info->sim_argv[i], "after=", 6)) s->after = atof(info->sim_argv[i] + 6);
        else if (!strncmp(info->sim_argv[i], "before=", 7)) s->before = atof(info->sim_argv[i] + 7);
    info->handle = s;
    info->in_count = 1;
    info->out_count = N_OUT;
    info->inout_count = 0;
    info->step = on_step;
    info->in_fn = on_input;
    info->cleanup = on_exit_sim;
    info->method = Normal;
}
