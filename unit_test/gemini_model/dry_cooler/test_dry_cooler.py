"""Unit tests for DryCooler model.

Reference values use a small liquid stream (0.01 m3/s) at default fluid
properties (water, rho=1000 kg/m3, cw=4181 J/(kg.K)).
"""

import unittest

from gemini_model.dry_cooler.dry_cooler import DryCooler

FLOW_RATE = 0.01  # m3/s


class TestDryCooler(unittest.TestCase):
    """Test cases for DryCooler model."""

    def test_idle_with_zero_reject_passes_flow_through_unchanged(self):
        """Q_reject=0: stream passes through with no temperature change."""
        dry_cooler = DryCooler()
        u = {"flow_rate": FLOW_RATE, "temperature_in": 20.0, "Q_reject": 0.0}
        dry_cooler.calculate_output(u)
        y = dry_cooler.get_output()

        self.assertAlmostEqual(y["temperature_out"], 20.0)
        self.assertAlmostEqual(y["flow_rate"], FLOW_RATE)
        self.assertAlmostEqual(y["power_th"], 0.0)

    def test_rejecting_heat_cools_the_stream(self):
        """A positive Q_reject cools the stream by Q/(rho*flow*cw)."""
        dry_cooler = DryCooler()
        u = {"flow_rate": FLOW_RATE, "temperature_in": 20.0, "Q_reject": 1000.0}
        dry_cooler.calculate_output(u)
        y = dry_cooler.get_output()

        capacity_rate = 1000.0 * FLOW_RATE * 4181.0
        expected_drop = 1000.0 / capacity_rate
        self.assertAlmostEqual(y["temperature_out"], 20.0 - expected_drop)
        self.assertAlmostEqual(y["power_th"], 1000.0)

    def test_zero_flow_rejects_nothing(self):
        """No flow: temperature passes through unchanged and power_th reports 0."""
        dry_cooler = DryCooler()
        u = {"flow_rate": 0.0, "temperature_in": 20.0, "Q_reject": 1000.0}
        dry_cooler.calculate_output(u)
        y = dry_cooler.get_output()

        self.assertAlmostEqual(y["temperature_out"], 20.0)
        self.assertAlmostEqual(y["power_th"], 0.0)

    def test_custom_fluid_properties_are_applied(self):
        """A custom fluid_density/specific_heat changes the computed capacity rate."""
        dry_cooler = DryCooler()
        dry_cooler.update_parameters({"fluid_density": 1050.0, "specific_heat": 4200.0})
        u = {"flow_rate": FLOW_RATE, "temperature_in": 20.0, "Q_reject": 1000.0}
        dry_cooler.calculate_output(u)
        y = dry_cooler.get_output()

        capacity_rate = 1050.0 * FLOW_RATE * 4200.0
        expected_drop = 1000.0 / capacity_rate
        self.assertAlmostEqual(y["temperature_out"], 20.0 - expected_drop)


if __name__ == "__main__":
    unittest.main()
