"""Unit tests for gemini_simulator.plotting."""

import matplotlib

matplotlib.use("Agg")  # headless backend, no display needed for tests

import pandas as pd
import pytest

from gemini_simulator.plotting import list_columns, load_wide, plot_panels

SAMPLE_ROWS = [
    {"time": 0, "a.value.in": 10, "a.value.out": 11, "b.flow": 1.5},
    {"time": 1, "a.value.in": 20, "a.value.out": 21, "b.flow": 2.5},
]


@pytest.fixture
def sample_csv(tmp_path):
    """Write SAMPLE_ROWS to a temporary wide-format results CSV and return its path."""
    csv_path = tmp_path / "results.csv"
    pd.DataFrame(SAMPLE_ROWS).to_csv(csv_path, index=False)
    return csv_path


class TestLoadWide:
    """Tests for load_wide."""

    def test_loads_and_indexes_by_time(self, sample_csv):
        """Test the CSV is loaded with 'time' as the index and all other columns kept."""
        wide = load_wide(sample_csv)

        assert set(wide.columns) == {"a.value.in", "a.value.out", "b.flow"}
        assert list(wide.index) == [0, 1]
        assert wide.loc[0, "a.value.out"] == 11
        assert wide.loc[1, "b.flow"] == 2.5

    def test_sorted_by_time(self, tmp_path):
        """Test rows are sorted by the 'time' index even if written out of order."""
        csv_path = tmp_path / "unsorted.csv"
        pd.DataFrame(list(reversed(SAMPLE_ROWS))).to_csv(csv_path, index=False)

        wide = load_wide(csv_path)

        assert list(wide.index) == [0, 1]


class TestListColumns:
    """Tests for list_columns."""

    def test_returns_all_columns(self, sample_csv):
        """Test list_columns reflects load_wide's resulting columns."""
        wide = load_wide(sample_csv)
        assert sorted(list_columns(wide)) == ["a.value.in", "a.value.out", "b.flow"]


class TestPlotPanels:
    """Tests for plot_panels."""

    def test_flat_list_creates_one_panel_per_column(self, sample_csv, tmp_path):
        """Test a flat column list produces one subplot per column."""
        wide = load_wide(sample_csv)
        out_path = tmp_path / "plot.png"

        fig = plot_panels(wide, ["a.value.out", "b.flow"], out_path=out_path)

        assert len(fig.axes) == 2
        assert out_path.exists()

    def test_dict_panels_overlay_multiple_columns_on_one_axis(self, sample_csv, tmp_path):
        """Test a dict panel spec overlays multiple columns on the same subplot."""
        wide = load_wide(sample_csv)
        out_path = tmp_path / "plot.png"

        fig = plot_panels(wide, {"Everything": ["a.value.out", "b.flow"]}, out_path=out_path)

        assert len(fig.axes) == 1
        assert len(fig.axes[0].lines) == 2

    def test_series_spec_dict_scales_values_before_plotting(self, sample_csv, tmp_path):
        """Test a {"column", "scale"} series spec multiplies the plotted values."""
        wide = load_wide(sample_csv)
        out_path = tmp_path / "plot.png"

        fig = plot_panels(
            wide,
            {"Scaled": [{"column": "a.value.out", "scale": 0.001}, "b.flow"]},
            out_path=out_path,
        )

        line = fig.axes[0].lines[0]
        assert list(line.get_ydata()) == [0.011, 0.021]

    def test_series_spec_dict_label_overrides_legend_text(self, sample_csv, tmp_path):
        """Test a {"column", "label"} series spec overrides the plotted legend label."""
        wide = load_wide(sample_csv)
        out_path = tmp_path / "plot.png"

        fig = plot_panels(
            wide,
            [{"column": "a.value.out", "label": "Custom label"}],
            out_path=out_path,
        )

        assert fig.axes[0].get_ylabel() == "Custom label"
        assert fig.axes[0].lines[0].get_label() == "Custom label"

    def test_twin_axis_panel_creates_secondary_axis(self, sample_csv, tmp_path):
        """Test a {"left", "right"} panel spec adds a twinned secondary y-axis."""
        wide = load_wide(sample_csv)
        out_path = tmp_path / "plot.png"

        fig = plot_panels(
            wide,
            {"Flow & usage": {"left": ["b.flow"], "right": ["a.value.out"]}},
            out_path=out_path,
        )

        assert len(fig.axes) == 2  # primary + twinned secondary axis
        left_ax, right_ax = fig.axes
        assert left_ax.get_ylabel() == "Flow & usage"
        assert right_ax.get_ylabel() == "a.value.out"
        assert len(left_ax.lines) == 1
        assert len(right_ax.lines) == 1
        # Right-axis lines use a dashed style so they stay visually distinct
        # from the left axis' lines even if both axes' color cycles repeat.
        assert left_ax.lines[0].get_linestyle() == "-"
        assert right_ax.lines[0].get_linestyle() == "--"
        # Both lines show up in a single combined legend on the left axis.
        assert left_ax.get_legend() is not None
        assert len(left_ax.get_legend().get_lines()) == 2

    def test_twin_axis_panel_supports_custom_labels_and_multiple_right_series(
        self, sample_csv, tmp_path
    ):
        """Test left_label/right_label overrides and multiple right-axis series."""
        wide = load_wide(sample_csv)
        out_path = tmp_path / "plot.png"

        fig = plot_panels(
            wide,
            {
                "Panel": {
                    "left": ["b.flow"],
                    "right": ["a.value.in", "a.value.out"],
                    "left_label": "Left (units)",
                    "right_label": "Right (units)",
                }
            },
            out_path=out_path,
        )

        left_ax, right_ax = fig.axes
        assert left_ax.get_ylabel() == "Left (units)"
        assert right_ax.get_ylabel() == "Right (units)"
        assert len(right_ax.lines) == 2

    def test_twin_axis_panel_without_left_or_right_raises_value_error(self, sample_csv):
        """Test an empty {"left": [], "right": []} panel spec raises ValueError."""
        wide = load_wide(sample_csv)

        with pytest.raises(ValueError):
            plot_panels(wide, {"Empty": {"left": [], "right": []}})

    def test_unknown_column_raises_key_error(self, sample_csv):
        """Test requesting a column absent from the results raises KeyError."""
        wide = load_wide(sample_csv)

        with pytest.raises(KeyError):
            plot_panels(wide, ["does_not.exist"])

    def test_empty_panels_raises_value_error(self, sample_csv):
        """Test an empty panel list/dict raises ValueError rather than producing an empty figure."""
        wide = load_wide(sample_csv)

        with pytest.raises(ValueError):
            plot_panels(wide, [])
