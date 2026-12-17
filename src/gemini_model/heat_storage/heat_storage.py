"""Simple sensible thermal energy storage (buffer) model.

Tracks the stored thermal energy of a buffer vessel over time, charged
(or discharged) by the thermal power implied by an incoming flow and
temperature relative to a fixed ``return_temperature``. This is a
side-branch/dead-end consumer: it does not feed its charging flow
forward to a downstream component (matching how a buffer tank is
plumbed in parallel with the main network, not in series).
"""

from gemini_model.model_abstract import DynamicModel


class HeatStorage(DynamicModel):
    """Sensible thermal energy storage (buffer tank) model.

    Input (``u``) keys
    -------------------
    flow_rate : float
        Charging volumetric flow rate [m3/s].
    temperature_in : float
        Charging flow temperature [degC].

    Output (``y``) keys
    --------------------
    charging_power_th : float
        Thermal power used to charge (or, if negative, discharge) the
        storage [W].
    stored_energy : float
        Energy currently stored [J].
    state_of_charge : float
        Stored energy relative to ``maximum_energy``, clipped to [0, 1].
    """

    DEFAULT_FLUID_DENSITY = 1050.0  # kg/m3
    DEFAULT_SPECIFIC_HEAT = 4200.0  # J/(kg.K)
    DEFAULT_TIMESTEP = 3600.0  # s
    DEFAULT_MAXIMUM_ENERGY = 5e10  # J
    DEFAULT_RETURN_TEMPERATURE = 60.0  # degC

    def __init__(self):
        """Model initialization."""
        super().__init__()
        self.state = {}
        self._set_empty_output()

    def update_parameters(self, parameters):
        """Update model parameters.

        Parameters
        ----------
        parameters: dict
            Parameters dict as defined by the model. Recognized keys:
            ``fluid_density`` (kg/m3, default 1050.0), ``specific_heat``
            (J/(kg.K), default 4200.0), ``timestep`` (s, default 3600.0,
            the simulation time step used to integrate stored energy),
            ``maximum_energy`` (J, default 5e10), ``return_temperature``
            (degC, default 60.0, the reference temperature relative to
            which the charging power is computed).
        """
        for key, value in parameters.items():
            self.parameters[key] = value

    def initialize_state(self, x):
        """Generate an initial state based on user parameters."""
        x = x or {}
        self.state["stored_energy"] = x.get("stored_energy", 0.0)
        self._set_empty_output()
        return self.state

    def set_initial_state(self):
        """Reset stored energy to zero, e.g. to re-run the model from a clean state."""
        self.initialize_state({})

    def update_state(self, u, x):
        """Advance the model state based on input ``u`` and state ``x``.

        Computes the resulting stored energy via :meth:`_evaluate` (using
        ``x``'s stored energy as the starting point) and persists it as
        the new state/output. :meth:`calculate_output` computes the same
        thing without mutating ``x``/the stored state.
        """
        state = x if x is not None else self.state
        if not state or "stored_energy" not in state:
            state = self.initialize_state(state)

        output, new_state = self._evaluate(u, state)
        self.output = output
        self.state = new_state
        return new_state

    def calculate_output(self, u, x=None):
        """Calculate output of the model for the current time step.

        Computes the charging power and resulting stored energy implied
        by ``u`` and ``x``'s current stored energy (without mutating
        ``x``/the stored state -- see :meth:`update_state`, which
        performs the equivalent computation and additionally persists the
        result as the new state) and stores the resulting output.
        """
        state = x if x is not None else self.state
        if not state or "stored_energy" not in state:
            state = self.initialize_state(state)

        output, _ = self._evaluate(u, state)
        self.output = output

    def _evaluate(self, u, state):
        """Compute the charging power/stored energy implied by ``u`` and ``state``.

        Pure w.r.t. ``state``: does not mutate it. Returns
        ``(output, new_state)`` where ``new_state`` is a new dict holding
        the resulting stored energy (not yet stored anywhere).
        """
        fluid_density = self.parameters.get("fluid_density", self.DEFAULT_FLUID_DENSITY)
        cw = self.parameters.get("specific_heat", self.DEFAULT_SPECIFIC_HEAT)
        timestep = self.parameters.get("timestep", self.DEFAULT_TIMESTEP)
        maximum_energy = self.parameters.get("maximum_energy", self.DEFAULT_MAXIMUM_ENERGY)
        return_temperature = self.parameters.get("return_temperature", self.DEFAULT_RETURN_TEMPERATURE)

        flow_rate = u["flow_rate"]
        temperature_in = u["temperature_in"]

        mass_flow_rate = fluid_density * flow_rate  # kg/s
        charging_power_th = mass_flow_rate * cw * (temperature_in - return_temperature)  # W

        stored_energy = state["stored_energy"] + charging_power_th * timestep
        stored_energy = min(max(stored_energy, 0.0), maximum_energy)

        output = {
            "charging_power_th": charging_power_th,
            "stored_energy": stored_energy,
            "state_of_charge": stored_energy / maximum_energy if maximum_energy else 0.0,
        }
        new_state = dict(state)
        new_state["stored_energy"] = stored_energy
        return output, new_state

    def get_output(self):
        """Get output of the model."""
        return self.output

    def _set_empty_output(self):
        """Reset output to zeroed placeholders (e.g. before the first valid input)."""
        self.output = {
            "charging_power_th": 0.0,
            "stored_energy": self.state.get("stored_energy", 0.0),
            "state_of_charge": 0.0,
        }
