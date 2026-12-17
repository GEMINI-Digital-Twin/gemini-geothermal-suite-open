"""Generic plotting helpers for gemini_simulator results CSVs.

Pure, UI-independent logic for turning a wide-format results CSV
(written by :func:`gemini_simulator.results.save_results_csv`) into
``matplotlib`` figures. Kept separate from any CLI/script so it is
directly unit-testable and reusable (e.g. from a notebook) -- see
``simulator_examples/plot_results.py`` for the command-line wrapper.

Nothing here is specific to any one project: both functions operate
purely on the CSV's generic single ``time`` column plus one column per
``"component.key"`` series, so any ``gemini_simulator`` project's
results CSV can be plotted without code changes, now or in the future.
"""

import matplotlib.pyplot as plt
import pandas as pd


def load_wide(csv_path):
    """Load a wide-format results CSV, indexed by ``time``.

    Parameters
    ----------
    csv_path: str or pathlib.Path
        Path to a CSV written by :func:`gemini_simulator.results.save_results_csv`
        (one ``time`` column plus one column per ``"component.key"`` series;
        an input and output sharing the same component/key name are
        disambiguated there with a ``.in``/``.out`` suffix).

    Returns
    -------
    pandas.DataFrame
        Indexed by ``time``, one column per ``"component.key"`` series,
        sorted by time.
    """
    df = pd.read_csv(csv_path)
    df = df.set_index("time")
    return df.sort_index()


def list_columns(wide):
    """Return the available ``"component.key"`` series names in ``wide``."""
    return list(wide.columns)


def plot_panels(wide, panels, out_path=None, show=False, xlabel="time"):
    """Plot one or more stacked, shared-x-axis panels from a wide results DataFrame.

    Parameters
    ----------
    wide: pandas.DataFrame
        As returned by :func:`load_wide`.
    panels: list[str or dict] or dict[str, list[str or dict] or dict]
        Either a flat list of series specs (one panel per entry, panel
        title == the series' label), or a dict mapping a panel title to
        either:

        - a list of series specs to overlay on the same (single) axis
          within that panel (e.g. to compare related quantities with
          the same units, such as two temperatures), or
        - a dict ``{"left": [...], "right": [...]}`` of series specs to
          put a secondary ("twin") y-axis on the right of that panel,
          sharing the same x-axis -- useful for two series with
          different units/scales that still belong on the same panel
          (e.g. a flow rate on the left and a related gas usage on the
          right). ``"left"`` and/or ``"right"`` may be omitted (treated
          as empty); optional ``"left_label"``/``"right_label"`` keys
          override that axis' ylabel (default: the panel title for the
          left axis, and the single series' label -- or a "/"-joined
          combination of multiple series' labels -- for the right
          axis). Lines from both axes are combined into one legend.

        Each series spec is either a plain ``"component.key"`` column
        name string, or a dict ``{"column": "component.key", "scale":
        factor, "label": display_name}`` -- ``scale`` (default ``1``)
        multiplies the column's values before plotting (e.g. ``0.001``
        to convert a column recorded in W to kW so it can be overlaid
        with other series already in kW), and ``label`` (default: the
        column name, or the scaled column name if ``scale`` != 1)
        overrides the legend entry.
    out_path: str or pathlib.Path, optional
        If given, the figure is saved here (format inferred from the
        file extension, e.g. ``.png``).
    show: bool
        If true, display the figure interactively (``plt.show()``).
    xlabel: str
        Label for the shared x-axis (defaults to ``"time"``).

    Returns
    -------
    matplotlib.figure.Figure
        The created figure (already saved/shown as requested).

    Raises
    ------
    KeyError
        If a requested column is not present in ``wide``.
    """
    if isinstance(panels, dict):
        titles = list(panels.keys())
        series_groups = list(panels.values())
    else:
        titles = [_series_label(series) for series in panels]
        series_groups = [[series] for series in panels]

    if not series_groups:
        raise ValueError("No panels/columns requested to plot.")

    fig, axes = plt.subplots(
        len(series_groups), 1, sharex=True, figsize=(10, 2.5 * len(series_groups) + 1), squeeze=False
    )
    axes = axes[:, 0]

    for ax, title, series_list in zip(axes, titles, series_groups):
        if isinstance(series_list, dict):
            _plot_twin_axis_panel(ax, wide, title, series_list)
        else:
            _plot_series_list(ax, wide, series_list)
            ax.set_ylabel(title)
            ax.legend(loc="best", fontsize="small")
        ax.grid(True, alpha=0.3)

    axes[-1].set_xlabel(xlabel)
    fig.tight_layout()

    if out_path is not None:
        fig.savefig(out_path, dpi=150)
    if show:
        plt.show()

    return fig


def _plot_series_list(ax, wide, series_list, linestyle="-"):
    """Plot each series spec in ``series_list`` onto ``ax`` (one line per series).

    ``linestyle`` (default solid) is applied to every line -- used to
    visually distinguish a twin (secondary) axis' series from the
    primary axis' even when both axes' color cycles happen to repeat
    the same colors (each ``Axes`` restarts its own color cycle).
    """
    for series in series_list:
        column, scale, label = _parse_series(series)
        if column not in wide.columns:
            raise KeyError(
                f"Column '{column}' not found in results. Available columns: {list_columns(wide)}"
            )
        ax.plot(
            wide.index, wide[column] * scale, marker="o", markersize=3, linestyle=linestyle, label=label
        )


def _plot_twin_axis_panel(ax, wide, title, axis_spec):
    """Plot a ``{"left": [...], "right": [...]}`` twin-axis panel spec onto ``ax``.

    Creates a secondary y-axis (``ax.twinx()``) for ``axis_spec["right"]``
    series, sharing the primary axis' x-axis, and combines both axes'
    lines into a single legend on the primary axis.
    """
    left_series = axis_spec.get("left", [])
    right_series = axis_spec.get("right", [])
    if not left_series and not right_series:
        raise ValueError(f"Twin-axis panel '{title}' has no 'left' or 'right' series.")

    _plot_series_list(ax, wide, left_series)
    left_label = axis_spec.get("left_label", title)
    ax.set_ylabel(left_label)

    lines = list(ax.get_lines())
    if right_series:
        right_ax = ax.twinx()
        _plot_series_list(right_ax, wide, right_series, linestyle="--")
        right_label = axis_spec.get(
            "right_label", " / ".join(_series_label(series) for series in right_series)
        )
        right_ax.set_ylabel(right_label)
        lines += list(right_ax.get_lines())

    ax.legend(lines, [line.get_label() for line in lines], loc="best", fontsize="small")


def _parse_series(series):
    """Return ``(column, scale, label)`` for a plain column-name string or a series-spec dict."""
    if isinstance(series, dict):
        column = series["column"]
        scale = series.get("scale", 1)
        label = series.get("label", column if scale == 1 else f"{column} (x{scale:g})")
        return column, scale, label
    return series, 1, series


def _series_label(series):
    """Return the display label for a series spec (used as a flat-list panel title)."""
    _, _, label = _parse_series(series)
    return label
