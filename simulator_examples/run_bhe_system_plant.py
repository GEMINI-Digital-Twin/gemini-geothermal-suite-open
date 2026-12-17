"""Run a BHE -> HP [-> buffer] -> HC plant example from a project JSON file.

Runs a geothermal heat-supply chain (a borehole heat exchanger loop
feeding a heat pump, optionally charging a thermal buffer tank, feeding
a single end-of-network heat consumer) directly from a native
``gemini_simulator`` JSON project file, driven by a 24-hour heat demand
profile. Works with any of this repo's BHE/HP/HC example projects:

- ``bhe_hp_hc_plant.json`` (no buffer -- heatpump feeds heat_consumer
  directly).
- ``bhe_hp_bf_hc_plant.json`` (heatpump charges a ``heat_buffer`` tank,
  which feeds heat_consumer via its own independent household-circuit
  flow -- see that file's own description). The buffer's own columns
  (tank temperature, household mass flow) and an extra consistency
  check are only printed/run when ``heat_buffer`` is present in the
  loaded project.
- ``bhe_hp_bf_bl_hc_plant.json`` (same as above, plus a gas-fired
  ``boiler`` for peak-shaving, fed by a ``splitter`` diverting a
  fraction of heat_buffer's household-circuit flow, recombined with the
  direct branch by a ``mixer`` before reaching heat_consumer -- see that
  file's own description). Runs through unmodified since it is still
  ``has_buffer`` and the heat_consumer's actual received flow/power are
  always read from heat_consumer's own output regardless of what feeds
  it upstream.

Run with:
powershell:
    $env:PYTHONPATH="src"; python simulator_examples/run_bhe_hp_hc_plant.py [plant_name]
bash:
    PYTHONPATH=src python3 simulator_examples/run_bhe_hp_hc_plant.py [plant_name]

``plant_name`` is optional and defaults to "bhe_hp_hc_plant"; pass
"bhe_hp_bf_hc_plant" to run the buffered variant instead. A full/partial
path to any other project JSON file also works.

Each run also saves its full recorded input/output time history to
``simulator_examples/results/<plant_name>.csv`` (see
``gemini_simulator.results.save_results_csv``), independent of the
console summary printed above -- use ``simulator_examples/plot_results.py``
to plot any of its columns afterwards, e.g.:

    PYTHONPATH=src python3 simulator_examples/plot_results.py \\
        simulator_examples/results/bhe_hp_bf_hc_plant.csv \\
        --columns heat_buffer.temperature heat_consumer.power_th
"""

import json
import sys
from pathlib import Path

from gemini_simulator.project_loader import build_project
from gemini_simulator.results import save_results_csv

PROJECTS_DIR = Path(__file__).parent / "projects"
RESULTS_DIR = Path(__file__).parent / "results"
DEFAULT_PLANT = "bhe_hp_hc_plant"

# Number of hourly steps to simulate; matches the length of the
# "mass_flow_rate"/"source_flow_rate" time_series boundary inputs (a
# 24-hour demand-tracking cold-side flow schedule).
HOURS = 24


def resolve_project_path(arg):
    """Resolve a CLI argument (plant name or path) to a project JSON Path."""
    path = Path(arg)
    if path.suffix != ".json":
        path = PROJECTS_DIR / f"{arg}.json"
    elif not path.is_absolute() and not path.exists():
        path = PROJECTS_DIR / path.name
    return path


def main():
    """Load, run, and print the 24-hour trace and KPIs for the BHE/HP/HC plant example."""
    plant_arg = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_PLANT
    project_path = resolve_project_path(plant_arg)

    with open(project_path, "r", encoding="utf-8") as file:
        project = json.load(file)

    has_buffer = "heat_buffer" in project["components"]

    # --- bhe_geoloop (source) -> heatpump (lifts to supply temperature)
    # [-> heat_buffer (optional thermal buffer tank)] -> heat_consumer
    # (end-of-network load) are all wired into the same Solver graph --
    # one solver.run() over the 24-hour time_vector drives the whole
    # plant, re-applying the hourly "mass_flow_rate"/"source_flow_rate"
    # boundary inputs (the cold-side flow schedule that tracks
    # heat_consumer_demand_profile_w, with the heatpump in
    # "cold_flow_only" mode deriving "hot_flow_rate" from it) at each
    # step -- plus, when present, heat_buffer's own independent
    # household-circuit "cold_mass_flow_rate" boundary input.
    solver = build_project(project)
    solver.run(time_vector=range(HOURS))

    fluid_density = project["components"]["heat_consumer"]["parameters"]["fluid_density"]
    # The target profile itself (W -> kW) -- this is NOT read by
    # project_loader.py/the solver, so it is loaded here directly from
    # the JSON purely for comparison/reporting (see Q_target column and
    # the RMSE below). Uses "hourly" (not "_hourly" -- a different,
    # earlier profile the cold-side flow schedule happened to be solved
    # for; see the RMSE result if the two profiles differ).
    q_target_kw_series = [w / 1000 for w in project["heat_consumer_demand_profile_w"]["hourly"]]

    print(f"Loaded plant:    {project_path}")
    print(
        f"bhe_geoloop:     m_flow={project['components']['bhe_geoloop']['parameters']['m_flow']} "
        f"kg/s, H={project['components']['bhe_geoloop']['parameters']['H']} m"
    )
    print(
        f"heatpump:        Th_out_target="
        f"{project['components']['heatpump']['parameters']['Th_out_target']} C, "
        f"Ts_in_minimum={project['components']['heatpump']['parameters']['Ts_in_minimum']} C"
    )
    if has_buffer:
        print(
            f"heat_buffer:     tank_mass="
            f"{project['components']['heat_buffer']['parameters']['tank_mass']} kg, "
            f"initial_temperature="
            f"{project['components']['heat_buffer']['parameters']['initial_temperature']} C"
        )
    print()

    header = (
        f"{'hour':>4} {'bhe_Tin':>8} {'bhe_Tout':>8} {'flow_bhe<->hp':>14} "
        f"{'Ts_in':>7} {'Th_out':>7} {'Ts_out':>7} {'COP':>6} "
        f"{'flow_hp<->hc':>13} "
    )
    if has_buffer:
        header += f"{'buf_T':>7} {'flow_hh':>10} "
    header += f"{'Q_hp (kW)':>10} {'Q_hc (kW)':>10} {'Q_target (kW)':>14}"
    print(header)
    print("    (all flow rates in kg/s)")
    print("-" * (120 + (18 if has_buffer else 0)))
    for t in range(HOURS):
        # Closed source-loop flow: the same physical circulation flow
        # leaves bhe_geoloop ("mass_flow_rate", kg/s -- bhe's native
        # unit) and returns from the heatpump's evaporator
        # ("source_flow_rate", m3/s, converted to kg/s via
        # fluid_density for reporting) -- these are set to the same
        # hourly value and are not independently adjustable, since this
        # project's source side is a real closed loop. This flow is now
        # the cold-side control variable that tracks the demand profile
        # each hour (heatpump runs in "cold_flow_only" mode with a fixed
        # cold_diff), so it varies hour to hour rather than being
        # constant.
        flow_bhe_kgs = solver.get_output("bhe_geoloop", "mass_flow_rate", timestep=t)
        # bhe_geoloop's inlet_temperature this step is the heatpump's
        # Ts_out fed back from the connection (heatpump -> bhe_geoloop),
        # i.e. the loop's cooled return -- closing the loop. Its outlet
        # ("bhe_Tout") is what feeds the heatpump's "Ts_in" via the
        # bhe_geoloop -> heatpump connection, so the two are always
        # identical -- shown side by side here purely for readability
        # (bhe_Tin/bhe_Tout as a pair, vs. Ts_in read from the
        # heatpump's own side).
        bhe_tin = solver.history["bhe_geoloop"]["input"][t]["inlet_temperature"]
        bhe_tout = solver.get_output("bhe_geoloop", "outlet_temperature", timestep=t)
        ts_in = solver.get_output("bhe_geoloop", "outlet_temperature", timestep=t)
        th_out = solver.get_output("heatpump", "Th_out", timestep=t)
        ts_out = solver.get_output("heatpump", "Ts_out", timestep=t)
        cop = solver.get_output("heatpump", "COP", timestep=t)
        # Flow rate between the heatpump and the next component
        # ("hot_flow_rate", m3/s, DERIVED from the energy balance since
        # the heatpump runs in "cold_flow_only" mode, converted to kg/s
        # via fluid_density for reporting). Without a buffer, the
        # project JSON's "ports" connection copies this straight into
        # heat_consumer.flow_rate (single-pipe network, nothing
        # diverted/added in between) -- reported here as a single
        # "flow_hp<->hc" column (see the consistency check below, which
        # verifies the two sides stay equal). With a buffer, this same
        # flow instead charges heat_buffer (the household-side flow to
        # heat_consumer is then heat_buffer's own independent
        # "flow_hh" column, see below).
        flow_hp_hc_kgs = (
            solver.get_output("heatpump", "hot_flow_rate", timestep=t) * fluid_density
        )
        row = (
            f"{t:>4} {bhe_tin:>8.3f} {bhe_tout:>8.3f} "
            f"{flow_bhe_kgs:>13.6f} "
            f"{ts_in:>7.2f} {th_out:>7.2f} {ts_out:>7.2f} {cop:>6.3f} "
            f"{flow_hp_hc_kgs:>13.6f} "
        )
        if has_buffer:
            # heat_buffer's own dynamic tank temperature and its
            # independent household-circuit mass flow rate (kg/s,
            # native unit -- see heat_buffer's own "cold_mass_flow_rate"
            # boundary input), decoupled from flow_hp_hc_kgs above.
            buf_t = solver.get_output("heat_buffer", "temperature", timestep=t)
            flow_hh_kgs = solver.get_output("heat_buffer", "mass_flow_rate", timestep=t)
            row += f"{buf_t:>7.2f} {flow_hh_kgs:>10.5f} "
        # Heat delivered by the heatpump ("power_th" = Qh, its own hot-side
        # thermal output) versus the heat_consumer's own delivered power
        # ("power_th", computed from the delivered flow/temperature it
        # receives) -- without a buffer these match exactly (same
        # connection-wiring reason as the flow rates above); with a
        # buffer they generally differ (the tank decouples/smooths the
        # two, see the per-run note below). Both are compared against
        # "Q_target" -- the actual heat_consumer_demand_profile_w value
        # for this hour, the target the cold-side flow schedule was
        # pre-solved to hit (see the RMSE summary below for the
        # resulting mismatch).
        q_hp_kw = solver.get_output("heatpump", "power_th", timestep=t) / 1000
        q_hc_kw = solver.get_output("heat_consumer", "power_th", timestep=t) / 1000
        q_target_kw = q_target_kw_series[t]
        row += f"{q_hp_kw:>10.2f} {q_hc_kw:>10.2f} {q_target_kw:>14.2f}"
        print(row)

    if has_buffer:
        # --- Sanity check: the heatpump's hot-side outlet flow should
        # be identical to heat_buffer's own received hot_flow_rate
        # input every step (the "ports" connection just copies one into
        # the other) -- the primary/charging circuit.
        charging_flow_mismatches = [
            t
            for t in range(HOURS)
            if not abs(
                solver.get_output("heatpump", "hot_flow_rate", timestep=t)
                - solver.history["heat_buffer"]["input"][t]["hot_flow_rate"]
            )
            < 1e-12
        ]
        if charging_flow_mismatches:
            print(f"WARNING: flow_hp->heat_buffer mismatch at hours {charging_flow_mismatches}")
        else:
            print("Charging-flow check: heatpump's hot-side outlet flow matches heat_buffer's "
                  "received hot_flow_rate input at every hour, as expected.")

        # --- Sanity check: heat_buffer's own delivered flow/temperature
        # should match heat_consumer's received flow/temperature every
        # step (the "ports" connection just copies them across) -- the
        # secondary/household circuit.
        household_mismatches = [
            t
            for t in range(HOURS)
            if not abs(
                solver.get_output("heat_buffer", "flow_rate", timestep=t)
                - solver.get_output("heat_consumer", "flow_rate", timestep=t)
            )
            < 1e-12
        ]
        if household_mismatches:
            print(f"WARNING: flow_buffer->heat_consumer mismatch at hours {household_mismatches}")
        else:
            print("Household-flow check: heat_buffer's delivered flow matches heat_consumer's "
                  "received flow at every hour, as expected.")
    else:
        # --- Sanity check: the heatpump->heat_consumer flow and the
        # heat_consumer's own reported (return-side) flow should be
        # identical at every step, since the "ports" connection just
        # copies one into the other. (Only meaningful without a buffer
        # in between -- see the buffer-specific checks above.)
        flow_mismatches = [
            t
            for t in range(HOURS)
            if not abs(
                solver.get_output("heatpump", "hot_flow_rate", timestep=t)
                - solver.get_output("heat_consumer", "flow_rate", timestep=t)
            )
            < 1e-12
        ]
        if flow_mismatches:
            print(f"WARNING: flow_hp->hc != flow_hc->hp at hours {flow_mismatches}")
        else:
            print("Flow check: heatpump->heat_consumer flow matches heat_consumer->heatpump "
                  "(return) flow at every hour, as expected.")

    # --- Sanity check: bhe_geoloop's circulation flow and the
    # heatpump's source-side flow are the same closed-loop flow
    # (allowing for the kg/s vs m3/s unit difference, at ~1000 kg/m3).
    source_loop_mismatches = [
        t
        for t in range(HOURS)
        if not abs(
            solver.get_output("bhe_geoloop", "mass_flow_rate", timestep=t)
            - solver.get_output("heatpump", "source_flow_rate", timestep=t) * fluid_density
        )
        < 1e-9
    ]
    if source_loop_mismatches:
        print(f"WARNING: bhe_geoloop<->heatpump source loop flow mismatch at hours {source_loop_mismatches}")
    else:
        print("Source-loop flow check: bhe_geoloop's circulation flow matches the "
              "heatpump's source-side flow at every hour (true closed loop), as expected.")

    # --- Sanity check: heat delivered by the heatpump (Q_hp) should
    # match the heat_consumer's own reported delivered power (Q_hc), since
    # both are the same flow/temperature-drop product (Th_in ==
    # heat_consumer's return_temperature, and the flow rates match too).
    # This equality is only expected WITHOUT a buffer in between -- with
    # a buffer, Q_hp (what the heatpump produces) and Q_hc (what the
    # independent household circuit delivers) generally differ, since
    # the tank decouples/smooths the two flows and its own thermal mass
    # stores/releases energy over time -- so this check is skipped for
    # the buffered plant.
    if not has_buffer:
        power_mismatches = [
            t
            for t in range(HOURS)
            if not abs(
                solver.get_output("heatpump", "power_th", timestep=t)
                - solver.get_output("heat_consumer", "power_th", timestep=t)
            )
            < 1e-6
        ]
        if power_mismatches:
            print(f"WARNING: Q_hp != Q_hc at hours {power_mismatches}")
        else:
            print("Power check: heat delivered by the heatpump matches the heat_consumer's "
                  "own reported delivered power at every hour, as expected.")

    # --- Summary KPIs across the 24-hour run.
    power_th_series_kw = [
        solver.get_output("heat_consumer", "power_th", timestep=t) / 1000 for t in range(HOURS)
    ]
    ts_out_series = [solver.get_output("heatpump", "Ts_out", timestep=t) for t in range(HOURS)]
    cop_series = [solver.get_output("heatpump", "COP", timestep=t) for t in range(HOURS)]

    # RMSE between delivered power (Q_hc) and the target profile
    # (Q_target, heat_consumer_demand_profile_w) -- quantifies the
    # residual mismatch left by the fixed-point flow-schedule solve
    # (expected to be small/near-zero for the un-buffered plant, since
    # that schedule was solved specifically to hit this profile each
    # hour; expected to be larger for the buffered plant, since the
    # tank's thermal mass and the independently-set household flow
    # schedule are not solved against this same target).
    squared_errors = [
        (delivered - target) ** 2
        for delivered, target in zip(power_th_series_kw, q_target_kw_series)
    ]
    rmse_kw = (sum(squared_errors) / HOURS) ** 0.5

    print()
    print("----------------------------------------------------------")
    print(f"Peak heat demand delivered:    {max(power_th_series_kw):.2f} kW")
    print(f"Min heat demand delivered:     {min(power_th_series_kw):.2f} kW")
    print(f"Total energy delivered:        {sum(power_th_series_kw):.1f} kWh (24 hourly steps)")
    print(f"Min Ts_out (source outlet):    {min(ts_out_series):.3f} C")
    print(f"COP range:                     {min(cop_series):.3f} - {max(cop_series):.3f}")
    print(f"RMSE (Q_hc vs Q_target):       {rmse_kw:.6f} kW")

    # --- Save the full recorded input/output time history to CSV, for
    # later/separate plotting (see simulator_examples/plot_results.py)
    # -- decoupled from this script so re-plotting never requires
    # re-running the simulation, and so the exact same mechanism works
    # unmodified for any other project (see gemini_simulator.results).
    csv_path = RESULTS_DIR / f"{project_path.stem}.csv"
    save_results_csv(
        solver,
        csv_path,
        extra_columns={"heat_consumer.power_th_target": [kw * 1000 for kw in q_target_kw_series]},
    )
    print(f"Results saved to:              {csv_path}")


if __name__ == "__main__":
    main()

