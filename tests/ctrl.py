# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Builds the C control core and exposes it to Python tests."""
import ctypes as C
import functools

import sim as _sim


@functools.cache
def lib():
    path = _sim.compile_library("libctrl", sorted(_sim.CTRL.glob("*.c")), [_sim.CTRL])
    so = C.CDLL(str(path))
    so.budget_current.restype = C.c_float
    so.budget_current.argtypes = [C.POINTER(Budget), C.c_float, C.c_float]
    so.fb_init.argtypes = [C.c_void_p, C.POINTER(FbCfg)]
    so.fb_reset.argtypes = [C.c_void_p, C.c_float]
    so.fb_limits.argtypes = [C.c_void_p, C.c_float, C.c_float]
    so.fb_step.restype = FbOut
    so.fb_step.argtypes = [C.c_void_p, C.POINTER(FbMeas), C.c_float, C.c_float]
    so.lg_start.argtypes = [C.c_void_p, C.c_float, C.c_float, C.c_uint32, C.c_uint32, C.c_float]
    so.lg_inject.restype = C.c_float
    so.lg_inject.argtypes = [C.c_void_p]
    so.lg_record.restype = C.c_bool
    so.lg_record.argtypes = [C.c_void_p, C.c_float, C.c_float]
    so.lg_result.restype = LgPoint
    so.lg_result.argtypes = [C.c_void_p]
    so.ch_init.argtypes = [C.c_void_p, C.c_float, C.c_float]
    so.ch_set.argtypes = [C.c_void_p, C.c_float, C.c_float, C.c_float]
    so.ch_enable.argtypes = [C.c_void_p, C.c_bool]
    so.ch_clear_fault.argtypes = [C.c_void_p]
    so.ch_step.restype = ChOut
    so.ch_step.argtypes = [C.c_void_p, C.POINTER(ChMeas)]
    so.share_init.argtypes = [C.c_void_p]
    so.share_step.argtypes = [C.c_void_p, *[C.c_float] * 4, C.c_bool, *[C.POINTER(C.c_float)] * 2]
    so.trip_target.restype = so.trip_update.restype = so.trip_start.restype = C.c_float
    so.trip_allows.restype = C.c_bool
    so.trip_target.argtypes = so.trip_allows.argtypes = so.trip_start.argtypes = [C.POINTER(TripState), C.c_float]
    so.trip_update.argtypes = [C.POINTER(TripState), C.c_float, C.c_float]
    return so


def _floats(*names):
    return [(n, C.c_float) for n in names]


class Budget(C.Structure):
    _fields_ = _floats("source_w", "housekeeping_w", "efficiency", "headroom_v", "min_load_a")


class FbCfg(C.Structure):
    _fields_ = _floats("lp_h", "n_sp", "c_f", "esr_ohm", "r_sec_ohm", "t_s", "duty_max", "t_on_min_s", "v_lsb")


class FbMeas(C.Structure):
    _fields_ = [*_floats("vin", "vmid", "iload"), ("vin_fresh", C.c_bool)]


class FbOut(C.Structure):
    _fields_ = _floats("duty_ctrl", "duty", "sr_on_s")


class LgPoint(C.Structure):
    _fields_ = _floats("freq_hz", "gain", "phase_deg")


class TripState(C.Structure):
    _fields_ = [("fixed", C.c_bool), ("v_fixed", C.c_float), ("v_now", C.c_float)]


class Trip:
    def __init__(self, fixed=None):
        self.s = TripState(fixed is not None, fixed or 0, 0)

    def target(self, v_set):
        return lib().trip_target(C.byref(self.s), v_set)

    def allows(self, v_set):
        return lib().trip_allows(C.byref(self.s), v_set)

    def start(self, v_set):
        return lib().trip_start(C.byref(self.s), v_set)

    def update(self, v_set, v_out):
        return lib().trip_update(C.byref(self.s), v_set, v_out)


CH_OFF, CH_STARTING, CH_ON, CH_FAULT = range(4)


class ChMeas(C.Structure):
    _fields_ = [*_floats("vin", "vmid", "vout", "iout"), ("tripped", C.c_bool), ("vin_fresh", C.c_bool)]


class ChOut(C.Structure):
    _fields_ = [*_floats("vmid_set", "dac_v", "dac_i"), ("gate_enable", C.c_bool), ("bleed", C.c_bool),
                ("trip_reset", C.c_bool), ("state", C.c_int)]


class Channel:
    def __init__(self):
        self.s = state()
        lib().ch_init(self.s, 2.0, 50e-6)

    def set(self, v_set, i_limit, i_available):
        lib().ch_set(self.s, v_set, i_limit, i_available)

    def enable(self, on):
        lib().ch_enable(self.s, on)

    def clear_fault(self):
        lib().ch_clear_fault(self.s)

    def step(self, vin, vmid, vout, iout, tripped, vin_fresh=True):
        return lib().ch_step(self.s, C.byref(ChMeas(vin, vmid, vout, iout, tripped, vin_fresh)))


class Share:
    def __init__(self):
        self.s = state()
        lib().share_init(self.s)

    def step(self, i1, i2, v_set, v_terminal, overload=False):
        v1, v2 = C.c_float(), C.c_float()
        lib().share_step(self.s, i1, i2, v_set, v_terminal, overload, C.byref(v1), C.byref(v2))
        return v1.value, v2.value


def state():
    """Storage for any of the core's state structures."""
    return C.create_string_buffer(4096)


def budget_current(source_w, housekeeping_w, efficiency, headroom_v, v_set, i_request):
    b = Budget(source_w, housekeeping_w, efficiency, headroom_v, .008)
    return lib().budget_current(C.byref(b), v_set, i_request)


DEFAULT_FB = dict(lp_h=20e-6, n_sp=1.6667, c_f=312e-6, esr_ohm=0.01, r_sec_ohm=0.25, t_s=5e-6, duty_max=0.85, t_on_min_s=100e-9, v_lsb=40 / 4096)


class Flyback:
    def __init__(self, vmid, **cfg):
        self.s = state()
        c = FbCfg(**{**DEFAULT_FB, **cfg})
        lib().fb_init(self.s, C.byref(c))
        lib().fb_reset(self.s, vmid)

    def limits(self, i_max, vin_hold):
        lib().fb_limits(self.s, i_max, vin_hold)
        return self

    def step(self, vin, vmid, iload, vmid_set, inject=0.0, vin_fresh=True):
        return lib().fb_step(self.s, C.byref(FbMeas(vin, vmid, iload, vin_fresh)), vmid_set, inject)
