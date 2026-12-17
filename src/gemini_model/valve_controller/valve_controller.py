"""Extraction/regeneration mode-switching valve controller.

Implements the supervisory discrete mode switch for a borehole-field
plant that can run in two mutually-exclusive modes:

- **extraction**: the boreholes net-supply the heat pump's required
  low-temperature draw (``Q_lt``); diverters route the heat pump's
  cold-side outlet flow to the borehole field.
- **regeneration**: the cooling branch produces more rejected heat than
  the heat pump currently needs (``Q_cool > Q_lt``); diverters instead
  route that surplus to the borehole field to recharge it.

Unlike :class:`~gemini_model.balance_controller.balance_controller.BalanceController`
(which derives a *continuous* flow-split fraction for a single
splitter feeding a cooling branch and a borehole branch
simultaneously), this controller derives a single *discrete* mode
signal intended to drive a set of diverting valves (``Splitter``
components run with ``[1, 0]``/``[0, 1]`` fractions, each sitting on a
single component's single in/out port -- see
``UiS_test3_v2.json``'s ``diverter_hp``/``diverter_bhe``/
``diverter_cool``) that must all switch together, since only one mode
can be physically active at a time.

A hysteresis band avoids chattering the mode every step when ``Q_lt``
and ``Q_cool`` are close to equal.
"""

from gemini_model.model_abstract import StaticModel

_EXTRACTION = "extraction"
_REGENERATION = "regeneration"


class ValveController(StaticModel):
    """Compares heat pump draw vs. cooling surplus and derives a mode-switch signal."""

    def __init__(self):
        """Model initialization."""
        self.parameters = {"hysteresis_band": 0.0, "initial_mode": _EXTRACTION}
        self._mode = None
        # Pre-populated (not empty) so a connection can safely read this
        # component's output before calculate_output has ever run -- e.g. a
        # diverter positioned earlier in a cyclic graph's connection list,
        # which (like every other component in such a loop) receives the
        # value as of the end of the previous step, with the very first
        # step bootstrapped from initial_mode here instead of raising KeyError.
        self.output = {
            "Q_lt": 0.0,
            "Q_cool": 0.0,
            "mode": self.parameters["initial_mode"],
            "split_fractions": [1.0, 0.0] if self.parameters["initial_mode"] == _EXTRACTION else [0.0, 1.0],
        }

    def update_parameters(self, parameters):
        """Update model parameters.

        Parameters
        ----------
        parameters: dict
            ``hysteresis_band`` (W, default 0.0): the opposing signal
            must exceed the current signal by more than this margin
            before the mode switches, so a single noisy/borderline
            hour cannot flip the mode back and forth. ``initial_mode``
            (``"extraction"`` or ``"regeneration"``, default
            ``"extraction"``): the mode assumed before the first
            :meth:`calculate_output` call.
        """
        for key, value in parameters.items():
            self.parameters[key] = value
        if self._mode is None and "initial_mode" in parameters:
            # calculate_output has not run yet, so the bootstrap output
            # (read by an early connection before this component's own
            # first calculate_output call) must reflect any overridden
            # initial_mode too, not just the __init__-time default.
            self.output["mode"] = parameters["initial_mode"]
            self.output["split_fractions"] = (
                [1.0, 0.0] if parameters["initial_mode"] == _EXTRACTION else [0.0, 1.0]
            )

    def initialize_state(self, x):
        """Generate an initial state based on user parameters."""
        pass

    def update_state(self, u, x):
        """Update the state based on input u and state x."""
        pass

    def calculate_output(self, u, x=None):
        """Calculate output based on input u.

        ``u["heat_pump_thermal_production"]`` (W) and
        ``u["heat_pump_electrical_consumption"]`` (W) are the heat
        pump's own ``Thermal_production``/``electrical_consumption``
        outputs; the heat pump's required cold-side draw follows from
        energy conservation, ``Q_lt = Thermal_production -
        electrical_consumption`` (clamped at 0). ``u["cooling_demand_power"]``
        (W) is the cooling consumer's own (signed) ``power_th`` output;
        its magnitude is used as ``Q_cool``.

        Mode-switch rule (with ``hysteresis_band`` applied so the
        comparison is not evaluated at a razor-thin margin):

        - currently ``"extraction"``, switches to ``"regeneration"``
          only once ``Q_cool > Q_lt + hysteresis_band``.
        - currently ``"regeneration"``, switches back to
          ``"extraction"`` only once ``Q_lt > Q_cool + hysteresis_band``.
        - otherwise the mode is held (including the case where the two
          signals are within the hysteresis band of each other).

        Produces ``"mode"`` (``"extraction"``/``"regeneration"``) and
        ``"split_fractions"`` (``[1.0, 0.0]`` for extraction, ``[0.0,
        1.0]`` for regeneration) -- the latter feeds directly into each
        diverting valve's ``Splitter.split_fractions`` input (a live,
        per-step override; see ``splitter.py``), so the same connection
        can be wired from this single controller output to every
        diverter that must switch in lockstep.
        """
        if self._mode is None:
            self._mode = self.parameters["initial_mode"]

        q_lt = max(u["heat_pump_thermal_production"] - u["heat_pump_electrical_consumption"], 0.0)
        q_cool = abs(u["cooling_demand_power"])
        band = self.parameters["hysteresis_band"]

        if self._mode == _EXTRACTION and q_cool > q_lt + band:
            self._mode = _REGENERATION
        elif self._mode == _REGENERATION and q_lt > q_cool + band:
            self._mode = _EXTRACTION

        self.output["Q_lt"] = q_lt
        self.output["Q_cool"] = q_cool
        self.output["mode"] = self._mode
        self.output["split_fractions"] = (
            [1.0, 0.0] if self._mode == _EXTRACTION else [0.0, 1.0]
        )

    def get_output(self):
        """Get output of the model."""
        return self.output
