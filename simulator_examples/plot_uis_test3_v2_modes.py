"""Generate presentation figures from ``run_uis_test3_v2_modes.py``'s CSV
outputs (extraction-only, regeneration-only, and crossing scenarios).

Run with (after generating the CSVs via run_uis_test3_v2_modes.py):
    PYTHONPATH=src python3 simulator_examples/plot_uis_test3_v2_modes.py

Produces PNGs in simulator_examples/results/figures/:
    - uis_test3_v2_crossing_qlt_qcool.png   Q_lt/Q_cool trace + mode band (96h)
    - uis_test3_v2_extraction_vs_regeneration.png   side-by-side 24h comparison
    - uis_test3_v2_kpi_summary.png          delivered heating/cooling bar chart
"""

import csv
from pathlib import Path

import matplotlib.pyplot as plt

RESULTS_DIR = Path(__file__).parent / "results"
FIGURES_DIR = RESULTS_DIR / "figures"


def load_csv(path):
    """Load a results CSV into a dict of column name -> list of floats."""
    with open(path, newline="", encoding="utf-8") as file:
        reader = csv.reader(file)
        header = next(reader)
        columns = {name: [] for name in header}
        for row in reader:
            for name, value in zip(header, row):
                columns[name].append(float(value))
    return columns


def derive_mode_trace(q_lt, q_cool, initial_mode, hysteresis_band):
    """Replay ``ValveController``'s hysteresis switch rule given Q_lt/Q_cool
    traces (its own ``mode`` output isn't stored in the results CSV, which
    only holds numeric columns)."""
    mode = initial_mode
    modes = []
    for lt, cool in zip(q_lt, q_cool):
        if mode == "extraction" and cool > lt + hysteresis_band:
            mode = "regeneration"
        elif mode == "regeneration" and lt > cool + hysteresis_band:
            mode = "extraction"
        modes.append(mode)
    return modes


def shade_mode_bands(ax, hours, modes):
    """Shade the extraction/regeneration background bands on ``ax``."""
    start = 0
    for i in range(1, len(modes) + 1):
        if i == len(modes) or modes[i] != modes[start]:
            color = "#cfe8ff" if modes[start] == "extraction" else "#ffd9b3"
            ax.axvspan(hours[start], hours[i - 1] + 1, color=color, alpha=0.5, lw=0)
            start = i


def plot_crossing():
    """Q_lt/Q_cool trace with shaded extraction/regeneration bands (96h)."""
    data = load_csv(RESULTS_DIR / "UiS_test3_v2_crossing.csv")
    hours = data["time"]
    q_lt = [v / 1000 for v in data["valve_controller.Q_lt"]]
    q_cool = [v / 1000 for v in data["valve_controller.Q_cool"]]
    modes = derive_mode_trace(q_lt, q_cool, initial_mode="regeneration", hysteresis_band=0.0)

    switch_hour = next(i for i in range(1, len(modes)) if modes[i] != modes[i - 1])

    fig, ax = plt.subplots(figsize=(10, 5))
    shade_mode_bands(ax, hours, modes)
    ax.plot(hours, q_lt, label="Q_lt (heat pump cold-side draw)", color="tab:red", lw=2)
    ax.plot(hours, q_cool, label="Q_cool (cooling-branch surplus)", color="tab:blue", lw=2)
    ax.axvline(switch_hour, color="black", ls="--", lw=1)
    ax.set_xlabel("Hour")
    ax.set_ylabel("Power [kW]")
    ax.legend(loc="upper right")
    fig.tight_layout()
    out = FIGURES_DIR / "uis_test3_v2_crossing_qlt_qcool.png"
    fig.savefig(out, dpi=150)
    plt.close(fig)
    print(f"Saved {out}")


def plot_extraction_vs_regeneration():
    """Side-by-side 24h Q_lt/Q_cool comparison of the two forced modes."""
    extraction = load_csv(RESULTS_DIR / "UiS_test3_v2_extraction_only.csv")
    regeneration = load_csv(RESULTS_DIR / "UiS_test3_v2_regeneration_only.csv")

    fig, axes = plt.subplots(1, 2, figsize=(12, 5), sharey=True)
    for ax, data, title, bg in (
        (axes[0], extraction, "Extraction-only (forced)", "#cfe8ff"),
        (axes[1], regeneration, "Regeneration-only (forced)", "#ffd9b3"),
    ):
        hours = data["time"]
        q_lt = [v / 1000 for v in data["valve_controller.Q_lt"]]
        q_cool = [v / 1000 for v in data["valve_controller.Q_cool"]]
        ax.axvspan(hours[0], hours[-1] + 1, color=bg, alpha=0.4, lw=0)
        ax.plot(hours, q_lt, label="Q_lt", color="tab:red", lw=2)
        ax.plot(hours, q_cool, label="Q_cool", color="tab:blue", lw=2)
        ax.set_title(title)
        ax.set_xlabel("Hour")
        ax.legend(loc="upper right")
    axes[0].set_ylabel("Power [kW]")
    fig.suptitle("UiS_test3_v2 -- standalone extraction vs. regeneration modes (24h)")
    fig.tight_layout()
    out = FIGURES_DIR / "uis_test3_v2_extraction_vs_regeneration.png"
    fig.savefig(out, dpi=150)
    plt.close(fig)
    print(f"Saved {out}")


def plot_extraction_vs_regeneration_temperatures():
    """Side-by-side 24h plot of the ground/HX temperatures behind the Q_cool decay.

    Shows ``borehole_field.mean_borehole_wall_temperature`` (actual ground
    state) alongside ``cooling_heat_exchanger.secondary_temperature_in``
    (what directly sets Q_cool's available driving delta-T) for both forced
    modes, to make clear that regeneration's Q_cool decay is driven by real
    ground warming while extraction's is mostly an internal loop-settling
    transient (the ground there is actually still cooling slightly).
    """
    extraction = load_csv(RESULTS_DIR / "UiS_test3_v2_extraction_only.csv")
    regeneration = load_csv(RESULTS_DIR / "UiS_test3_v2_regeneration_only.csv")

    fig, axes = plt.subplots(1, 2, figsize=(12, 5), sharey=False)
    for ax, data, title, bg in (
        (axes[0], extraction, "Extraction-only (forced)", "#cfe8ff"),
        (axes[1], regeneration, "Regeneration-only (forced)", "#ffd9b3"),
    ):
        hours = data["time"]
        wall_temp = data["borehole_field.mean_borehole_wall_temperature"]
        hx_secondary_in = data["cooling_heat_exchanger.secondary_temperature_in"]
        ax.axvspan(hours[0], hours[-1] + 1, color=bg, alpha=0.4, lw=0)
        ax2 = ax.twinx()
        line1, = ax.plot(hours, wall_temp, color="tab:green", lw=2, label="borehole wall temp (ground state)")
        line2, = ax2.plot(hours, hx_secondary_in, color="tab:purple", lw=1.5, label="HX secondary_temperature_in")
        ax.set_ylabel("Borehole wall temp [\u00b0C]", color="tab:green")
        ax2.set_ylabel("HX secondary_temperature_in [\u00b0C]", color="tab:purple")
        ax.tick_params(axis="y", labelcolor="tab:green")
        ax2.tick_params(axis="y", labelcolor="tab:purple")
        ax.set_title(title)
        ax.set_xlabel("Hour")
        ax.legend(handles=[line1, line2], loc="center right", fontsize=8)
    fig.suptitle("UiS_test3_v2 -- ground vs. heat-exchanger temperatures (24h)")
    fig.tight_layout()
    out = FIGURES_DIR / "uis_test3_v2_extraction_vs_regeneration_temperatures.png"
    fig.savefig(out, dpi=150)
    plt.close(fig)
    print(f"Saved {out}")


def plot_kpi_summary():
    """Bar chart of delivered heating/cooling energy (kWh) across scenarios."""
    scenarios = [
        ("Extraction-only\n(24h)", RESULTS_DIR / "UiS_test3_v2_extraction_only.csv"),
        ("Regeneration-only\n(24h)", RESULTS_DIR / "UiS_test3_v2_regeneration_only.csv"),
        ("Crossing\n(96h)", RESULTS_DIR / "UiS_test3_v2_crossing.csv"),
    ]
    labels, heating_kwh, cooling_kwh = [], [], []
    for label, path in scenarios:
        data = load_csv(path)
        heating_kwh.append(sum(data["heating_demand.power_th"]) / 1000)
        cooling_kwh.append(sum(data["cooling_demand.power_th"]) / 1000)
        labels.append(label)

    x = range(len(labels))
    width = 0.35
    fig, ax = plt.subplots(figsize=(8, 5))
    ax.bar([i - width / 2 for i in x], heating_kwh, width, label="Heating delivered", color="tab:red")
    ax.bar(
        [i + width / 2 for i in x],
        [-v for v in cooling_kwh],
        width,
        label="Cooling delivered (|.|)",
        color="tab:blue",
    )
    ax.set_xticks(list(x))
    ax.set_xticklabels(labels)
    ax.set_ylabel("Energy [kWh]")
    ax.set_title("UiS_test3_v2 -- delivered heating/cooling by scenario")
    ax.axhline(0, color="black", lw=0.8)
    ax.legend()
    fig.tight_layout()
    out = FIGURES_DIR / "uis_test3_v2_kpi_summary.png"
    fig.savefig(out, dpi=150)
    plt.close(fig)
    print(f"Saved {out}")


def main():
    """Generate all presentation figures."""
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    plot_crossing()
    plot_extraction_vs_regeneration()
    plot_extraction_vs_regeneration_temperatures()
    plot_kpi_summary()


if __name__ == "__main__":
    main()
