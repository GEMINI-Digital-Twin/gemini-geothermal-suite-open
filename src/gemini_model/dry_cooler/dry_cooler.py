"""Dry cooler (air-cooled heat rejection) model.

A simple safety-valve heat sink: rejects an externally-commanded heat
duty (``Q_reject``, e.g. from a ``BalanceController``'s ``Q_drycooler``
output when the boreholes' recharge capacity is exceeded) from a liquid
stream into ambient air, cooling the stream down accordingly. Unlike
``HeatExchanger``, the air side is not modeled explicitly (no air flow
or air-side temperature) -- ``Q_reject`` is taken as a given, not solved
for via an effectiveness-NTU calculation, which keeps this component a
lightweight terminal/dump node.
"""

from gemini_model.model_abstract import StaticModel


class DryCooler(StaticModel):
    """Rejects a commanded heat duty from a liquid stream to ambient air."""

    DEFAULT_FLUID_DENSITY = 1000.0  # kg/m3
    DEFAULT_SPECIFIC_HEAT = 4181.0  # J/(kg.K)
    _MIN_CAPACITY_RATE = 1e-9  # W/K, guards against division by zero

    def __init__(self):
        """Model initialization."""
        self.parameters = {}
        self.output = {}

    def update_parameters(self, parameters):
        """Update model parameters.

        Parameters
        ----------
        parameters: dict
            ``fluid_density`` (kg/m3, default 1000.0), ``specific_heat``
            (J/(kg.K), default 4181.0).
        """
        for key, value in parameters.items():
            self.parameters[key] = value

    def initialize_state(self, x):
        """Generate an initial state based on user parameters."""
        pass

    def update_state(self, u, x):
        """Update the state based on input u and state x."""
        pass

    def calculate_output(self, u, x=None):
        """Calculate output based on input u.

        ``u["flow_rate"]`` (m3/s) and ``u["temperature_in"]`` (degC) are
        the incoming stream; ``u["Q_reject"]`` (W) is the heat duty to
        remove (0 when the dry cooler is idle). ``temperature_out`` is
        solved from the stream's own capacity rate; ``flow_rate`` is
        echoed unchanged (no mass is added or removed).
        """
        flow_rate = u["flow_rate"]
        temperature_in = u["temperature_in"]
        q_reject = u["Q_reject"]

        fluid_density = self.parameters.get("fluid_density", self.DEFAULT_FLUID_DENSITY)
        cw = self.parameters.get("specific_heat", self.DEFAULT_SPECIFIC_HEAT)
        capacity_rate = fluid_density * flow_rate * cw  # W/K

        if capacity_rate < self._MIN_CAPACITY_RATE:
            # no (effective) flow: nothing can be rejected
            temperature_out = temperature_in
            q_reject = 0.0
        else:
            temperature_out = temperature_in - q_reject / capacity_rate

        self.output["flow_rate"] = flow_rate
        self.output["temperature_in"] = temperature_in
        self.output["temperature_out"] = temperature_out
        self.output["power_th"] = q_reject
        self.output["power_el"] = 0.0
        self.output["emission"] = 0.0

    def get_output(self):
        """Get output of the model."""
        return self.output
