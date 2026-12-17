"""Unit tests for ValveController model."""

import unittest

from gemini_model.valve_controller.valve_controller import ValveController


class TestValveController(unittest.TestCase):
    """Test cases for ValveController model."""

    def test_defaults_to_extraction_when_cooling_below_heating_draw(self):
        """Q_lt > Q_cool: controller should (start and) stay in extraction mode."""
        controller = ValveController()
        u = {
            "heat_pump_thermal_production": 5000.0,
            "heat_pump_electrical_consumption": 1000.0,  # Q_lt = 4000 W
            "cooling_demand_power": -1500.0,  # Q_cool = 1500 W
        }
        controller.calculate_output(u)
        y = controller.get_output()

        self.assertAlmostEqual(y["Q_lt"], 4000.0)
        self.assertAlmostEqual(y["Q_cool"], 1500.0)
        self.assertEqual(y["mode"], "extraction")
        self.assertEqual(y["split_fractions"], [1.0, 0.0])

    def test_switches_to_regeneration_when_cooling_exceeds_heating_draw(self):
        """Q_cool > Q_lt: controller should switch to regeneration mode."""
        controller = ValveController()
        u = {
            "heat_pump_thermal_production": 3000.0,
            "heat_pump_electrical_consumption": 1000.0,  # Q_lt = 2000 W
            "cooling_demand_power": -6000.0,  # Q_cool = 6000 W
        }
        controller.calculate_output(u)
        y = controller.get_output()

        self.assertEqual(y["mode"], "regeneration")
        self.assertEqual(y["split_fractions"], [0.0, 1.0])

    def test_output_is_pre_populated_before_first_calculate_output_call(self):
        """A connection may read this component's output before it ever runs (cyclic graph)."""
        controller = ValveController()
        y = controller.get_output()

        self.assertEqual(y["mode"], "extraction")
        self.assertEqual(y["split_fractions"], [1.0, 0.0])

    def test_custom_initial_mode_is_reflected_in_pre_run_bootstrap_output(self):
        """update_parameters(initial_mode=...) before any run must update the bootstrap output too."""
        controller = ValveController()
        controller.update_parameters({"initial_mode": "regeneration"})
        y = controller.get_output()

        self.assertEqual(y["mode"], "regeneration")
        self.assertEqual(y["split_fractions"], [0.0, 1.0])

    def test_custom_initial_mode_is_honored_before_first_switch_condition(self):
        """initial_mode='regeneration' should be respected until a switch condition fires."""
        controller = ValveController()
        controller.update_parameters({"initial_mode": "regeneration"})
        u = {
            "heat_pump_thermal_production": 2000.0,
            "heat_pump_electrical_consumption": 500.0,  # Q_lt = 1500 W
            "cooling_demand_power": -1500.0,  # Q_cool = 1500 W, equal -> hold mode
        }
        controller.calculate_output(u)
        y = controller.get_output()

        self.assertEqual(y["mode"], "regeneration")
        self.assertEqual(y["split_fractions"], [0.0, 1.0])

    def test_mode_persists_across_steps_until_condition_crossed(self):
        """Mode should be sticky across repeated calls, not recomputed from scratch each step."""
        controller = ValveController()

        extraction_u = {
            "heat_pump_thermal_production": 5000.0,
            "heat_pump_electrical_consumption": 1000.0,  # Q_lt = 4000 W
            "cooling_demand_power": -1500.0,  # Q_cool = 1500 W
        }
        controller.calculate_output(extraction_u)
        self.assertEqual(controller.get_output()["mode"], "extraction")

        regeneration_u = {
            "heat_pump_thermal_production": 3000.0,
            "heat_pump_electrical_consumption": 1000.0,  # Q_lt = 2000 W
            "cooling_demand_power": -6000.0,  # Q_cool = 6000 W
        }
        controller.calculate_output(regeneration_u)
        self.assertEqual(controller.get_output()["mode"], "regeneration")

        # Switching back requires Q_lt > Q_cool again, not merely Q_lt == Q_cool.
        controller.calculate_output(
            {
                "heat_pump_thermal_production": 2000.0,
                "heat_pump_electrical_consumption": 0.0,  # Q_lt = 2000 W
                "cooling_demand_power": -2000.0,  # Q_cool = 2000 W, equal -> hold regeneration
            }
        )
        self.assertEqual(controller.get_output()["mode"], "regeneration")

        controller.calculate_output(extraction_u)
        self.assertEqual(controller.get_output()["mode"], "extraction")

    def test_hysteresis_band_prevents_switch_within_margin(self):
        """A small cooling surplus within the hysteresis band should not flip extraction mode."""
        controller = ValveController()
        controller.update_parameters({"hysteresis_band": 1000.0})
        u = {
            "heat_pump_thermal_production": 3000.0,
            "heat_pump_electrical_consumption": 1000.0,  # Q_lt = 2000 W
            "cooling_demand_power": -2500.0,  # Q_cool = 2500 W (exceeds Q_lt by only 500 W)
        }
        controller.calculate_output(u)
        y = controller.get_output()

        self.assertEqual(y["mode"], "extraction")
        self.assertEqual(y["split_fractions"], [1.0, 0.0])

    def test_hysteresis_band_still_allows_switch_once_margin_exceeded(self):
        """Once the opposing signal clears the hysteresis margin, the mode should switch."""
        controller = ValveController()
        controller.update_parameters({"hysteresis_band": 1000.0})
        u = {
            "heat_pump_thermal_production": 3000.0,
            "heat_pump_electrical_consumption": 1000.0,  # Q_lt = 2000 W
            "cooling_demand_power": -3500.0,  # Q_cool = 3500 W (exceeds Q_lt by 1500 W > band)
        }
        controller.calculate_output(u)
        y = controller.get_output()

        self.assertEqual(y["mode"], "regeneration")
        self.assertEqual(y["split_fractions"], [0.0, 1.0])


if __name__ == "__main__":
    unittest.main()
