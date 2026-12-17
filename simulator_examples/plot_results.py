"""Plot a gemini_simulator results CSV (see gemini_simulator.results/plotting).

Entirely generic -- works with the results CSV from any project (any
set of components/keys), since it only reads the CSV's single ``time``
column plus one column per ``"component.key"`` series. Pair with a run
script's ``save_results_csv(...)`` call (see e.g. ``run_bhe_system_plant.py``)
to go from "run a plant" to "plot its results" in two separate,
independent steps.

Examples
--------
List the available columns in a results CSV::

    PYTHONPATH=src python3 simulator_examples/plot_results.py results/bhe_hp_bf_hc_plant.csv --list

Plot specific columns (one panel per column, stacked, shared x-axis)::

    PYTHONPATH=src python3 simulator_examples/plot_results.py results/bhe_hp_bf_hc_plant.csv \\
        --columns heat_buffer.temperature heat_consumer.power_th bhe_geoloop.mass_flow_rate

Plot related columns together on the same panel/axis using a small JSON
config of panel title -> list of columns::

    {
      "Temperatures (C)": ["heat_buffer.temperature", "heat_consumer.temperature_in"],
      "Power (W)": ["heatpump.power_th", "heat_consumer.power_th"]
    }

    PYTHONPATH=src python3 simulator_examples/plot_results.py results/bhe_hp_bf_hc_plant.csv \\
        --config my_panels.json --show

A panel value may also be a ``{"left": [...], "right": [...]}`` dict to
give that panel a secondary (twinned) right y-axis, for two series with
different units/scales that still belong on one panel::

    {
      "Control flow rates & boiler gas usage": {
        "left": ["bhe_geoloop.mass_flow_rate.in", "heat_buffer.cold_mass_flow_rate"],
        "right": ["boiler.gas_flow_rate"],
        "left_label": "Control flow rates (kg/s)",
        "right_label": "Boiler gas usage (kg/s)"
      }
    }
"""

import argparse
import json
from pathlib import Path

from gemini_simulator.plotting import list_columns, load_wide, plot_panels


def parse_args(argv=None):
    """Parse command-line arguments for the plotting CLI."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("csv_path", help="Path to a results CSV written by save_results_csv().")
    parser.add_argument(
        "--list",
        action="store_true",
        help="Print the available 'component.key' column names and exit (no plot produced).",
    )
    parser.add_argument(
        "--columns",
        nargs="+",
        help="One or more 'component.key' column names, one panel per column.",
    )
    parser.add_argument(
        "--config",
        help="Path to a JSON file mapping panel title -> list of 'component.key' columns "
        "to overlay on that panel (use instead of --columns for curated multi-series panels).",
    )
    parser.add_argument(
        "--out",
        help="Output image path (default: the CSV path with its suffix replaced by .png).",
    )
    parser.add_argument("--show", action="store_true", help="Display the plot interactively.")
    return parser.parse_args(argv)


def main(argv=None):
    """Load a results CSV and either list its columns or render the requested plot."""
    args = parse_args(argv)
    csv_path = Path(args.csv_path)

    wide = load_wide(csv_path)

    if args.list:
        for column in list_columns(wide):
            print(column)
        return

    if args.config:
        panels = json.loads(Path(args.config).read_text(encoding="utf-8"))
    elif args.columns:
        panels = args.columns
    else:
        raise SystemExit(
            "Nothing to plot: pass --columns, --config, or run with --list first to see "
            "available columns."
        )

    out_path = Path(args.out) if args.out else csv_path.with_suffix(".png")
    plot_panels(wide, panels, out_path=out_path, show=args.show)
    print(f"Saved plot to {out_path}")


if __name__ == "__main__":
    main()
