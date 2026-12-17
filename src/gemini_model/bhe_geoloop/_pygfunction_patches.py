"""Low-flow stability patch for the third-party ``pygfunction`` library.

``pygfunction.pipes.fluid_friction_factor_circular_pipe`` computes the
Reynolds number ``Re`` from the circulated flow rate and, for ``Re < 2300``
(laminar regime), evaluates the Darcy friction factor as ``64.0 / Re``. When
the flow rate is exactly (or extremely close to) zero -- which legitimately
happens in this project's regeneration-mode hydraulic topology, where a
diverter can route near-zero flow into the borehole loop for part of a
simulation -- ``Re`` itself is ~0, so this divides by zero. The resulting
``inf``/``nan`` then propagates into ``geoloop``'s own pipe solver
(``geoloop.geoloopcore.CustomPipe``), producing ``RuntimeWarning: overflow
encountered in multiply`` / ``invalid value encountered in matmul`` and
``NaN`` outputs for the remainder of the run.

``pygfunction`` already smooths the laminar/turbulent *transition* (linear
interpolation over 2300 < Re < 4000, see ``pipes.py``), but has no guard for
Re approaching 0 within the laminar branch itself. This module patches just
that one function in-place (monkeypatch, since ``pygfunction`` is a
third-party dependency we do not vendor or fork) by flooring ``Re`` at a
small positive value before the division -- mirroring the same ``Re = max(Re,
1.0)`` convention already used elsewhere for an analogous low-Re guard (see
Pollux-digital-twin/pollux-model's ``HeatPumpWellModel.Nu_from_f_RE``, a
different borehole model with the same underlying issue). Physically, a
near-zero flow is still deep laminar flow, so flooring ``Re`` simply keeps
the friction factor at its large-but-finite laminar ceiling (``fDarcy =
64.0`` at the floor) instead of blowing up to infinity.

Call :func:`apply` once, before any ``bhe_geoloop``/``geoloop`` simulation
runs (``bhe_geoloop.py`` does this automatically at import time).
"""

import numpy as np

_RE_FLOOR = 1.0
_PATCHED = False


def _guarded_fluid_friction_factor_circular_pipe(
    m_flow_pipe, r_in, mu_f, rho_f, epsilon, tol=1.0e-6
):
    """Drop-in replacement for ``pygfunction.pipes.fluid_friction_factor_circular_pipe``.

    Identical to the original, except ``Re`` is floored at ``_RE_FLOOR``
    before the laminar-branch division, so near-zero (or exactly zero) flow
    rates no longer divide by zero.
    """
    D = 2.0 * r_in
    E = epsilon / D
    V_flow = np.abs(m_flow_pipe) / rho_f
    A_cs = np.pi * r_in**2
    V = V_flow / A_cs
    Re = rho_f * V * D / mu_f
    Re = max(Re, _RE_FLOOR)

    if Re < 2.3e3:
        fDarcy = 64.0 / Re
    else:
        fDarcy = 0.02
        df = 1.0e99
        while abs(df / fDarcy) > tol:
            one_over_sqrt_f = -2.0 * np.log10(
                E / 3.7 + 2.51 / (Re * np.sqrt(fDarcy))
            )
            fDarcy_new = 1.0 / one_over_sqrt_f**2
            df = fDarcy_new - fDarcy
            fDarcy = fDarcy_new

    return fDarcy


def apply():
    """Monkeypatch ``pygfunction.pipes.fluid_friction_factor_circular_pipe``.

    Idempotent -- safe to call multiple times (e.g. from multiple import
    sites); only patches once.
    """
    global _PATCHED
    if _PATCHED:
        return
    import pygfunction.pipes as _pipes

    _pipes.fluid_friction_factor_circular_pipe = (
        _guarded_fluid_friction_factor_circular_pipe
    )
    _PATCHED = True
