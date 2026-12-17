"""Unit tests for the HeatpumpBasic model."""

import unittest

from gemini_model.heatpump.heatpump_basic import HeatpumpBasic


class TestHeatpumpBasic(unittest.TestCase):
    """Test cases for the Carnot-efficiency based HeatpumpBasic model."""

    def _create_carnot_model(self):
        heatpump = HeatpumpBasic()
        heatpump.update_parameters(
            {
                "mode": "carnot",
                "eta_carnot": 0.5,
                "eta_lorenz": 0.5,
                "COP_0": 4.0,
                "Cp_h": 4181,  # J/kg.K
                "Cp_s": 4181,  # J/kg.K
                "rho_h": 1000,  # kg/m3
                "rho_s": 1000,  # kg/m3
                "Th_out_target": 80,  # °C
                "Ts_in_minimum": 5,  # °C
            }
        )
        return heatpump

    def _create_lorenz_model(self):
        heatpump = HeatpumpBasic()
        heatpump.update_parameters(
            {
                "mode": "lorenz",
                "eta_carnot": 0.5,
                "eta_lorenz": 0.5,
                "COP_0": 4.0,
                "Cp_h": 4181,  # J/kg.K
                "Cp_s": 4181,  # J/kg.K
                "rho_h": 1000,  # kg/m3
                "rho_s": 1000,  # kg/m3
                "Th_out_target": 80,  # °C
                "Ts_in_minimum": 5,  # °C
            }
        )
        return heatpump

    def test_calculate_output_carnot_mode(self):
        """Test HeatpumpBasic output calculation in Carnot mode."""
        heatpump = self._create_carnot_model()
        u = {
            "Th_in": 30,  # °C
            "Ts_in": 40,  # °C
            "hot_flow_rate": 10.0 / 3600.0,  # m3/s
            "source_flow_rate": 20.0 / 3600.0,  # m3/s
        }

        heatpump.calculate_output(u, None)
        output = heatpump.get_output()

        self.assertAlmostEqual(output["COP"], 4.4144, delta=1e-3)
        self.assertAlmostEqual(output["Th_out"], 80.0, delta=1e-3)
        self.assertAlmostEqual(output["Ts_out"], 20.6633, delta=1e-3)
        self.assertAlmostEqual(output["Thermal_production"], 580694.44, delta=0.1)
        self.assertAlmostEqual(output["electrical_consumption"], 131546.03, delta=0.1)

    def test_calculate_output_lorenz_mode(self):
        """Test HeatpumpBasic output calculation in Lorenz mode."""
        heatpump = self._create_lorenz_model()
        u = {
            "Th_in": 30,  # °C
            "Ts_in": 40,  # °C
            "hot_flow_rate": 10.0 / 3600.0,  # m3/s
            "source_flow_rate": 20.0 / 3600.0,  # m3/s
        }

        heatpump.calculate_output(u, None)
        output = heatpump.get_output()

        self.assertAlmostEqual(output["COP"], 6.5310, delta=1e-3)
        self.assertAlmostEqual(output["Th_out"], 80.0, delta=1e-3)
        self.assertAlmostEqual(output["Ts_out"], 18.8279, delta=1e-3)
        self.assertAlmostEqual(output["Thermal_production"], 580694.44, delta=0.1)
        self.assertAlmostEqual(output["electrical_consumption"], 88913.32, delta=0.1)

    def test_flow_and_pressure_passthrough(self):
        """Test that flow rates and pressures are echoed back as outputs."""
        heatpump = self._create_carnot_model()
        u = {
            "Th_in": 30,  # °C
            "Ts_in": 40,  # °C
            "hot_flow_rate": 10.0 / 3600.0,  # m3/s
            "source_flow_rate": 20.0 / 3600.0,  # m3/s
            "hot_pressure_in": 5.0,  # bar
            "source_pressure_in": 3.0,  # bar
        }

        heatpump.calculate_output(u, None)
        output = heatpump.get_output()

        self.assertAlmostEqual(output["hot_flow_rate"], 10.0 / 3600.0)
        self.assertAlmostEqual(output["hot_flow_rate_m3h"], 10.0)
        self.assertAlmostEqual(output["source_flow_rate"], 20.0 / 3600.0)
        self.assertAlmostEqual(output["source_flow_rate_m3h"], 20.0)
        self.assertAlmostEqual(output["hot_pressure_in"], 5.0)
        self.assertAlmostEqual(output["hot_pressure_out"], 5.0)
        self.assertAlmostEqual(output["source_pressure_in"], 3.0)
        self.assertAlmostEqual(output["source_pressure_out"], 3.0)
        self.assertAlmostEqual(output["power_th"], output["Thermal_production"])
        self.assertAlmostEqual(output["power_el"], output["electrical_consumption"])

    def test_cold_flow_only_mode_carnot_round_trip(self):
        """cold_flow_only (Carnot) should reproduce the prescribed_flows result.

        Using the `cold_diff` observed from `test_calculate_output_carnot_mode`
        (Ts_in=40 -> Ts_out=20.6633, so cold_diff=19.3367), the cold-flow-only
        mode should derive the same COP/Ts_out/thermal production/hot flow
        rate as the original prescribed-flows calculation, without needing
        `hot_flow_rate` as an input.
        """
        heatpump = self._create_carnot_model()
        heatpump.update_parameters(
            {"flow_mode": "cold_flow_only", "cold_diff": 40.0 - 20.6633}
        )
        u = {
            "Th_in": 30,  # °C
            "Ts_in": 40,  # °C
            "source_flow_rate": 20.0 / 3600.0,  # m3/s
        }

        heatpump.calculate_output(u, None)
        output = heatpump.get_output()

        self.assertAlmostEqual(output["COP"], 4.4144, delta=1e-3)
        self.assertAlmostEqual(output["Th_out"], 80.0, delta=1e-3)
        self.assertAlmostEqual(output["Ts_out"], 20.6633, delta=1e-3)
        self.assertAlmostEqual(output["Thermal_production"], 580694.44, delta=0.5)
        self.assertAlmostEqual(output["electrical_consumption"], 131546.03, delta=0.5)
        self.assertAlmostEqual(output["hot_flow_rate_m3h"], 10.0, delta=1e-2)
        self.assertAlmostEqual(
            output["power_th"] / output["power_el"], output["COP"], delta=1e-3
        )

    def test_cold_flow_only_mode_lorenz_round_trip(self):
        """cold_flow_only (Lorenz) should reproduce the prescribed_flows result.

        Same idea as the Carnot round-trip test, using the cold_diff implied
        by `test_calculate_output_lorenz_mode` (Ts_in=40 -> Ts_out=18.8279).
        """
        heatpump = self._create_lorenz_model()
        heatpump.update_parameters(
            {"flow_mode": "cold_flow_only", "cold_diff": 40.0 - 18.8279}
        )
        u = {
            "Th_in": 30,  # °C
            "Ts_in": 40,  # °C
            "source_flow_rate": 20.0 / 3600.0,  # m3/s
        }

        heatpump.calculate_output(u, None)
        output = heatpump.get_output()

        self.assertAlmostEqual(output["COP"], 6.5310, delta=1e-3)
        self.assertAlmostEqual(output["Th_out"], 80.0, delta=1e-3)
        self.assertAlmostEqual(output["Ts_out"], 18.8279, delta=1e-3)
        self.assertAlmostEqual(output["Thermal_production"], 580694.44, delta=1.0)
        self.assertAlmostEqual(output["electrical_consumption"], 88913.32, delta=1.0)
        self.assertAlmostEqual(output["hot_flow_rate_m3h"], 10.0, delta=1e-2)

    def test_cold_flow_only_mode_invalid_th_out(self):
        """Th_out_target below Th_in must raise ValueError (non-physical)."""
        heatpump = self._create_carnot_model()
        heatpump.update_parameters(
            {"flow_mode": "cold_flow_only", "cold_diff": 5.0, "Th_out_target": 20.0}
        )
        u = {
            "Th_in": 30,  # °C, above Th_out_target -> invalid
            "Ts_in": 40,  # °C
            "source_flow_rate": 20.0 / 3600.0,  # m3/s
        }

        with self.assertRaises(ValueError):
            heatpump.calculate_output(u, None)

    def test_cold_flow_only_mode_invalid_cop(self):
        """A Th_out/Ts_in gap that drives the Carnot COP <= 1 must raise ValueError.

        COP = eta_carnot * Th_out / (Th_out - Ts_in): as (Th_out - Ts_in)
        grows large relative to Th_out, COP tends toward eta_carnot. With
        eta_carnot=0.5 and a very large temperature gap, COP drops below 1.
        """
        heatpump = self._create_carnot_model()
        heatpump.update_parameters(
            {
                "flow_mode": "cold_flow_only",
                "cold_diff": 5.0,
                "Th_out_target": 1000.0,
            }
        )
        u = {
            "Th_in": -250,  # °C
            "Ts_in": -200,  # °C
            "source_flow_rate": 20.0 / 3600.0,  # m3/s
        }

        with self.assertRaises(ValueError):
            heatpump.calculate_output(u, None)


if __name__ == "__main__":
    unittest.main()
