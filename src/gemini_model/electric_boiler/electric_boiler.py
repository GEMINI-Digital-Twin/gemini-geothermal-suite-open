"""Electric boiler model.

Estimates the heat output and electrical consumption of a resistive
electric boiler, driven by a ``firing_rate`` (0-1 fraction of its rated
thermal ``capacity``). If the water flow is shared with other consumers,
the allocation between them should be handled by a ``Splitter``
component, the same way as for the gas-fired ``Boiler``/``CHP`` models.
"""

from gemini_model.model_abstract import StaticModel


class ElectricBoiler(StaticModel):
    """Electric boiler heat output and electrical consumption model."""

    DEFAULT_CAPACITY = 5e5  # W, rated thermal output at firing_rate = 1
    DEFAULT_EFFICIENCY = 0.98  # -, thermal output / electrical input
    DEFAULT_FLUID_DENSITY = 1050.0  # kg/m3
    DEFAULT_SPECIFIC_HEAT = 4200.0  # J/(kg.K)
    _MIN_MASS_FLOW = 1e-9  # kg/s, guards against division by zero

    def __init__(self):
        """Model initialization."""
        self.parameters = {}
        self.output = {}

    def update_parameters(self, parameters):
        """Update model parameters.

        Parameters
        ----------
        parameters: dict
            Parameters dict as defined by the model. Recognized keys:
            ``capacity`` (W, rated thermal output at firing_rate=1,
            default 5e5), ``efficiency`` (-, default 0.98),
            ``fluid_density`` (kg/m3, default 1050.0), ``specific_heat``
            (J/(kg.K), default 4200.0).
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

        ``u["firing_rate"]`` (0-1) sets the fraction of the rated
        ``capacity`` delivered as thermal power. ``u["water_flow_rate"]``
        is the water-side flow through this boiler; if it is shared with
        other consumers, use a ``Splitter`` component to allocate it
        before feeding it into this model. ``water_flow_rate`` is echoed
        back as an output so it can be passed on, in series, to a
        downstream component on the same water flow path.
        """
        temperature_in = u["temperature_in"]
        water_flow_rate = u["water_flow_rate"]
        firing_rate = u["firing_rate"]

        capacity = self.parameters.get("capacity", self.DEFAULT_CAPACITY)
        efficiency = self.parameters.get("efficiency", self.DEFAULT_EFFICIENCY)
        fluid_density = self.parameters.get("fluid_density", self.DEFAULT_FLUID_DENSITY)
        cw = self.parameters.get("specific_heat", self.DEFAULT_SPECIFIC_HEAT)

        power_th = firing_rate * capacity
        power_el = power_th / efficiency

        mass_flow_water = fluid_density * water_flow_rate  # kg/s
        if mass_flow_water < self._MIN_MASS_FLOW:
            temperature_out = temperature_in
        else:
            temperature_out = temperature_in + power_th / (cw * mass_flow_water)

        self.output["temperature_in"] = temperature_in
        self.output["temperature_out"] = temperature_out
        self.output["water_flow_rate"] = water_flow_rate
        self.output["power_el"] = power_el
        self.output["power_th"] = power_th
        self.output["emission"] = 0.0

    def get_output(self):
        """Get output of the model."""
        return self.output
