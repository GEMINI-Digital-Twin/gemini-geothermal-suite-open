"""Export a :class:`~gemini_simulator.solver.Solver` run's history to CSV.

Decouples *producing* simulation results from *consuming* them (e.g. for
plotting, see ``simulator_examples/plot_results.py``): any
``gemini_simulator`` project -- regardless of which components or
boundary inputs it declares -- can have its full input/output time
history flattened into one tidy table and written to CSV with the same
two function calls. Nothing here is specific to any one project; it
only ever reads ``solver.history``, which every
:class:`~gemini_simulator.solver.Solver` run populates generically.

The CSV is written *wide*, one row per timestep with a single ``time``
column followed by one column per recorded ``component.key`` series
(mirroring the single-time-column format used by reference pollux-model
time-profile CSVs), rather than long/tidy with repeated timestep rows --
this makes it directly comparable/diffable against such reference runs
and immediately plottable/spreadsheet-friendly without a pivot step.
"""

import csv


def history_to_rows(solver):
    """Flatten ``solver.history`` into a list of long-format row dicts.

    Each row is one ``(timestep, component, direction, key)`` -> value
    observation, with columns ``timestep``, ``component``, ``direction``
    (``"input"`` or ``"output"``), ``key``, and ``value``. This is an
    intermediate representation (see :func:`history_to_wide_rows` for
    the format actually written to CSV) that needs no prior knowledge of
    which components or keys a given project defines, so it works
    unmodified for any project JSON, now or in the future.

    Only *scalar* values (``int``/``float``/``bool``/``numpy`` scalar,
    or anything accepted by Python's ``float()``) are recorded. Some
    components report non-scalar outputs per timestep (e.g.
    ``bhe_geoloop``'s depth-profile arrays, one vector of values along
    the borehole per step) -- these don't fit a single ``value`` column
    in this long/tidy scalar-time-series schema, and writing their
    ``repr()`` as a CSV string would poison the whole ``value`` column's
    dtype on read-back (forcing every other, genuinely scalar series to
    be parsed as strings too). Such keys are silently skipped here; use
    ``solver.history`` directly to inspect them instead.

    Parameters
    ----------
    solver: gemini_simulator.solver.Solver
        A solver that has already been run (i.e. ``solver.run(...)`` has
        been called at least once, so ``solver.history`` is populated).

    Returns
    -------
    list[dict]
        Row dicts, ordered by timestep, then component (in
        ``solver.history``'s own iteration order), then direction
        (``"input"`` before ``"output"``), then key (sorted, for
        deterministic output).
    """
    rows = []
    for component_name, directions in solver.history.items():
        for direction in ("input", "output"):
            snapshots = directions[direction]
            for timestep, snapshot in enumerate(snapshots):
                for key in sorted(snapshot):
                    value = snapshot[key]
                    if not _is_scalar(value):
                        continue
                    rows.append(
                        {
                            "timestep": timestep,
                            "component": component_name,
                            "direction": direction,
                            "key": key,
                            "value": value,
                        }
                    )
    return rows


def _is_scalar(value):
    """Return whether ``value`` is a plain scalar (not a list/tuple/array/dict/...)."""
    try:
        float(value)
    except (TypeError, ValueError):
        return False
    return True


def _column_name(component, key, direction, directions_seen):
    """Return the wide CSV column name for one ``(component, key, direction)`` series.

    Normally just ``"component.key"``. Some components report the same
    key name as both an input and an output (e.g. a boundary input that
    is also echoed back as an output) with genuinely different values --
    ``directions_seen`` records, per ``(component, key)``, which
    direction(s) were actually observed; when both were, the column name
    is disambiguated with a ``.in``/``.out`` suffix instead of silently
    overwriting one with the other.
    """
    if len(directions_seen[(component, key)]) > 1:
        suffix = "in" if direction == "input" else "out"
        return f"{component}.{key}.{suffix}"
    return f"{component}.{key}"


def history_to_wide_rows(solver):
    """Pivot ``solver.history`` into wide per-timestep row dicts with a single time column.

    Parameters
    ----------
    solver: gemini_simulator.solver.Solver
        A solver that has already been run.

    Returns
    -------
    tuple[list[dict], list[str]]
        ``(rows, columns)`` where ``rows`` is one dict per timestep
        (keys: ``"time"`` plus every entry of ``columns``, each a
        recorded scalar value, or ``""`` if that series has no
        observation at that timestep), and ``columns`` is the sorted
        list of ``"component.key"`` series names (see
        :func:`_column_name` for how collisions between an input and an
        output sharing the same component/key name are disambiguated).
    """
    long_rows = history_to_rows(solver)

    directions_seen = {}
    for row in long_rows:
        directions_seen.setdefault((row["component"], row["key"]), set()).add(row["direction"])

    by_timestep = {}
    for row in long_rows:
        column = _column_name(row["component"], row["key"], row["direction"], directions_seen)
        by_timestep.setdefault(row["timestep"], {})[column] = row["value"]

    columns = sorted({column for values in by_timestep.values() for column in values})

    rows = []
    for timestep in sorted(by_timestep):
        row = {"time": timestep}
        values = by_timestep[timestep]
        for column in columns:
            row[column] = values.get(column, "")
        rows.append(row)

    return rows, columns


def save_results_csv(solver, path, extra_columns=None):
    """Write ``solver``'s full recorded history to a wide-format CSV file.

    Parameters
    ----------
    solver: gemini_simulator.solver.Solver
        A solver that has already been run.
    path: str or pathlib.Path
        Destination CSV file path. Parent directory is created if it
        does not already exist.
    extra_columns: dict[str, Sequence], optional
        Additional ``{column_name: values}`` series to append, one
        value per timestep (``values[t]`` for timestep ``t``), for data
        that isn't part of ``solver.history`` -- e.g. an external target/
        reference profile a run script wants alongside the simulated
        series for plotting/comparison. Still fully generic: this
        function has no built-in knowledge of what any such column
        means, it just writes whatever the caller supplies.

    Notes
    -----
    The written CSV has one row per timestep, with a single ``time``
    column followed by one column per recorded ``"component.key"``
    series (see :func:`history_to_wide_rows`), plus any ``extra_columns``
    -- the same single-time-column layout used by reference pollux-model
    time-profile CSVs, rather than a long/tidy table with repeated
    timestep rows.
    """
    rows, columns = history_to_wide_rows(solver)

    if extra_columns:
        for name, values in extra_columns.items():
            columns = [*columns, name]
            for row in rows:
                row[name] = values[row["time"]]

    path = _as_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    with open(path, "w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=["time", *columns])
        writer.writeheader()
        writer.writerows(rows)

    return path


def _as_path(path):
    """Return ``path`` as a :class:`pathlib.Path` (accepts str or Path)."""
    from pathlib import Path

    return path if hasattr(path, "parent") else Path(path)
