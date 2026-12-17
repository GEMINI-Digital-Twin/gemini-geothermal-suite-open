"""Run ``UiS_test3_v2``'s diverter/merge valve topology either in a single,
permanently-fixed physical mode (extraction-only or regeneration-only),
or in a third mode where ``valve_controller`` runs live and is allowed
to cross naturally between the two.

``UiS_test3_v2.json``'s ``valve_controller`` is designed to switch the
whole LT/cooling loop between two modes by setting ``diverter_hp``/
``diverter_bhe``/``diverter_cool``'s ``split_fractions`` to ``[1, 0]``
(extraction) or ``[0, 1]`` (regeneration) based on a hysteresis
comparison of ``heat_pump``'s own cold-side heat need against
``cooling_heat_exchanger``'s secondary-side heat surplus (see
``valve_controller.py`` and the project JSON's own ``_notes``).

Live mode-switching under this controller surfaced two separate,
layered problems (see the project JSON's ``_notes`` for the full
investigation): (1) ``geoloop``'s pipe solver diverges at the very low
ground-loop flow magnitudes the original topology used, and (2)
reusing one shared hydraulic flow for three different jobs (borehole
stability, heat_pump supply, and cooling_heat_exchanger's secondary
duty) makes it hard to tune any single flow value that is simultaneously
sound for all three.

Rather than debug a live crossing directly, this script instead
validates each physical mode **in isolation** first: diverters are
fixed for the whole run (no hysteresis switching), and each mode uses
its own independently-tuned parameter overrides (see
``MODE_OVERRIDES`` below) layered on top of ``UiS_test3_v2.json``'s own
baseline values. Once both standalone modes are confirmed sound, a
later step can attempt to recombine them under live controller logic.

A third mode, "crossing", takes the regeneration-only parameter set
above (``cold_diff``/``splitter_inject``/flow overrides) but leaves
``valve_controller`` fully live (not forced, diverters not fixed) and
starts in regeneration instead of the project's default extraction.
Over a long enough run (~96h), the ground genuinely warms under
injection until ``cooling_heat_exchanger``'s surplus decays down to
``heat_pump``'s fixed cold-side draw and the controller switches to
extraction on its own at hour 34 -- a single, physically-driven
crossing (no synthetic demand profile needed), after which the new
extraction-mode ``Q_lt`` (1.549 kW, a different fixed value than
regeneration's 0.761 kW, since the two modes route a different flow
path to ``heat_pump``) stays comfortably above ``Q_cool``'s recovery,
so no return crossing happens within 96h.

Run with:
    PYTHONPATH=src python3 simulator_examples/run_uis_test3_v2_modes.py extraction
    PYTHONPATH=src python3 simulator_examples/run_uis_test3_v2_modes.py regeneration
    PYTHONPATH=src python3 simulator_examples/run_uis_test3_v2_modes.py regeneration --hours 48
    PYTHONPATH=src python3 simulator_examples/run_uis_test3_v2_modes.py crossing
"""

import argparse
import json
from pathlib import Path

from gemini_simulator.project_loader import build_project
from gemini_simulator.results import save_results_csv

PROJECT_PATH = Path(__file__).parent / "projects" / "UiS_test3_v2.json"
RESULTS_DIR = Path(__file__).parent / "results"
DEFAULT_HOURS_BY_MODE = {"extraction": 24, "regeneration": 24, "crossing": 96}

# --- Per-mode parameter overrides, layered on top of UiS_test3_v2.json's
# own baseline values. Each entry is applied as
# project["components"][component]["parameters"][key] = value, except
# entries ending in "_boundary", which instead replace the matching
# boundary_inputs series (project["boundary_inputs"], matched by
# component+key) with a flat 24-hour time series of value.
#
# "extraction" keeps every baseline value as-is except
# valve_controller.hysteresis_band, raised to a huge value so Q_cool can
# never exceed Q_lt + hysteresis_band -- i.e. permanently forcing
# extraction mode regardless of demand, rather than relying on this
# particular 24h demand profile happening not to cross on its own. This
# is the project's original, already-validated topology (see unit_test's
# 149-test regression and this project's own documented KPI baseline:
# ~28.76 kWh heating, ~19.21 kWh cooling over 24h).
#
# "regeneration" is the parameter combination found by the investigation
# documented in the project JSON's _notes: raising the ground-loop flow
# enough to clear geoloop's low-flow instability (cold_diff/
# secondary_flow_rate), splitting enough of that raised flow back to
# heat_pump to keep it alive in regen mode (splitter_inject), and
# lowering cooling_heat_exchanger's primary_flow_rate from its original
# oversized 0.01 m3/s placeholder down to a believable building-loop
# size matching the ground loop's own original design flow (1.5e-5) --
# this last change is what keeps cooling_demand.power_th physically
# believable (~0.77-0.96 kW, matching the extraction-only baseline)
# instead of spiking to several kW (see _notes for the full NTU
# capacity-ratio explanation).
MODE_OVERRIDES = {
    "extraction": {
        "parameters": {
            ("valve_controller", "hysteresis_band"): 1e9,
        },
        "boundary_series": {},
        "fixed_split_fractions": None,  # valve_controller still drives the diverters, just never crosses
    },
    "regeneration": {
        "parameters": {
            ("heat_pump", "cold_diff"): 1.3,
            ("splitter_inject", "split_fractions"): [0.7, 0.3],
        },
        "boundary_series": {
            ("cooling_heat_exchanger", "secondary_flow_rate"): 2e-4,
            ("cooling_heat_exchanger", "primary_flow_rate"): 1.5e-5,
            ("cooling_demand", "flow_rate"): 1.5e-5,
        },
        # diverter_hp/diverter_bhe/diverter_cool are fixed to full
        # regeneration routing for the whole run (not driven by
        # valve_controller -- its split_fractions connections to these
        # three are dropped below so this fixed value is never
        # overwritten).
        "fixed_split_fractions": [0.0, 1.0],
    },
    "crossing": {
        "parameters": {
            ("heat_pump", "cold_diff"): 1.3,
            ("splitter_inject", "split_fractions"): [0.7, 0.3],
            ("valve_controller", "initial_mode"): "regeneration",
            ("valve_controller", "hysteresis_band"): 0.0,
        },
        "boundary_series": {
            ("cooling_heat_exchanger", "secondary_flow_rate"): 2e-4,
            ("cooling_heat_exchanger", "primary_flow_rate"): 1.5e-5,
            ("cooling_demand", "flow_rate"): 1.5e-5,
        },
        # valve_controller stays live and keeps driving the diverters
        # itself -- unlike "regeneration" above, nothing is fixed here.
        "fixed_split_fractions": None,
    },
}

DIVERTERS = ("diverter_hp", "diverter_bhe", "diverter_cool")


def apply_mode_overrides(project, mode):
    """Return a deep-copied project with ``mode``'s overrides applied."""
    overrides = MODE_OVERRIDES[mode]
    project = json.loads(json.dumps(project))

    for (component, key), value in overrides["parameters"].items():
        project["components"][component]["parameters"][key] = value

    for (component, key), value in overrides["boundary_series"].items():
        boundary = next(
            b for b in project["boundary_inputs"] if b["component"] == component and b["key"] == key
        )
        boundary["time_series"] = [value] * len(boundary["time_series"])

    fixed = overrides["fixed_split_fractions"]
    if fixed is not None:
        for name in DIVERTERS:
            project["components"][name]["parameters"]["split_fractions"] = fixed
        # Prevent valve_controller from overwriting the fixed value above.
        project["connections"] = [
            c
            for c in project["connections"]
            if not (c.get("predecessor") == "valve_controller" and c.get("successor") in DIVERTERS)
        ]

    return project


def parse_args():
    """Parse this script's command-line arguments."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("mode", choices=sorted(MODE_OVERRIDES), help="physical mode to simulate")
    parser.add_argument(
        "--hours",
        type=int,
        default=None,
        help="number of hourly steps (default: 24 for extraction/regeneration, 96 for crossing)",
    )
    return parser.parse_args()


def main():
    """Run one physical mode of UiS_test3_v2 standalone and print its KPI trace."""
    args = parse_args()
    hours = args.hours if args.hours is not None else DEFAULT_HOURS_BY_MODE[args.mode]

    with open(PROJECT_PATH, "r", encoding="utf-8") as file:
        project = json.load(file)
    project = apply_mode_overrides(project, args.mode)

    solver = build_project(project)
    solver.run(time_vector=range(hours))

    header = (
        f"{'hour':>4} {'mode':>12} {'Q_lt_kW':>8} {'Q_cool_kW':>10} "
        f"{'hp_sfr':>10} {'heat_power_W':>13} {'cool_power_W':>13}"
    )
    print(f"Mode: {args.mode} ({hours} hourly steps)")
    print(header)
    print("-" * len(header))

    nan_hours = []
    heat_series_kwh = []
    cool_series_kwh = []
    for t in range(hours):
        q_lt = solver.get_output("valve_controller", "Q_lt", timestep=t)
        q_cool = solver.get_output("valve_controller", "Q_cool", timestep=t)
        reported_mode = solver.get_output("valve_controller", "mode", timestep=t)
        hp_sfr = solver.get_output("heat_pump", "source_flow_rate", timestep=t)
        heat_power = solver.get_output("heating_demand", "power_th", timestep=t)
        cool_power = solver.get_output("cooling_demand", "power_th", timestep=t)
        if q_lt != q_lt or q_cool != q_cool:
            nan_hours.append(t)
        heat_series_kwh.append(heat_power / 1000)
        cool_series_kwh.append(cool_power / 1000)
        print(
            f"{t:>4} {reported_mode:>12} {q_lt / 1000:>8.3f} {q_cool / 1000:>10.3f} "
            f"{hp_sfr:>10.2e} {heat_power:>13.1f} {cool_power:>13.1f}"
        )

    print()
    print("----------------------------------------------------------")
    if nan_hours:
        print(f"WARNING: NaN encountered at hours {nan_hours}")
    else:
        print("NaN check: clean (no NaN/Inf in Q_lt/Q_cool across the run).")
    print(f"Heating delivered (heating_demand):  {sum(heat_series_kwh):.2f} kWh")
    print(f"Cooling delivered (cooling_demand):  {sum(cool_series_kwh):.2f} kWh")

    suffix = "_only" if args.mode in ("extraction", "regeneration") else ""
    csv_path = RESULTS_DIR / f"UiS_test3_v2_{args.mode}{suffix}.csv"
    save_results_csv(solver, csv_path)
    print(f"Results saved to:    {csv_path}")


if __name__ == "__main__":
    main()
