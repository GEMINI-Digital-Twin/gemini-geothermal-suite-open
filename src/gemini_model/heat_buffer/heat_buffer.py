"""Well-mixed thermal buffer (storage tank) model with two physical streams.

Unlike :class:`gemini_model.heat_storage.heat_storage.HeatStorage` (a
side-branch/dead-end energy accumulator, charged by a single incoming
flow relative to a fixed return temperature), this model represents an
in-line buffer tank with two distinct streams crossing its boundary each
step, both of which directly mix with the tank's contents:

- **Hot inlet** (e.g. from a heat pump/boiler): a flow ``hot_flow_rate``
  [m3/s] entering at temperature ``temperature_in`` [degC].
- **Cold outlet/return** (e.g. to/from a network or household): a flow
  leaving the tank at the current buffer temperature and returning at
  the ``cold_temperature`` parameter. The flow can be given either as
  ``cold_mass_flow_rate`` [kg/s] (the model's original native unit, kept
  for backward compatibility with existing projects and to stay
  consistent with :class:`gemini_model.bhe_geoloop.bhe_geoloop.BHEGeoloop`,
  whose own native/boundary-input flow unit is also [kg/s]) or, when
  wiring this port live from a component whose own native unit is
  volumetric (e.g. ``heat_consumer``'s ``flow_rate``/``Splitter``'s
  ``output_i``), as the optional ``cold_flow_rate_in`` [m3/s], which --
  if present -- takes precedence and is converted internally via
  ``fluid_density``. Likewise, the return temperature defaults to the
  fixed ``cold_temperature`` parameter but can be overridden per step
  with the optional ``cold_temperature_in`` [degC] input, so the return
  leg can be wired live from a real upstream component (e.g. a
  downstream consumer's own return/outlet temperature) instead of being
  an independently prescribed constant.

Modelling both sides as physical stream mixing (rather than treating the
hot inlet as an abstract power injection) makes the tank temperature
update a convex combination of the previous temperature, the hot inlet
temperature, the cold return temperature and the ambient temperature --
so the buffer temperature is mathematically guaranteed to stay within
the range spanned by those temperatures (in particular, it can never
exceed ``temperature_in``).
"""

from gemini_model.model_abstract import DynamicModel


class HeatBuffer(DynamicModel):
    """Well-mixed, two-stream thermal buffer tank model.

    Input (``u``) keys
    -------------------
    hot_flow_rate : float
        Hot-side inlet volumetric flow rate [m3/s].
    temperature_in : float
        Hot-side inlet temperature [degC].
    cold_mass_flow_rate : float
        Cold-side outlet/return mass flow rate [kg/s] -- this model's
        original native cold-side unit (see module docstring for why
        [kg/s] rather than [m3/s]). Required unless ``cold_flow_rate_in``
        is given instead.
    cold_flow_rate_in : float, optional
        Cold-side outlet/return volumetric flow rate [m3/s]. If present,
        takes precedence over ``cold_mass_flow_rate`` (converted
        internally via ``fluid_density``) -- lets this port be wired
        live from a component whose own native flow unit is volumetric.
    cold_temperature_in : float, optional
        Cold-side return temperature [degC]. If present, overrides the
        fixed ``cold_temperature`` parameter for this step -- lets the
        return leg be wired live from an upstream component's own
        return/outlet temperature instead of an independently
        prescribed constant.

    Output (``y``) keys
    --------------------
    temperature : float
        Current (well-mixed) buffer temperature [degC].
    heat_in : float
        Thermal power transferred from the hot inlet stream into the
        buffer [W].
    heat_out : float
        Thermal power transferred from the buffer into the cold-side
        outlet stream [W].
    temperature_out : float
        Cold-side outlet temperature (== ``cold_temperature_in`` if
        given, else the fixed ``cold_temperature`` parameter) [degC],
        provided so this component's output can be wired straight into
        a downstream return-side branch.
    mass_flow_rate : float
        Cold-side outlet mass flow rate (== ``cold_mass_flow_rate``)
        [kg/s], passed straight through for traceability/debugging.
    flow_rate : float
        Cold-side outlet volumetric flow rate [m3/s] (==
        ``cold_mass_flow_rate / fluid_density``), provided alongside
        ``temperature_out`` so this component's output can be wired
        straight into a downstream volumetric-flow input (e.g.
        ``heat_consumer``'s own ``flow_rate`` input).
    """

    DEFAULT_FLUID_DENSITY = 1000.0  # kg/m3
    DEFAULT_SPECIFIC_HEAT = 4181.0  # J/(kg.K)
    DEFAULT_TIMESTEP = 3600.0  # s
    DEFAULT_TANK_MASS = 10000.0  # kg
    DEFAULT_UA = 0.0  # W/K
    DEFAULT_INITIAL_TEMPERATURE = 45.0  # degC
    DEFAULT_COLD_TEMPERATURE = 20.0  # degC
    DEFAULT_AMBIENT_TEMPERATURE = 20.0  # degC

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
            ``fluid_density`` (kg/m3, default 1000.0), ``specific_heat``
            (J/(kg.K), default 4181.0), ``timestep`` (s, default 3600.0,
            the simulation time step used to integrate the buffer
            temperature), ``tank_mass`` (kg, default 10000.0, the
            tank's thermal mass), ``UA`` (W/K, default 0.0, the heat-loss
            coefficient to ambient), ``initial_temperature`` (degC,
            default 45.0, the buffer's temperature at ``t=0``),
            ``cold_temperature`` (degC, default 20.0, the fixed
            temperature the cold-side return stream enters at), and
            ``ambient_temperature`` (degC, default 20.0, used together
            with ``UA`` for heat loss).
        """
        for key, value in parameters.items():
            self.parameters[key] = value

    def initialize_state(self, x):
        """Generate an initial state based on user parameters."""
        x = x or {}
        initial_temperature = self.parameters.get(
            "initial_temperature", self.DEFAULT_INITIAL_TEMPERATURE
        )
        self.state["temperature"] = x.get("temperature", initial_temperature)
        self._set_empty_output()
        return self.state

    def set_initial_state(self):
        """Reset the buffer temperature to its initial value, e.g. to re-run cleanly."""
        self.initialize_state({})

    def update_state(self, u, x):
        """Advance the model state based on input ``u`` and state ``x``.

        Computes the resulting buffer temperature via :meth:`_evaluate`
        (using ``x``'s temperature as the previous-step value) and
        persists it as the new state/output. :meth:`calculate_output`
        computes the same thing without mutating ``x``/the stored state.
        """
        state = x if x is not None else self.state
        if not state or "temperature" not in state:
            state = self.initialize_state(state)

        output, new_state = self._evaluate(u, state)
        self.output = output
        self.state = new_state
        return new_state

    def calculate_output(self, u, x=None):
        """Calculate output of the model for the current time step.

        Computes the buffer's heat flows and resulting temperature
        implied by ``u`` and ``x``'s current temperature (without
        mutating ``x``/the stored state -- see :meth:`update_state`,
        which performs the equivalent computation and additionally
        persists the result as the new state) and stores the resulting
        output.
        """
        state = x if x is not None else self.state
        if not state or "temperature" not in state:
            state = self.initialize_state(state)

        output, _ = self._evaluate(u, state)
        self.output = output

    def _evaluate(self, u, state):
        """Compute the buffer's heat flows/temperature implied by ``u`` and ``state``.

        Pure w.r.t. ``state``: does not mutate it. Returns
        ``(output, new_state)`` where ``new_state`` is a new dict
        holding the resulting buffer temperature (not yet stored
        anywhere).

        Implicit (backward Euler) well-mixed tank with two streams and
        ambient heat loss::

            M*Cw*dT/dt = hot_mass_rate*Cw*(temperature_in - T)
                         - cold_mass_rate*Cw*(T - cold_temperature)
                         - UA*(T - ambient_temperature)
        """
        fluid_density = self.parameters.get("fluid_density", self.DEFAULT_FLUID_DENSITY)
        cw = self.parameters.get("specific_heat", self.DEFAULT_SPECIFIC_HEAT)
        timestep = self.parameters.get("timestep", self.DEFAULT_TIMESTEP)
        tank_mass = self.parameters.get("tank_mass", self.DEFAULT_TANK_MASS)
        ua = self.parameters.get("UA", self.DEFAULT_UA)
        cold_temperature = self.parameters.get("cold_temperature", self.DEFAULT_COLD_TEMPERATURE)
        ambient_temperature = self.parameters.get(
            "ambient_temperature", self.DEFAULT_AMBIENT_TEMPERATURE
        )

        hot_flow_rate = u["hot_flow_rate"]
        temperature_in = u["temperature_in"]
        if "cold_flow_rate_in" in u:
            cold_mass_rate = u["cold_flow_rate_in"] * fluid_density  # m3/s -> kg/s
        else:
            cold_mass_rate = u["cold_mass_flow_rate"]  # kg/s, already a mass rate
        cold_temperature = u.get("cold_temperature_in", cold_temperature)
        temperature_prev = state["temperature"]

        hot_mass_rate = fluid_density * hot_flow_rate  # kg/s

        c = (cw * tank_mass) / timestep
        temperature = (
            c * temperature_prev
            + hot_mass_rate * cw * temperature_in
            + cold_mass_rate * cw * cold_temperature
            + ua * ambient_temperature
        ) / (c + hot_mass_rate * cw + cold_mass_rate * cw + ua)

        heat_in = hot_mass_rate * cw * (temperature_in - temperature)  # W
        heat_out = cold_mass_rate * cw * (temperature - cold_temperature)  # W

        output = {
            "temperature": temperature,
            "heat_in": heat_in,
            "heat_out": heat_out,
            "temperature_out": cold_temperature,
            "mass_flow_rate": cold_mass_rate,
            "flow_rate": cold_mass_rate / fluid_density,
        }
        new_state = dict(state)
        new_state["temperature"] = temperature
        return output, new_state

    def get_output(self):
        """Get output of the model."""
        return self.output

    def _set_empty_output(self):
        """Reset output to zeroed placeholders (e.g. before the first valid input)."""
        temperature = self.state.get(
            "temperature", self.parameters.get("initial_temperature", self.DEFAULT_INITIAL_TEMPERATURE)
        )
        self.output = {
            "temperature": temperature,
            "heat_in": 0.0,
            "heat_out": 0.0,
            "temperature_out": self.parameters.get("cold_temperature", self.DEFAULT_COLD_TEMPERATURE),
            "flow_rate": 0.0,
        }
