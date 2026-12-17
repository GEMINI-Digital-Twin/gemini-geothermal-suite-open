"""Unit tests for gemini_simulator.results."""

import csv

from gemini_model.model_abstract import StaticModel
from gemini_simulator.results import history_to_rows, history_to_wide_rows, save_results_csv
from gemini_simulator.solver import Solver


class AddOne(StaticModel):
    """Static test component: output = input + 1."""

    def __init__(self):
        """Initialize empty parameters/output dicts."""
        self.parameters = {}
        self.output = {}

    def calculate_output(self, u, x=None):
        """Set output value to input value plus one."""
        self.output["value"] = u["value"] + 1


class AddOneWithProfile(StaticModel):
    """Static test component with an extra non-scalar (list-valued) output key."""

    def __init__(self):
        """Initialize empty parameters/output dicts."""
        self.parameters = {}
        self.output = {}

    def calculate_output(self, u, x=None):
        """Set a scalar 'value' output plus a non-scalar 'profile' output."""
        self.output["value"] = u["value"] + 1
        self.output["profile"] = [u["value"], u["value"] + 1, u["value"] + 2]


def _build_two_step_solver():
    """Build and run a minimal two-timestep solver for results tests.

    Note the sample component's "value" key is both a boundary input and
    (with a different value, +1) an output, which is useful for exercising
    the input/output column-name disambiguation in history_to_wide_rows.
    """
    solver = Solver({"a": AddOne()})
    solver.set_boundary_input_series("a", "value", [10, 20])
    solver.run(time_vector=range(2))
    return solver


class TestHistoryToRows:
    """Tests for history_to_rows."""

    def test_flattens_every_input_and_output_observation(self):
        """Test every (timestep, component, direction, key) combination is a row."""
        solver = _build_two_step_solver()
        rows = history_to_rows(solver)

        # 2 timesteps * 1 component * 2 directions (input has 1 key: "value";
        # output has 1 key: "value") = 4 rows.
        assert len(rows) == 4
        assert {"timestep", "component", "direction", "key", "value"} <= set(rows[0])

    def test_input_and_output_values_are_correct(self):
        """Test the recorded input/output values match the component's actual behavior."""
        solver = _build_two_step_solver()
        rows = history_to_rows(solver)

        by_lookup = {
            (row["timestep"], row["direction"], row["key"]): row["value"] for row in rows
        }
        assert by_lookup[(0, "input", "value")] == 10
        assert by_lookup[(0, "output", "value")] == 11
        assert by_lookup[(1, "input", "value")] == 20
        assert by_lookup[(1, "output", "value")] == 21

    def test_rows_are_ordered_by_timestep_then_component(self):
        """Test row ordering follows timestep order within each component."""
        solver = _build_two_step_solver()
        rows = history_to_rows(solver)

        timesteps = [row["timestep"] for row in rows if row["direction"] == "input"]
        assert timesteps == sorted(timesteps)

    def test_non_scalar_output_values_are_skipped(self):
        """Test list/array-valued outputs are omitted (would poison the CSV's dtype)."""
        solver = Solver({"a": AddOneWithProfile()})
        solver.set_boundary_input_series("a", "value", [10, 20])
        solver.run(time_vector=range(2))

        rows = history_to_rows(solver)
        keys_seen = {row["key"] for row in rows}

        assert "value" in keys_seen
        assert "profile" not in keys_seen
        # Only the scalar "value" output/input should remain (2 steps * 2 directions).
        assert len(rows) == 4


class TestHistoryToWideRows:
    """Tests for history_to_wide_rows."""

    def test_one_row_per_timestep_with_time_column(self):
        """Test rows are indexed by a single 'time' column, one row per timestep."""
        solver = _build_two_step_solver()
        rows, columns = history_to_wide_rows(solver)

        assert [row["time"] for row in rows] == [0, 1]
        assert set(columns) == {"a.value.in", "a.value.out"}

    def test_collision_between_input_and_output_key_names_is_disambiguated(self):
        """Test a component/key seen as both input and output gets .in/.out suffixed columns."""
        solver = _build_two_step_solver()
        rows, _ = history_to_wide_rows(solver)

        by_time = {row["time"]: row for row in rows}
        assert by_time[0]["a.value.in"] == 10
        assert by_time[0]["a.value.out"] == 11
        assert by_time[1]["a.value.in"] == 20
        assert by_time[1]["a.value.out"] == 21

    def test_unambiguous_component_key_gets_a_plain_column_name(self):
        """Test a component/key seen in only one direction keeps a plain 'component.key' name."""
        solver = Solver({"b": AddOne()})
        solver.set_boundary_input_series("b", "value", [5])
        solver.run(time_vector=range(1))
        # Only look at the output side to keep this component/key unambiguous:
        # reuse history_to_wide_rows but drop the input history to simulate a
        # component whose key is only ever an output.
        del solver.history["b"]["input"]
        solver.history["b"]["input"] = [{}]

        rows, columns = history_to_wide_rows(solver)

        assert columns == ["b.value"]
        assert rows[0]["b.value"] == 6

    def test_non_scalar_values_are_excluded_from_columns(self):
        """Test non-scalar outputs never appear as a wide-format column."""
        solver = Solver({"a": AddOneWithProfile()})
        solver.set_boundary_input_series("a", "value", [10, 20])
        solver.run(time_vector=range(2))

        _, columns = history_to_wide_rows(solver)

        assert not any("profile" in column for column in columns)


class TestSaveResultsCsv:
    """Tests for save_results_csv."""

    def test_writes_expected_header_and_row_count(self, tmp_path):
        """Test the CSV file has a 'time' column plus one row per timestep."""
        solver = _build_two_step_solver()
        csv_path = tmp_path / "subdir" / "results.csv"

        returned_path = save_results_csv(solver, csv_path)

        assert returned_path == csv_path
        assert csv_path.exists()
        with open(csv_path, newline="", encoding="utf-8") as file:
            reader = csv.DictReader(file)
            assert reader.fieldnames[0] == "time"
            assert set(reader.fieldnames) == {"time", "a.value.in", "a.value.out"}
            rows = list(reader)
        assert len(rows) == 2

    def test_creates_missing_parent_directories(self, tmp_path):
        """Test save_results_csv creates any missing parent directories."""
        csv_path = tmp_path / "a" / "b" / "c" / "results.csv"
        solver = _build_two_step_solver()

        save_results_csv(solver, csv_path)

        assert csv_path.exists()

    def test_written_values_round_trip_correctly(self, tmp_path):
        """Test values written to CSV match the solver's recorded history when parsed back."""
        solver = _build_two_step_solver()
        csv_path = tmp_path / "results.csv"
        save_results_csv(solver, csv_path)

        with open(csv_path, newline="", encoding="utf-8") as file:
            rows = list(csv.DictReader(file))

        output_values = {int(row["time"]): float(row["a.value.out"]) for row in rows}
        assert output_values == {0: 11.0, 1: 21.0}

    def test_extra_columns_are_appended(self, tmp_path):
        """Test extra_columns adds caller-supplied series not present in solver.history."""
        solver = _build_two_step_solver()
        csv_path = tmp_path / "results.csv"

        save_results_csv(solver, csv_path, extra_columns={"external.target": [100, 200]})

        with open(csv_path, newline="", encoding="utf-8") as file:
            reader = csv.DictReader(file)
            assert "external.target" in reader.fieldnames
            rows = list(reader)

        target_values = {int(row["time"]): float(row["external.target"]) for row in rows}
        assert target_values == {0: 100.0, 1: 200.0}
