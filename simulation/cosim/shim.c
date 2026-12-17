/* SPDX-FileCopyrightText: 2026 The μPSU contributors
 * SPDX-License-Identifier: GPL-3.0-or-later */
/* Runs the C control core inside ngspice (d_cosim). It stands in for the
 * microcontroller's hardware: PWM timer, ADC timing, DACs and serial link.
 *
 * The netlist sends a list of timed commands as sim_args, "<time>:<command>",
 * for example "0:mid=32" or "6m:loopgain=2000". Each controller writes one CSV
 * line per switching cycle.
 *
 * By default only MID is regulated. The argument "channel" adds the DACs and the
 * rest of the channel controller, and a small part of the primary controller:
 * it applies the power budget, sets the trip threshold, and passes settings on.
 * Commands are then set=<V>/<A>, on, off, clear and source_w=<W>.
 *
 * With the argument "share", one instance runs two channels in parallel. It has
 * two sets of pins, the second after the first, and commands for the second
 * channel start with "ch2.". Both sense before their ballast, trim their settings
 * to share the load, and turn off together. (With one instance for each channel,
 * ngspice lets one run ahead of the other, and readings arrive in the wrong order.)
 *
 * Fault commands: force=<V> makes the channel firmware drive the DAC and MID to
 * a voltage and ignore trips, until the next set or clear. freeze stops the
 * channel firmware for good. gate_high and sr_high hold a drive pin high.
 * thr_stop stops the threshold signal. */
#include <math.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "ngspice/cmtypes.h"
#include "ngspice/cosim.h"
#include "budget.h"
#include "channel.h"
#include "flyback.h"
#include "loopgain.h"
#include "share.h"
#include "trip.h"

/* inputs: the 12-bit converter's result and the trip signal */
enum { IN_CODE = 0, IN_TRIP = 12, N_IN };
enum { GATE, SR, STROBE, SEL0, SEL1, BLEED, SENSE_SEL, ENABLE, TRIP_RESET, N_OUT_MID,
    LATCH0 = N_OUT_MID, DAC_BIT0 = LATCH0 + 3, N_OUT = DAC_BIT0 + 16 };
enum { DAC_V, DAC_I, DAC_THR, N_DAC };
/* converter channels, in conversion order */
enum { VSW, VMID, VOUT, IMON, N_CH };

#define VSW_FS 60.0
#define VMID_FS 40.0
#define VOUT_FS 40.0
#define IMON_FS 0.5
#define IMON_OHM_GAIN 0.2     /* 1 kOhm on a 1:5000 monitor, V/A */
#define SINK_A 0.008          /* the minimum load also flows through the monitor */

#define PERIOD 5e-6
#define TIMER_STEP 184e-12
#define LEAD 150e-9           /* frame starts this long before the gate */
#define QUIET_SAMPLE 50e-9    /* sample point for short pulses, after the frame starts */
#define SAMPLE_BEFORE_OFF 250e-9
#define VIN_VALID_ON 600e-9   /* in shorter pulses, ringing spoils the VIN reading */
#define VIN_PLAUSIBLE 3.0     /* a lower reading means that a hardware limit cut the pulse short */
#define VIN_LOWEST 0.85       /* of the source's nominal voltage; the duty is cut to stay above it */
#define VIN_LOWEST_V 4.4
#define CONVERT 100e-9        /* per channel */
#define DEAD 50e-9
#define COMPUTE 4.5e-6        /* after the gate; results apply to the next cycle */

/* DAC full scales: output volts, amps, threshold volts */
#define DAC_V_FS 33.0
#define DAC_I_FS 2.0
#define DAC_THR_FS 34.0
#define LATCH_AFTER 20e-9     /* one DAC is updated per cycle, after the compute step */
#define LATCH_LENGTH 60e-9

#define CH_CYCLES 10          /* the channel sequencer runs every 50 us */
#define HEADROOM 2.0
#define THRESHOLD_SETTLE 5e-3 /* threshold filter, before a higher setting is passed on */
#define HOUSEKEEPING_W 1.5
#define SHARE_CYCLES 2000     /* 10 ms */

#define N_SP 1.6667
#define VSW_TO_VIN ((1 + 0.4 / 20) / N_SP) /* corrects for the drop across T1's leakage */
#define MID_SLEW 5000.0       /* V/s, for the mid= command */

#define MAX_COMMANDS 40
#define MAX_EVENTS 20
#define MAX_LG 12

typedef enum { EV_STROBE_ON, EV_SAMPLE, EV_CONVERTED, EV_GATE_ON, EV_GATE_OFF, EV_SR_ON, EV_SR_OFF, EV_COMPUTE, EV_LATCH_ON, EV_LATCH_OFF, EV_FRAME } event_t;

typedef struct { double when; char text[48]; } command_t;

typedef struct shim {
    struct co_info *info;
    unsigned first_out;       /* this controller's first output pin */
    struct shim *other;       /* the second channel in parallel, if any */
    /* present outputs, and inputs as raw codes */
    bool out[N_OUT];
    unsigned code, result[N_CH];
    unsigned channel;
    bool trip;
    /* frame schedule */
    struct { double when; event_t what; } ev[MAX_EVENTS];
    int n_ev, next_ev;
    double frame;             /* start of this frame */
    double gate_on_s;         /* pulse in use, for knowing whether VIN is valid */
    /* control */
    fb_t fb;
    fb_out_t drive;
    double vin, mid_target, mid_set;
    double mid_lo, mid_fs;    /* MID converter range */
    /* loop gain: all frequencies are injected together. Each fits a whole number
     * of periods into the same window, so they do not disturb each other. */
    lg_t lg[MAX_LG];
    double lg_freq[MAX_LG];
    int lg_count, lg_reported;
    enum { LG_IDLE, LG_WAITING, LG_RUNNING, LG_DONE } lg_state;
    lg_point_t lg_last;
    /* channel mode */
    bool channel_mode;
    ch_t ch;
    ch_out_t ch_out;
    double mid_step;          /* MID setting's change per cycle while it rises */
    int cycles;
    unsigned dac_wanted[N_DAC], dac_code[N_DAC], dac_channel;
    /* primary controller */
    trip_t trip_threshold;
    budget_t budget;
    double vin_nominal;       /* negotiated with the source */
    double v_request, i_request, pass_on_at;
    bool setting_waits, on_waits;
    bool vin_seen;            /* since the last channel step */
    /* parallel channels; the first one runs the trim */
    share_t share;
    double trim, sum_i, sum_vout;
    int n_sum;
    /* faults */
    double force_v;
    bool frozen, gate_stuck, sr_stuck, reset_stuck, threshold_stopped;
    command_t cmd[MAX_COMMANDS];
    int n_cmd, next_cmd;
    FILE *log;
} shim_t;

typedef struct {
    int n;
    shim_t ctl[2];
} world_t;

static void set_output(shim_t *s, unsigned pin, bool high)
{
    Digital_t value = { high ? ONE : ZERO, STRONG };
    if (s->out[pin] == high) return;
    if ((pin == GATE && s->gate_stuck) || (pin == SR && s->sr_stuck) || (pin == TRIP_RESET && s->reset_stuck)) return;
    s->out[pin] = high;
    s->info->out_fn(s->info, s->first_out + pin, &value);
}

static void on_input(struct co_info *info, unsigned pin, Digital_t *value)
{
    shim_t *s = &((world_t *)info->handle)->ctl[pin / N_IN];
    pin %= N_IN;
    bool high = value->state == ONE;
    if (pin == IN_TRIP) { s->trip = high; return; }
    if (high) s->code |= 1u << pin;
    else s->code &= ~(1u << pin);
}

static double adc(const shim_t *s, unsigned channel, double full_scale)
{
    return (s->result[channel] + 0.5) * full_scale / 4096;
}

static double mid_volts(const shim_t *s) { return s->mid_lo + adc(s, VMID, s->mid_fs); }

static void select_channel(shim_t *s, unsigned channel)
{
    s->channel = channel;
    set_output(s, SEL0, channel & 1);
    set_output(s, SEL1, channel & 2);
}

/* ---- commands ---- */

static double parse_time(const char *text)
{
    char *end;
    double t = strtod(text, &end);
    return *end == 'm' ? t * 1e-3 : *end == 'u' ? t * 1e-6 : t;
}

static void add_command(shim_t *s, const char *text, int channel)
{
    const char *colon = strchr(text, ':');
    if (!colon) return; /* "none" */
    const char *body = colon + 1;
    bool second = !strncmp(body, "ch2.", 4);
    if (second != (channel == 2)) return;
    if (s->n_cmd == MAX_COMMANDS) { fprintf(stderr, "too many commands: failed!\n"); return; }
    command_t *c = &s->cmd[s->n_cmd++];
    c->when = parse_time(text);
    snprintf(c->text, sizeof c->text, "%s", second ? body + 4 : body);
}

static void run_command(shim_t *s, const char *text, double now)
{
    const char *eq = strchr(text, '='), *slash = strchr(text, '/');
    double value = eq ? atof(eq + 1) : 0;
    if (!strncmp(text, "set=", 4) || !strcmp(text, "clear")) s->force_v = 0;
    if (!strncmp(text, "set=", 4) && slash) {
        bool rising = value > s->ch.v_set;
        s->v_request = value;
        s->i_request = atof(slash + 1);
        s->pass_on_at = rising ? now + THRESHOLD_SETTLE : now;
        s->setting_waits = true;
    }
    else if (!strcmp(text, "on")) {
        s->on_waits = true;
        if (s->ch.state == CH_OFF) { /* wait for the threshold to reach its starting value */
            trip_start(&s->trip_threshold, (float)s->v_request);
            s->pass_on_at = now + THRESHOLD_SETTLE;
            s->setting_waits = true;
        }
    }
    else if (!strcmp(text, "off")) { s->on_waits = false; ch_enable(&s->ch, false); }
    else if (!strcmp(text, "clear")) ch_clear_fault(&s->ch);
    else if (!strncmp(text, "source_w=", 9)) { s->budget.source_w = (float)value; s->setting_waits = true; }
    else if (!strncmp(text, "force=", 6)) s->force_v = value;
    else if (!strcmp(text, "freeze")) s->frozen = true;
    else if (!strcmp(text, "gate_high")) { set_output(s, GATE, true); s->gate_stuck = true; }
    else if (!strcmp(text, "sr_high")) { set_output(s, SR, true); s->sr_stuck = true; }
    else if (!strcmp(text, "reset_high")) { set_output(s, TRIP_RESET, true); s->reset_stuck = true; }
    else if (!strcmp(text, "thr_stop")) s->threshold_stopped = true;
    else if (!strncmp(text, "mid=", 4)) s->mid_target = value;
    else if (!strncmp(text, "loopgain=", 9) && s->lg_count < MAX_LG) {
        s->lg_freq[s->lg_count++] = value;
        s->lg_state = LG_WAITING;
    }
    else fprintf(stderr, "unknown command %s: failed!\n", text);
}

/* ---- control, once per switching cycle ---- */

static unsigned dac_code(double value, double full_scale)
{
    return (unsigned)lround(fmin(fmax(value / full_scale, 0), 1) * 65535);
}

static void start_loop_gain(shim_t *s)
{
    double lowest = s->lg_freq[0];
    for (int i = 1; i < s->lg_count; i++) lowest = fmin(lowest, s->lg_freq[i]);
    uint32_t cycles = (uint32_t)(fmax(4e-3, 2 / lowest) / PERIOD);
    /* In discontinuous conduction MID responds less to the duty, so the signal must
     * be larger to stand clear of the MID converter's noise. */
    float most = s->fb.continuous ? 0.004f : 0.03f;
    float amplitude = fminf(most, 0.15f * s->drive.duty_ctrl) / sqrtf((float)s->lg_count);
    for (int i = 0; i < s->lg_count; i++)
        lg_start(&s->lg[i], (float)s->lg_freq[i], amplitude, 400, cycles, (float)PERIOD);
    s->lg_state = LG_RUNNING;
}

static float loop_gain_signal(shim_t *s)
{
    float sum = 0;
    if (s->lg_state == LG_WAITING) start_loop_gain(s);
    if (s->lg_state == LG_RUNNING)
        for (int i = 0; i < s->lg_count; i++) sum += lg_inject(&s->lg[i]);
    return sum;
}

/* Records one cycle, then reports one result per cycle once all have finished. */
static void record_loop_gain(shim_t *s)
{
    if (s->lg_state == LG_RUNNING) {
        for (int i = 0; i < s->lg_count; i++)
            if (lg_record(&s->lg[i], s->drive.duty_ctrl, s->drive.duty)) s->lg_state = LG_DONE;
    } else if (s->lg_state == LG_DONE && s->lg_reported < s->lg_count) {
        s->lg_last = lg_result(&s->lg[s->lg_reported++]);
    }
}

/* The link between two parallel channels, through the primary controller. */
static void run_sharing(shim_t *s)
{
    shim_t *one = s, *two = s->other;
    if (!two) return;
    if (two->ch.state == CH_FAULT && s->ch.state != CH_FAULT) ch_enable(&s->ch, false);
    /* the first channel runs the trim for both */
    if (s->first_out || one->ch.state != CH_ON || two->ch.state != CH_ON || one->n_sum < SHARE_CYCLES) return;
    float v1, v2, v = (float)one->v_request;
    float i1 = (float)(one->sum_i / one->n_sum), i2 = (float)(two->sum_i / two->n_sum);
    bool overload = i1 > 0.97f * one->ch.i_limit && i2 > 0.97f * two->ch.i_limit;
    share_step(&one->share, i1, i2, v, (float)(one->sum_vout / one->n_sum), overload, &v1, &v2);
    one->trim = v1 - v;
    two->trim = v2 - v;
    one->setting_waits = two->setting_waits = true;
    one->sum_i = one->sum_vout = two->sum_i = two->sum_vout = 0;
    one->n_sum = two->n_sum = 0;
}

static void run_primary(shim_t *s, double vout, double now)
{
    run_sharing(s);
    trip_update(&s->trip_threshold, (float)s->v_request, (float)vout);
    s->dac_wanted[DAC_THR] = s->threshold_stopped ? 0 : dac_code(s->trip_threshold.v_now, DAC_THR_FS);
    if (s->setting_waits && now >= s->pass_on_at) {
        float v = (float)s->v_request, available = budget_current(&s->budget, v, 1e3f);
        ch_set(&s->ch, v + (float)s->trim, fminf((float)s->i_request, available), available);
        fb_limits(&s->fb, available + (float)SINK_A, (float)fmax(VIN_LOWEST * s->vin_nominal, VIN_LOWEST_V));
        s->setting_waits = false;
    }
    if (s->on_waits && !s->setting_waits) {
        ch_enable(&s->ch, true);
        s->on_waits = false;
    }
}

static void run_channel(shim_t *s, double vmid, double vout, double iout, double now)
{
    s->sum_i += iout;
    s->sum_vout += vout;
    s->n_sum++;
    if (s->cycles++ % CH_CYCLES) return;
    run_primary(s, vout, now);
    if (s->frozen) return;
    ch_meas_t m = { (float)s->vin, (float)vmid, (float)vout, (float)iout, s->trip, s->vin_seen };
    s->vin_seen = false;
    bool was_running = s->ch_out.gate_enable;
    s->ch_out = ch_step(&s->ch, &m);
    if (s->force_v > 0) {
        s->ch_out.gate_enable = true;
        s->ch_out.bleed = false;
        s->ch_out.dac_v = (float)s->force_v;
        s->ch_out.vmid_set = (float)fmin(s->force_v + HEADROOM, s->mid_set + MID_SLEW * PERIOD * CH_CYCLES);
    }
    s->dac_wanted[DAC_V] = dac_code(s->ch_out.dac_v, DAC_V_FS);
    s->dac_wanted[DAC_I] = dac_code(s->ch_out.dac_i, DAC_I_FS);
    s->mid_target = s->ch_out.vmid_set;
    if (s->ch_out.gate_enable && !was_running) {
        s->mid_set = fmin(vmid, s->mid_target);
        fb_reset(&s->fb, (float)vmid);
    }
    s->mid_step = fmax(s->mid_target - s->mid_set, 0) / CH_CYCLES;
}

static void control(shim_t *s, double now)
{
    while (s->next_cmd < s->n_cmd && s->cmd[s->next_cmd].when <= now)
        run_command(s, s->cmd[s->next_cmd++].text, now);

    double vin = adc(s, VSW, VSW_FS) * VSW_TO_VIN;
    bool fresh = s->gate_on_s >= VIN_VALID_ON && vin > VIN_PLAUSIBLE;
    if (fresh) { s->vin = vin; s->vin_seen = true; }
    double vmid = mid_volts(s), vout = adc(s, VOUT, VOUT_FS);
    double iout = adc(s, IMON, IMON_FS) / IMON_OHM_GAIN;

    if (s->channel_mode) {
        iout = fmax(iout - SINK_A, 0);
        run_channel(s, vmid, vout, iout, now);
    }
    double error = s->mid_target - s->mid_set;
    s->mid_set = error > s->mid_step ? s->mid_set + s->mid_step : s->mid_target;

    fb_meas_t m = { (float)s->vin, (float)vmid, (float)iout, fresh };
    if (s->frozen) { /* the timer repeats the last pulse */ }
    else if (s->channel_mode && !s->ch_out.gate_enable) s->drive = (fb_out_t){ 0 };
    else s->drive = fb_step(&s->fb, &m, (float)s->mid_set, loop_gain_signal(s));
    record_loop_gain(s);

    fprintf(s->log, "%.9g,%.5g,%.5g,%.5g,%.5g,%.6g,%.6g,%d,%.6g,%.6g,%.6g,%.6g,%.6g,%.6g,%.6g\n", now, s->vin, vmid, vout, iout,
            s->drive.duty, s->drive.duty_ctrl, s->ch_out.state, s->lg_last.freq_hz, s->lg_last.gain, s->lg_last.phase_deg,
            s->mid_set, s->ch_out.dac_v, s->ch_out.dac_i, s->trip_threshold.v_now);
}

/* ---- timer ---- */

static double on_timer_grid(double t) { return round(t / TIMER_STEP) * TIMER_STEP; }

static void add_event(shim_t *s, double when, event_t what)
{
    int i = s->n_ev++;
    for (; i > 0 && s->ev[i - 1].when > when; i--) s->ev[i] = s->ev[i - 1];
    s->ev[i].when = when;
    s->ev[i].what = what;
}

static void start_frame(shim_t *s, double start)
{
    double gate = start + LEAD, on = on_timer_grid(s->drive.duty * PERIOD), sr = on_timer_grid(s->drive.sr_on_s);
    s->frame = start;
    s->gate_on_s = on;
    /* the last cycle's rectifier turn-off may still be pending */
    s->n_ev -= s->next_ev;
    memmove(s->ev, s->ev + s->next_ev, (size_t)s->n_ev * sizeof s->ev[0]);
    s->next_ev = 0;
    add_event(s, start, EV_STROBE_ON);
    double sample = on >= VIN_VALID_ON ? gate + on - SAMPLE_BEFORE_OFF : start + QUIET_SAMPLE;
    add_event(s, sample, EV_SAMPLE);
    for (int i = 1; i <= N_CH; i++) add_event(s, sample + i * CONVERT, EV_CONVERTED);
    if (on > 0) {
        add_event(s, gate, EV_GATE_ON);
        add_event(s, gate + on, EV_GATE_OFF);
        if (sr > 2 * DEAD) {
            add_event(s, gate + on + DEAD, EV_SR_ON);
            add_event(s, gate + on + DEAD + sr, EV_SR_OFF);
        }
    }
    add_event(s, gate + COMPUTE, EV_COMPUTE);
    add_event(s, start + PERIOD, EV_FRAME);
}

/* Puts the next changed DAC code on the bus and schedules its latch pulse. */
static void update_dac(shim_t *s, double now)
{
    for (unsigned i = 0; i < N_DAC; i++) {
        if (s->dac_wanted[i] == s->dac_code[i]) continue;
        s->dac_code[i] = s->dac_wanted[i];
        s->dac_channel = i;
        for (unsigned bit = 0; bit < 16; bit++) set_output(s, DAC_BIT0 + bit, s->dac_code[i] >> bit & 1);
        add_event(s, now + LATCH_AFTER, EV_LATCH_ON);
        add_event(s, now + LATCH_AFTER + LATCH_LENGTH, EV_LATCH_OFF);
        return;
    }
}

static void compute(shim_t *s, double now)
{
    control(s, now);
    if (!s->channel_mode) { set_output(s, BLEED, mid_volts(s) > s->mid_set + 0.5); return; }
    set_output(s, BLEED, s->ch_out.bleed);
    set_output(s, SENSE_SEL, s->other != NULL);
    set_output(s, ENABLE, s->ch_out.gate_enable);
    set_output(s, TRIP_RESET, s->ch_out.trip_reset);
    update_dac(s, now);
}

static void run_event(shim_t *s, event_t what, double now)
{
    switch (what) {
    case EV_STROBE_ON: set_output(s, STROBE, true); break;
    case EV_SAMPLE: set_output(s, STROBE, false); select_channel(s, 0); break;
    case EV_CONVERTED:
        s->result[s->channel] = s->code;
        if (s->channel + 1 < N_CH) select_channel(s, s->channel + 1);
        break;
    case EV_GATE_ON: set_output(s, GATE, true); break;
    case EV_GATE_OFF: set_output(s, GATE, false); break;
    case EV_SR_ON: set_output(s, SR, true); break;
    case EV_SR_OFF: set_output(s, SR, false); break;
    case EV_COMPUTE: compute(s, now); break;
    case EV_LATCH_ON: set_output(s, LATCH0 + s->dac_channel, true); break;
    case EV_LATCH_OFF: set_output(s, LATCH0 + s->dac_channel, false); break;
    case EV_FRAME: start_frame(s, s->frame + PERIOD); break;
    }
}

/* Runs events up to info->vtime. ngspice needs vtime to be the time of any
 * output change, so stop after the first event and let it call again. Events
 * within one timer step go together: ngspice loses the first of two output
 * changes that it receives separately for the same moment. */
static void on_step(struct co_info *info)
{
    world_t *w = info->handle;
    double now = INFINITY;
    for (int i = 0; i < w->n; i++) now = fmin(now, w->ctl[i].ev[w->ctl[i].next_ev].when);
    if (now > info->vtime) return;
    info->vtime = now;
    for (int i = 0; i < w->n; i++) {
        shim_t *s = &w->ctl[i];
        while (s->ev[s->next_ev].when < now + 1.1 * TIMER_STEP) {
            event_t what = s->ev[s->next_ev++].what;
            run_event(s, what, now);
        }
    }
}

static void on_exit_sim(struct co_info *info)
{
    world_t *w = info->handle;
    for (int i = 0; i < w->n; i++) fclose(w->ctl[i].log);
    free(w);
}

static void set_up_controller(shim_t *s, struct co_info *info, int channel)
{
    s->info = info;
    s->mid_fs = VMID_FS;
    s->mid_step = MID_SLEW * PERIOD;
    s->budget = (budget_t){ .housekeeping_w = HOUSEKEEPING_W, .headroom_v = (float)HEADROOM, .min_load_a = (float)SINK_A };
    ch_init(&s->ch, (float)HEADROOM, (float)(CH_CYCLES * PERIOD));
    const fb_cfg_t cfg = {
        .lp_h = 20e-6f, .n_sp = (float)N_SP, .c_f = 312e-6f, .esr_ohm = 0.01f, .r_sec_ohm = 0.25f, .t_s = (float)PERIOD,
        .duty_max = 0.85f, .t_on_min_s = 100e-9f, .v_lsb = (float)(VMID_FS / 4096),
    };
    fb_init(&s->fb, &cfg);
    fb_reset(&s->fb, 0);
    for (unsigned i = 0; i < info->sim_argc; i++) {
        const char *arg = info->sim_argv[i];
        if (!strncmp(arg, "vin0=", 5)) s->vin = s->vin_nominal = atof(arg + 5);
        else if (!strncmp(arg, "mid0=", 5)) s->mid_target = s->mid_set = atof(arg + 5);
        else if (!strncmp(arg, "mid_lo=", 7)) s->mid_lo = atof(arg + 7);
        else if (!strncmp(arg, "mid_fs=", 7)) s->mid_fs = atof(arg + 7);
        else if (!strncmp(arg, "source_w=", 9)) s->budget.source_w = (float)atof(arg + 9);
        else if (!strcmp(arg, "channel")) s->channel_mode = true;
        else add_command(s, arg, channel);
    }
    s->budget.efficiency = s->vin < 8 ? 0.82f : 0.87f;
    s->log = fopen(channel == 1 ? "shim.csv" : "shim2.csv", "w");
    fprintf(s->log, "t,vin,vmid,vout,iout,duty,duty_ctrl,state,lg_freq,lg_gain,lg_phase,mid_set,dac_v,dac_i,thr\n");
    /* the second channel switches half a period later, which also halves the input ripple */
    start_frame(s, 1e-6 + (channel - 1) * PERIOD / 2);
}

void Cosim_setup(struct co_info *info)
{
    world_t *w = calloc(1, sizeof *w);
    w->n = 1;
    for (unsigned i = 0; i < info->sim_argc; i++)
        if (!strcmp(info->sim_argv[i], "share")) w->n = 2;
    for (int i = 0; i < w->n; i++) set_up_controller(&w->ctl[i], info, i + 1);
    const unsigned outputs = w->ctl[0].channel_mode ? N_OUT : N_OUT_MID;
    if (w->n == 2) {
        w->ctl[1].first_out = outputs;
        w->ctl[0].other = &w->ctl[1];
        w->ctl[1].other = &w->ctl[0];
    }
    info->handle = w;
    info->in_count = (unsigned)w->n * N_IN;
    info->out_count = (unsigned)w->n * outputs;
    info->inout_count = 0;
    info->step = on_step;
    info->in_fn = on_input;
    info->cleanup = on_exit_sim;
    info->method = Normal;
}
