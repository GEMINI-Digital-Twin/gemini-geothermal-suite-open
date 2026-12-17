"""Heat consumer (network demand) model.

Represents a simple end-of-network heat consumer (e.g. a building or
district heating substation): it extracts thermal power from the
incoming flow, cooling it down from ``temperature_in`` to a fixed
``return_temperature``, and reports the resulting delivered thermal
power. This is typically the last component in a network chain, used
as the plant's main KPI point (delivered heat), the counterpart of a
``Boiler``/``CHP``/``ElectricBoiler`` (which add heat) or a
``HeatStorage`` (which stores it).
"""

from gemini_model.model_abstract import StaticModel


class HeatConsumer(StaticModel):
    """End-of-network heat consumer (demand) model."""

    DEFAULT_FLUID_DENSITY = 1000.0  # kg/m3
    DEFAULT_SPECIFIC_HEAT = 4181.0  # J/(kg.K)
    DEFAULT_RETURN_TEMPERATURE = 60.0  # degC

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
            ``fluid_density`` (kg/m3, default 1000.0), ``specific_heat``
            (J/(kg.K), default 4181.0), ``return_temperature`` (degC,
            default 60.0, the fixed temperature the consumer cools the
            network flow down to).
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

        ``u["temperature_in"]`` and ``u["flow_rate"]`` are the delivered
        network flow's temperature and volumetric flow rate. The
        consumer cools the flow down to the fixed ``return_temperature``
        parameter; the resulting thermal power is reported as
        ``power_th``. ``flow_rate`` and ``temperature_out`` (=
        ``return_temperature``) are provided so this component's output
        can be wired straight into a return-side network branch (e.g.
        back towards an injector well), the same way as
        ``Boiler``/``CHP``.
        """
        temperature_in = u["temperature_in"]
        flow_rate = u["flow_rate"]

        fluid_density = self.parameters.get("fluid_density", self.DEFAULT_FLUID_DENSITY)
        cw = self.parameters.get("specific_heat", self.DEFAULT_SPECIFIC_HEAT)
        return_temperature = self.parameters.get("return_temperature", self.DEFAULT_RETURN_TEMPERATURE)

        mass_flow_rate = fluid_density * flow_rate  # kg/s
        power_th = mass_flow_rate * cw * (temperature_in - return_temperature)  # W

        self.output["temperature_in"] = temperature_in
        self.output["temperature_out"] = return_temperature
        self.output["flow_rate"] = flow_rate
        self.output["power_th"] = power_th

    def get_output(self):
        """Get output of the model."""
        return self.output
