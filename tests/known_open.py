# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""KnownOpen, shared by the tests that mark known open items (task 16)."""


class KnownOpen(AssertionError):
    """A limit a known open item misses (task 16 report). Its xfail expects this and nothing else, so any other
    failure still fails, and the test passes, strictly unexpectedly, once the cause is removed."""
