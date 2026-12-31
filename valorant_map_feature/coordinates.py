"""Coordinate conversion helpers."""

from __future__ import annotations

import re

from .models import GridDefinition


_GRID_CELL = re.compile(r"^([A-Z]+)([1-9][0-9]*)$", re.IGNORECASE)


def grid_cell_center(cell: str, grid: GridDefinition) -> tuple[float, float]:
    """Convert a 1-based letter/number grid cell to its normalized center.

    Grid coordinates use the conventional top-left origin. This is an
    approximation to the center of a cell, not a game-world calibration.
    """

    if not isinstance(cell, str):
        raise ValueError("cell must be a string such as C7")
    match = _GRID_CELL.fullmatch(cell.strip())
    if match is None:
        raise ValueError("cell must use letters followed by a positive row number")

    column = 0
    for character in match.group(1).upper():
        column = column * 26 + ord(character) - ord("A") + 1
    row = int(match.group(2))
    if column > grid.columns or row > grid.rows:
        raise ValueError(f"cell {cell!r} is outside the configured grid for {grid.map_id}")

    return (column - 0.5) / grid.columns, (row - 0.5) / grid.rows