"""Borehole heat exchanger (BHE) geoloop subsurface model.

Wraps the external ``geoloop`` simulation package to model a (deep or
shallow) borehole heat exchanger loop. The model accumulates the input
history over time (required by the underlying solver) and returns the
resulting fluid and borehole-wall temperatures, extracted heat and pump
power for the current time step.
"""

from pathlib import Path

import numpy as np

from geoloop.bin.SingleRunSim import SingleRun, optimize_forkeys
from geoloop.configuration import LithologyConfig, SingleRunConfig, load_nested_config
from geoloop.lithology.process_lithology import ProcessLithologyToThermalConductivity

from gemini_model.bhe_geoloop import _pygfunction_patches
from gemini_model.model_abstract import DynamicModel

# Guard against the near-zero-flow divide-by-zero in pygfunction's Darcy
# friction factor (see _pygfunction_patches.py) before any geoloop/pygfunction
# pipe solve ever runs.
_pygfunction_patches.apply()


class BHEGeoloop(DynamicModel):
    """Borehole heat exchanger geoloop model.

    Input (``u``) keys
    -------------------
    mass_flow_rate : float
        Circulation mass flow rate [kg/s] -- this model's native unit.
        Required unless ``volumetric_flow_rate_in`` is given instead.
    volumetric_flow_rate_in : float, optional
        Circulation volumetric flow rate [m3/s]. If present, takes
        precedence over ``mass_flow_rate`` (converted internally via the
        ``fluid_density`` parameter) -- lets this port be wired live
        from an upstream component whose own native flow unit is
        volumetric (e.g. a ``splitter``/``heatpump``) without a separate
        unit-converter component.
    inlet_temperature : float, optional
        Fluid inlet temperature [degC]. Required when the configured
        ``run_type`` is ``"TIN"``; otherwise an optional override of the
        configured default inlet temperature.
    heat_load / heat_demand : float, optional
        Requested heat load [W]. Required when the configured
        ``run_type`` is ``"POWER"``.

    Output (``y``) keys
    --------------------
    outlet_temperature, heat_extracted, pump_power [W] (circulation pump
    power, taken straight from the underlying ``geoloop`` package's
    ``qloop`` result -- which that package documents as being in Watts,
    the same convention used elsewhere in gemini for electrical/thermal
    powers; e.g. pollux-model's own reference runs instead report this
    divided by 1000 under a "[kW]"-suffixed column name), inlet_temperature,
    mass_flow_rate, volumetric_flow_rate (mass_flow_rate / fluid_density
    parameter, m3/s -- for connecting to downstream components that need
    a volumetric flow rate), mean_borehole_wall_temperature,
    fluid_temperature_depth(_axis), borehole_wall_temperature_depth(_axis)
    """

    def __init__(self):
        """Model initialization."""
        super().__init__()
        self.state = {}
        self._isample = -1
        self._single_run = None
        self._config = None

        script_dir = Path(__file__).parent

        # TODO: Do not use hard-coded path for json file. Instead, use a default config and allow user to pass in a config file path.
        self.parameters["json_file_path"] = str(script_dir / "input_files" / "bhe_config.json")
        self._load_json_parameters(self.parameters["json_file_path"])
        # Used only to derive "volumetric_flow_rate" (m3/s) from
        # "mass_flow_rate" (kg/s, this model's native unit) for
        # downstream components (e.g. a heatpump) that need a
        # volumetric source-side flow rate -- not read by the geoloop
        # solver itself.
        self.parameters.setdefault("fluid_density", 1000)
        self._set_empty_output()

    def update_parameters(self, parameters):
        """Update model parameters before building the geoloop config.

        Parameters
        ----------
        parameters: dict
            Parameters dict as defined by the model. Nested dict values
            (e.g. ``litho_k_param``) are merged rather than replaced.
        """
        for key, value in parameters.items():
            if isinstance(value, dict) and isinstance(self.parameters.get(key), dict):
                self.parameters[key].update(value)
            else:
                self.parameters[key] = value

    def initialize_state(self, x):
        """Generate an initial state based on user parameters.

        Builds the geoloop configuration/solver and resets the
        accumulated input/output history.
        """
        x = x or {}
        self.state["step_index"] = x.get("step_index", 0)
        self.state["mass_flow_rate_hist"] = []
        self.state["inlet_temperature_hist"] = []
        self.state["heat_load_hist"] = []
        self.state["outlet_temperature_hist"] = []
        self.state["heat_extracted_hist"] = []
        self.state["pump_power_hist"] = []
        self._set_empty_output()
        self._build_single_run()
        return self.state

    def set_initial_state(self):
        """Reset accumulated history, e.g. to re-run the model from a clean state."""
        self.initialize_state({})

    def update_state(self, u, x):
        """Advance the model state based on input ``u`` and state ``x``.

        Computes the extended history (``x``'s history plus the current
        step's input) and the resulting output via :meth:`_evaluate`,
        stores both as the new current state/output, and returns the new
        state. This is the only method that persists the new, advanced
        history -- :meth:`calculate_output` computes the same thing
        without mutating ``x``, so that (as with any other
        ``DynamicModel``) a timestep's output can be read before its
        state is advanced.
        """
        state = x if x is not None else self.state
        if not state or "mass_flow_rate_hist" not in state:
            state = self.initialize_state(state)

        output, new_state = self._evaluate(u, state)
        if output is None:
            self._set_empty_output()
            return state

        self.output = output
        self.state = new_state
        return new_state

    def calculate_output(self, u, x=None):
        """Calculate output of the model for the current time step.

        Evaluates the geoloop simulation over ``x``'s accumulated history
        plus the current input ``u`` (without mutating ``x``/the stored
        state -- see :meth:`update_state`, which performs the equivalent
        computation and additionally persists the result as the new
        state) and stores the resulting output.
        """
        state = x if x is not None else self.state
        if not state or "mass_flow_rate_hist" not in state:
            state = self.initialize_state(state)

        output, _ = self._evaluate(u, state)
        self.output = output if output is not None else dict(self._empty_output())

    def _evaluate(self, u, state):
        """Run the geoloop simulation over ``state``'s history plus input ``u``.

        Pure w.r.t. ``state``: builds extended history lists (copies of
        ``state``'s lists with the current step appended) without
        mutating ``state`` itself, runs the geoloop simulation over them,
        and returns ``(output, new_state)`` where ``new_state`` is a new
        dict holding the extended history (not yet stored anywhere).
        Returns ``(None, state)`` if required inputs are missing.
        """
        config = self._config
        run_type = config.run_type

        if "volumetric_flow_rate_in" in u:
            mass_flow_value = u["volumetric_flow_rate_in"] * self.parameters.get("fluid_density", 1000)
        else:
            mass_flow_value = u.get("mass_flow_rate")
        if mass_flow_value is None:
            return None, state

        if run_type == "TIN":
            inlet_temp_value = u.get("inlet_temperature")
            if inlet_temp_value is None:
                return None, state
            heat_load_value = float(config.Q)
        elif run_type == "POWER":
            heat_load_input = u.get("heat_load", u.get("heat_demand"))
            if heat_load_input is None:
                return None, state
            heat_load_value = float(heat_load_input)
            inlet_temp_value = float(u.get("inlet_temperature", config.Tin))
        else:
            raise ValueError(f"Unsupported geoloop run_type: {run_type}")

        mass_flow_rate_hist = [*state["mass_flow_rate_hist"], float(mass_flow_value)]
        inlet_temperature_hist = [*state["inlet_temperature_hist"], float(inlet_temp_value)]
        heat_load_hist = [*state["heat_load_hist"], float(heat_load_value)]

        history_count = len(mass_flow_rate_hist)

        single_run = SingleRun.from_config(config)
        sim_params = single_run.sim_params
        sim_params.Nt = history_count
        # geoloop expects simulation time in seconds.
        sim_params.time = sim_params.dt * np.arange(1, history_count + 1)
        sim_params.tmax = sim_params.time[-1]
        sim_params.m_flow = np.asarray(mass_flow_rate_hist, dtype=float)
        sim_params.Tin = np.asarray(inlet_temperature_hist, dtype=float)
        sim_params.Q = np.asarray(heat_load_hist, dtype=float)

        old_err = np.seterr()
        try:
            result = single_run.run(self._isample)
        finally:
            np.seterr(**old_err)

        if result is None:
            raise RuntimeError("Geoloop simulation returned no result")

        self._single_run = single_run

        output = {
            "outlet_temperature": float(result.T_fo[-1]),
            "heat_extracted": float(result.Q_b[-1]),
            "pump_power": float(result.qloop[-1]),
            "inlet_temperature": float(result.T_fi[-1]),
            "mass_flow_rate": float(result.flowrate[-1]),
            "volumetric_flow_rate": float(result.flowrate[-1]) / self.parameters["fluid_density"],
            "mean_borehole_wall_temperature": float(result.T_bave[-1]),
            "fluid_temperature_depth": np.asarray(result.T_f[-1], dtype=float),
            "fluid_temperature_depth_axis": np.asarray(result.z, dtype=float),
            "borehole_wall_temperature_depth": np.asarray(result.T_b[-1], dtype=float),
            "borehole_wall_temperature_depth_axis": np.asarray(result.zseg, dtype=float),
        }

        new_state = dict(state)
        new_state["mass_flow_rate_hist"] = mass_flow_rate_hist
        new_state["inlet_temperature_hist"] = inlet_temperature_hist
        new_state["heat_load_hist"] = heat_load_hist
        new_state["outlet_temperature_hist"] = [*state["outlet_temperature_hist"], output["outlet_temperature"]]
        new_state["heat_extracted_hist"] = [*state["heat_extracted_hist"], output["heat_extracted"]]
        new_state["pump_power_hist"] = [*state["pump_power_hist"], output["pump_power"]]
        new_state["step_index"] = state.get("step_index", 0) + 1

        return output, new_state

    def _build_single_run(self):
        """Build the geoloop configuration and solver from ``self.parameters``."""
        config = SingleRunConfig(**self.parameters)
        config.lithology_to_k = None

        if config.litho_k_param:
            config.litho_k_param["basecase"] = True
            lithology_to_k = ProcessLithologyToThermalConductivity.from_config(
                LithologyConfig(**config.litho_k_param)
            )
            lithology_to_k.create_multi_thermcon_profiles()
            config.lithology_to_k = lithology_to_k

        if config.dooptimize:
            config_dump = config.model_dump()
            _, config_new = optimize_forkeys(
                config_dump,
                config.copcrit,
                config.optimize_keys,
                config.optimize_keys_bounds,
                self._isample,
            )
            config = SingleRunConfig(**config_new)

        self._config = config
        self._single_run = SingleRun.from_config(config)

    def _load_json_parameters(self, json_file_path):
        """Load JSON config and flatten optional nested config files."""
        keysneeded = []
        keysoptional = [
            "litho_k_param",
            "loadprofile",
            "borefield",
            "flow_data",
            "variables_config",
        ]
        json_parameters = load_nested_config(json_file_path, keysneeded, keysoptional)
        for key, value in json_parameters.items():
            self.parameters[key] = value

    def _set_empty_output(self):
        """Reset output to NaN/empty placeholders (e.g. before the first valid input)."""
        self.output = self._empty_output()

    def _empty_output(self):
        """Build NaN/empty output placeholders (e.g. before the first valid input)."""
        return {
            "outlet_temperature": np.nan,
            "heat_extracted": np.nan,
            "pump_power": np.nan,
            "inlet_temperature": np.nan,
            "mass_flow_rate": np.nan,
            "volumetric_flow_rate": np.nan,
            "mean_borehole_wall_temperature": np.nan,
            "fluid_temperature_depth": np.array([]),
            "fluid_temperature_depth_axis": np.array([]),
            "borehole_wall_temperature_depth": np.array([]),
            "borehole_wall_temperature_depth_axis": np.array([]),
        }
