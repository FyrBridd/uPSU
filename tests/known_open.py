# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""KnownOpen, shared by the tests that mark known open items (task 16)."""
import pytest


class KnownOpen(AssertionError):
    """A limit a known open item misses (task 16 report). Its xfail expects this and nothing else, so any other
    failure still fails, and the test passes, strictly unexpectedly, once the cause is removed."""


def keep(figure: float, recorded: float, tol: float, figures: str) -> None:
    """A known-open item's figure must stay as recorded, within tol (exact for a sum, a band for a simulation), so
    that its test fails if the item gets worse as well as if it is cured (review M1)."""
    assert figure == pytest.approx(recorded, abs=tol), f"{figures}: not the recorded {recorded:.6g}"
