/* SPDX-FileCopyrightText: 2026 The Micro Triple Bench PSU contributors
 * SPDX-License-Identifier: GPL-3.0-or-later */
/* Proof that C code can control a converter in ngspice: a 200 kHz buck.
 * Inputs: 12 ADC bits of the output voltage (20 V full scale).
 * Outputs: gate, ADC strobe. */
#include <stdio.h>
#include <stdlib.h>
#include "ngspice/cmtypes.h"
#include "ngspice/cosim.h"

#define PERIOD 5e-6
#define STROBE_END (0.93 * PERIOD)
#define UPDATE (0.96 * PERIOD)

enum { GATE, STROBE, N_OUT };
enum { N_IN = 12 };
typedef enum { START, GATE_OFF, HOLD, CONTROL } phase_t;

typedef struct {
    phase_t phase;
    double next, cycle_start, duty, integral, last_error;
    unsigned code;
    FILE *log;
} shim_t;

static double pid(shim_t *s, double vout)
{
    const double ki = 2600.0, kp = 0.17, kd = 5.8e-6, target = 5.0;
    double error = target - vout;
    double slope = (error - s->last_error) / PERIOD;
    s->last_error = error;
    s->integral += ki * error * PERIOD;
    if (s->integral < 0) s->integral = 0;
    if (s->integral > 0.9) s->integral = 0.9;
    double duty = s->integral + kp * error + kd * slope;
    return duty < 0 ? 0 : duty > 0.9 ? 0.9 : duty;
}

static void set_output(struct co_info *info, unsigned pin, int high)
{
    Digital_t value = { high ? ONE : ZERO, STRONG };
    info->out_fn(info, pin, &value);
}

static void on_input(struct co_info *info, unsigned pin, Digital_t *value)
{
    shim_t *s = info->handle;
    if (value->state == ONE) s->code |= 1u << pin;
    else s->code &= ~(1u << pin);
}

/* Runs events up to info->vtime, returning early at each output change so
 * that ngspice places the edge at its exact time. */
static void on_step(struct co_info *info)
{
    shim_t *s = info->handle;
    while (s->next <= info->vtime) {
        double now = s->next;
        switch (s->phase) {
        case START:
            s->cycle_start = now;
            s->phase = GATE_OFF;
            s->next = now + (s->duty > 0.001 ? s->duty : 0.001) * PERIOD;
            info->vtime = now;
            set_output(info, GATE, s->duty > 0.001);
            set_output(info, STROBE, 1);
            return;
        case GATE_OFF:
            s->phase = HOLD;
            s->next = s->cycle_start + STROBE_END;
            info->vtime = now;
            set_output(info, GATE, 0);
            return;
        case HOLD:
            s->phase = CONTROL;
            s->next = s->cycle_start + UPDATE;
            info->vtime = now;
            set_output(info, STROBE, 0);
            return;
        case CONTROL: {
            double vout = s->code * (20.0 / 4096);
            s->duty = pid(s, vout);
            fprintf(s->log, "%.9g,%.6g,%.6g\n", now, vout, s->duty);
            s->phase = START;
            s->next = s->cycle_start + PERIOD;
            break;
        }
        }
    }
}

static void on_exit_sim(struct co_info *info)
{
    shim_t *s = info->handle;
    fclose(s->log);
    free(s);
}

void Cosim_setup(struct co_info *info)
{
    shim_t *s = calloc(1, sizeof *s);
    s->next = 1e-6;
    s->log = fopen("shim.csv", "w");
    fprintf(s->log, "t,vout,duty\n");
    info->handle = s;
    info->in_count = N_IN;
    info->out_count = N_OUT;
    info->inout_count = 0;
    info->step = on_step;
    info->in_fn = on_input;
    info->cleanup = on_exit_sim;
    info->method = Normal;
}
