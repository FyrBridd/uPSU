/* SPDX-FileCopyrightText: 2026 The μPSU contributors
 * SPDX-License-Identifier: GPL-3.0-or-later */
#include "flyback.h"

#include <math.h>

#define TWO_PI 6.2831853f
#define GAIN_UPDATE_CYCLES 20u
#define CROSSOVER_HZ 2000.0f
#define POLE_HZ 40000.0f
#define ZERO_Q 1.4f          /* damping of the zero pair that cancels the LC resonance */
#define I_MIN 0.008f         /* the linear stage always draws this */
#define I_CHARGE_MAX 4.0f    /* a faster rise is a step, not a ramp */
#define V_MIN 1.0f           /* keeps the gain formulas finite during start-up */
#define DEAD_TIME_S 50e-9f
#define POWER_MARGIN 1.1f    /* duty allowed beyond that for i_max */
#define LIMIT_LOSS 1.6f      /* the limit allows for this much more loss than the feed-forward: the primary side adds to it */
#define V_OVER 0.5f          /* no pulses while MID is this far above its target */
/* input hold: duty per volt, per volt per cycle, and per volt each cycle */
#define VIN_FILTER 0.5f
#define VIN_SLOW_FILTER 1e-4f  /* 50 ms */
#define VIN_HOLD 0.95f         /* of the slow average */
#define VIN_AGE_MAX 200u     /* cycles */
#define VIN_KP 0.12f
#define VIN_KD 2.0f
#define VIN_KI 0.0013f
#define SR_MARGIN 0.97f      /* rectifier turns off this far into its natural conduction time */

static float clamp(float x, float lo, float hi)
{
    return x < lo ? lo : x > hi ? hi : x;
}

void fb_init(fb_t *fb, const fb_cfg_t *cfg)
{
    *fb = (fb_t){ .cfg = *cfg, .i_max = INFINITY };
}

void fb_limits(fb_t *fb, float i_max, float vin_min)
{
    fb->i_max = i_max;
    fb->vin_min = vin_min;
}

void fb_reset(fb_t *fb, float vmid)
{
    fb->last_set = vmid;
    /* feed-forward supplies the operating point, so state starts at zero */
    fb->integral = fb->filt1 = fb->filt2 = 0.0f;
    fb->vin_filt = fb->vin_slow = fb->vin_cut = 0.0f;
    fb->vin_age = VIN_AGE_MAX + 1u; /* no reading yet */
    fb->continuous = false;
    fb->cycle = 0;
}

/* Conduction is continuous when k = 2*L2/(R*T) exceeds (1-D)^2. */
static float conduction_k(const fb_t *fb, float vmid, float iload)
{
    float l2 = fb->cfg.lp_h * fb->cfg.n_sp * fb->cfg.n_sp;
    return 2.0f * l2 * iload / (vmid * fb->cfg.t_s);
}

/* Duty in continuous conduction. The secondary current while the rectifier conducts
 * averages iload/(1-d), and its resistance takes that much from the target. One
 * evaluation of d without the loss is accurate enough to find the current. */
static float duty_ccm(float r_ohm, float vs, float target, float iload)
{
    const float lost = r_ohm * iload / (vs / (target + vs));
    const float v = target + lost;
    return v / (v + vs);
}

static void update_gains(fb_t *fb, float vs, float vmid, float iload)
{
    const float c = fb->cfg.c_f;
    const float l2 = fb->cfg.lp_h * fb->cfg.n_sp * fb->cfg.n_sp;
    const float d = vmid / (vmid + vs), off = 1.0f - d, r = vmid / iload;
    const float k = conduction_k(fb, vmid, iload);

    /* 10% hysteresis, so the mode does not chatter at the boundary */
    fb->continuous = k > off * off * (fb->continuous ? 0.9f : 1.1f);

    float wc = TWO_PI * CROSSOVER_HZ;
    if (fb->continuous) {
        float rhp_zero = off * off * r / (d * l2);
        if (wc > rhp_zero / 5.0f) wc = rhp_zero / 5.0f;
        float w0 = off / sqrtf(l2 * c);
        fb->ki = wc * off * off / vs;
        fb->kp = fb->ki / (ZERO_Q * w0);
        fb->kd = fb->ki / (w0 * w0);
    } else {
        /* one ADC step may move the duty by at most half its value */
        float quiet = iload / (c * fb->cfg.v_lsb);
        if (wc > quiet) wc = quiet;
        float duty = sqrtf(k) * vmid / vs;
        fb->ki = wc * duty / vmid;
        fb->kp = fb->ki * r * c / 2.0f;
        fb->kd = 0.0f;
    }
}

/* Duty to take off so that VIN does not fall suddenly. How fast VIN falls shows how
 * far the demand exceeds the source, so acting on it keeps this loop stable. */
static float hold_vin(fb_t *fb, float vin, bool fresh)
{
    if (fresh) fb->vin_age = 0;
    else if (fb->vin_age <= VIN_AGE_MAX) fb->vin_age++;
    /* VIN can only be measured during a pulse, so an old reading must not go on
     * stopping them. Try again; if VIN really is low, the next pulse shows it. */
    if (!(fb->vin_min > 0.0f) || fb->vin_age > VIN_AGE_MAX) {
        fb->vin_filt = fb->vin_cut = 0.0f;
        return 0.0f;
    }
    if (!(fb->vin_filt > 0.0f)) fb->vin_filt = vin;
    if (!(fb->vin_slow > 0.0f)) fb->vin_slow = vin;
    const float change = VIN_FILTER * (vin - fb->vin_filt); /* V per cycle */
    fb->vin_filt += change;
    if (fresh) fb->vin_slow += VIN_SLOW_FILTER * (vin - fb->vin_slow);
    const float low = fmaxf(VIN_HOLD * fb->vin_slow, fb->vin_min) - fb->vin_filt;
    fb->vin_cut = clamp(fb->vin_cut + VIN_KI * low, 0.0f, fb->cfg.duty_max);
    return clamp(fb->vin_cut + VIN_KP * low - VIN_KD * change, 0.0f, fb->cfg.duty_max);
}

fb_out_t fb_step(fb_t *fb, const fb_meas_t *m, float vmid_set, float inject)
{
    const fb_out_t none = { 0.0f, 0.0f, 0.0f };
    const float t_s = fb->cfg.t_s, duty_max = fb->cfg.duty_max;
    const float vs = m->vin * fb->cfg.n_sp;
    if (!(vs > 0.0f) || !isfinite(vs + m->vmid + m->iload + vmid_set + inject)) return none;

    const float target = fmaxf(vmid_set, V_MIN);
    /* while MID ramps up, its capacitor takes more current than a light load */
    float charge = fb->cfg.c_f * (vmid_set - fb->last_set) / t_s;
    if (!(charge > 0.0f && charge < I_CHARGE_MAX)) charge = 0.0f;
    fb->last_set = vmid_set;
    const float iload = fmaxf(m->iload, I_MIN) + charge;
    if (fb->cycle++ % GAIN_UPDATE_CYCLES == 0) update_gains(fb, vs, target, iload);

    /* feed-forward uses the target, not measured MID, which would add a loop */
    const float d_ccm = duty_ccm(fb->cfg.r_sec_ohm, vs, target, iload);
    const float d_dcm = sqrtf(conduction_k(fb, target, iload)) * target / vs;
    const float feed = fminf(d_ccm, d_dcm);
    /* without a current limit, only duty_max limits the duty; a margin around the
     * feed-forward would let the proportional term hold the integral for good */
    const float d_most = isfinite(fb->i_max)
        ? fminf(duty_ccm(LIMIT_LOSS * fb->cfg.r_sec_ohm, vs, target, fb->i_max), sqrtf(conduction_k(fb, target, fb->i_max)) * target / vs)
        : duty_max / POWER_MARGIN;
    const float cut = hold_vin(fb, m->vin, m->vin_fresh);

    const float wp = TWO_PI * POLE_HZ, a = wp * t_s / (1.0f + wp * t_s);
    const float error = vmid_set - m->vmid;
    fb->filt1 += a * (error - fb->filt1);
    fb->filt2 += a * (fb->filt1 - fb->filt2);

    if (error < -V_OVER) return none; /* wait for MID to fall, without winding up */

    const float shaped = fb->kp * fb->filt2 + fb->kd * wp * (fb->filt1 - fb->filt2);
    const float wanted = feed + fb->integral + shaped;
    const float most = fminf(duty_max, POWER_MARGIN * d_most + fmaxf(fb->integral, 0.0f));
    /* hold the integral while the duty is limited and the error pushes further */
    const bool at_top = (wanted >= most || cut > 0.0f) && fb->filt2 > 0.0f;
    if (!at_top && !(wanted <= 0.0f && fb->filt2 < 0.0f))
        fb->integral = clamp(fb->integral + fb->ki * t_s * fb->filt2, -feed, duty_max - feed);

    fb_out_t out;
    out.duty_ctrl = clamp(fminf(feed + fb->integral + shaped, most) - cut, 0.0f, duty_max);
    out.duty = clamp(out.duty_ctrl + inject, 0.0f, duty_max);
    if (out.duty * t_s < fb->cfg.t_on_min_s) out.duty = 0.0f;

    const float on = out.duty * t_s;
    const float until_zero = on * vs / fmaxf(m->vmid, 0.1f) * SR_MARGIN;
    out.sr_on_s = out.duty > 0.0f ? clamp(until_zero, 0.0f, t_s - on - 2.0f * DEAD_TIME_S) : 0.0f;
    return out;
}
