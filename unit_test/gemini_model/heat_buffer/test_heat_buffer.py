"""Unit tests for HeatBuffer model.

Reference values computed directly from the implicit (backward Euler)
well-mixed two-stream tank energy balance::

    M*Cw*dT/dt = hot_mass_rate*Cw*(temperature_in - T)
                 - cold_mass_rate*Cw*(T - cold_temperature)
                 - UA*(T - ambient_temperature)

with ``tank_mass=10000 kg``, ``specific_heat=4181 J/(kg.K)``,
``timestep=3600 s``, ``fluid_density=1000 kg/m3``, ``UA=0`` (no ambient
loss), a previous buffer temperature of 45 degC, a hot inlet of 0.1 kg/s
at 60 degC, and a cold-side outlet/return of 0.08 kg/s at a fixed
``cold_temperature=20`` degC.
"""

import unittest

from gemini_model.heat_buffer.heat_buffer import HeatBuffer

FLUID_DENSITY = 1000.0  # kg/m3
HOT_MASS_RATE = 0.1  # kg/s
COLD_MASS_RATE = 0.08  # kg/s

HEAT_BUFFER_PARAMS = {
    "fluid_density": FLUID_DENSITY,
    "specific_heat": 4181.0,
    "timestep": 3600.0,
    "tank_mass": 10000.0,
    "UA": 0.0,
    "cold_temperature": 20.0,
    "ambient_temperature": 20.0,
}

HEAT_BUFFER_INPUT = {
    "hot_flow_rate": HOT_MASS_RATE / FLUID_DENSITY,  # m3/s
    "temperature_in": 60.0,  # degC
    "cold_mass_flow_rate": COLD_MASS_RATE,  # kg/s
}

PREVIOUS_TEMPERATURE = 45.0  # degC

EXPECTED_TEMPERATURE = 44.830954169797145  # degC
EXPECTED_HEAT_IN = 6342.178061607814  # W
EXPECTED_HEAT_OUT = 8305.457550713749  # W


class TestHeatBuffer(unittest.TestCase):
    """Test cases for HeatBuffer model."""

    def setUp(self):
        """Initialize the configuration and initial parameters."""
        self.buffer = HeatBuffer()
        self.buffer.update_parameters(dict(HEAT_BUFFER_PARAMS))

    def test_heat_buffer_calculation(self):
        """Test buffer temperature, heat_in, and heat_out against the hand-derived reference."""
        state = {"temperature": PREVIOUS_TEMPERATURE}
        self.buffer.calculate_output(dict(HEAT_BUFFER_INPUT), state)
        y = self.buffer.get_output()

        self.assertAlmostEqual(y["temperature"], EXPECTED_TEMPERATURE, delta=1e-9)
        self.assertAlmostEqual(y["heat_in"], EXPECTED_HEAT_IN, delta=1e-6)
        self.assertAlmostEqual(y["heat_out"], EXPECTED_HEAT_OUT, delta=1e-6)

    def test_pass_through_cold_side_outputs(self):
        """Test temperature_out/mass_flow_rate/flow_rate are provided for downstream wiring."""
        state = {"temperature": PREVIOUS_TEMPERATURE}
        self.buffer.calculate_output(dict(HEAT_BUFFER_INPUT), state)
        y = self.buffer.get_output()

        self.assertEqual(y["temperature_out"], HEAT_BUFFER_PARAMS["cold_temperature"])
        self.assertEqual(y["mass_flow_rate"], HEAT_BUFFER_INPUT["cold_mass_flow_rate"])
        self.assertAlmostEqual(
            y["flow_rate"], HEAT_BUFFER_INPUT["cold_mass_flow_rate"] / FLUID_DENSITY, delta=1e-12
        )

    def test_calculate_output_requires_required_inputs(self):
        """Test required HeatBuffer runtime inputs are validated."""
        with self.assertRaises(KeyError):
            self.buffer.calculate_output(
                {"hot_flow_rate": 0.0001, "temperature_in": 60.0},
                {"temperature": PREVIOUS_TEMPERATURE},
            )

    def test_temperature_stays_within_stream_bounds(self):
        """Test buffer temperature is a convex combination, so it never exceeds temperature_in."""
        state = {"temperature": PREVIOUS_TEMPERATURE}
        self.buffer.calculate_output(dict(HEAT_BUFFER_INPUT), state)
        y = self.buffer.get_output()

        lower = min(PREVIOUS_TEMPERATURE, HEAT_BUFFER_INPUT["temperature_in"],
                    HEAT_BUFFER_PARAMS["cold_temperature"])
        upper = max(PREVIOUS_TEMPERATURE, HEAT_BUFFER_INPUT["temperature_in"],
                    HEAT_BUFFER_PARAMS["cold_temperature"])
        self.assertTrue(lower <= y["temperature"] <= upper)

    def test_zero_flows_leave_temperature_unchanged(self):
        """Test the buffer temperature stays constant with no inlet/outlet flow (UA=0)."""
        u = dict(HEAT_BUFFER_INPUT)
        u["hot_flow_rate"] = 0.0
        u["cold_mass_flow_rate"] = 0.0
        state = {"temperature": PREVIOUS_TEMPERATURE}

        self.buffer.calculate_output(u, state)
        y = self.buffer.get_output()

        self.assertAlmostEqual(y["temperature"], PREVIOUS_TEMPERATURE, delta=1e-9)
        self.assertAlmostEqual(y["heat_in"], 0.0, delta=1e-9)
        self.assertAlmostEqual(y["heat_out"], 0.0, delta=1e-9)

    def test_update_state_persists_temperature_across_steps(self):
        """Test update_state advances and persists the buffer temperature as new state."""
        self.buffer.initialize_state({"temperature": PREVIOUS_TEMPERATURE})

        new_state = self.buffer.update_state(dict(HEAT_BUFFER_INPUT), self.buffer.state)
        self.assertAlmostEqual(new_state["temperature"], EXPECTED_TEMPERATURE, delta=1e-9)
        self.assertAlmostEqual(self.buffer.get_output()["temperature"], EXPECTED_TEMPERATURE, delta=1e-9)

        # A second step starts from the new (updated) temperature, not the original one.
        second_state = self.buffer.update_state(dict(HEAT_BUFFER_INPUT), new_state)
        self.assertNotAlmostEqual(second_state["temperature"], EXPECTED_TEMPERATURE, delta=1e-9)

    def test_cold_flow_rate_in_overrides_cold_mass_flow_rate(self):
        """Test the optional volumetric cold_flow_rate_in [m3/s] takes precedence."""
        u_mass = dict(HEAT_BUFFER_INPUT)
        state = {"temperature": PREVIOUS_TEMPERATURE}
        self.buffer.calculate_output(u_mass, dict(state))
        y_mass = self.buffer.get_output()

        u_volumetric = {
            "hot_flow_rate": HEAT_BUFFER_INPUT["hot_flow_rate"],
            "temperature_in": HEAT_BUFFER_INPUT["temperature_in"],
            # Stale/irrelevant mass flow rate, should be ignored since
            # cold_flow_rate_in is present.
            "cold_mass_flow_rate": 999.0,
            "cold_flow_rate_in": COLD_MASS_RATE / FLUID_DENSITY,
        }
        self.buffer.calculate_output(u_volumetric, dict(state))
        y_volumetric = self.buffer.get_output()

        self.assertAlmostEqual(y_volumetric["temperature"], y_mass["temperature"], delta=1e-9)
        self.assertAlmostEqual(y_volumetric["mass_flow_rate"], COLD_MASS_RATE, delta=1e-9)

    def test_cold_temperature_in_overrides_fixed_parameter(self):
        """Test the optional cold_temperature_in [degC] overrides the fixed cold_temperature."""
        u = dict(HEAT_BUFFER_INPUT)
        u["cold_temperature_in"] = 35.0
        state = {"temperature": PREVIOUS_TEMPERATURE}

        self.buffer.calculate_output(u, state)
        y = self.buffer.get_output()

        self.assertEqual(y["temperature_out"], 35.0)
        self.assertNotAlmostEqual(y["temperature"], EXPECTED_TEMPERATURE, delta=1e-9)

    def test_initialize_state_uses_default_initial_temperature(self):
        """Test initialize_state falls back to the initial_temperature parameter."""
        buffer = HeatBuffer()
        buffer.update_parameters({"initial_temperature": 50.0})
        state = buffer.initialize_state({})
        self.assertEqual(state["temperature"], 50.0)
        self.assertEqual(buffer.get_output()["temperature"], 50.0)
