"""
disslucc.potential.neighbourhood
--------------------------------
TerraME's default neighbourhood, as LuccME's discrete potentials use it
(``cs:createNeighborhood()`` with no arguments): the 8 Moore neighbours, the
cell itself excluded, and only cells that exist -- a cell outside the cellular
space is not a neighbour, so a border cell has fewer than 8.

Confirmed by the Lab12 golden: border cells show shares like k/3 and k/5.
"""
from __future__ import annotations

import numpy as np
from dissmodel.geo import RasterBackend

MOORE = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]


def neighbour_counts(is_class: np.ndarray, exists: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """``(numNeigh, totalNeigh)`` per cell: existing neighbours in the class, and existing neighbours."""
    exists = np.asarray(exists, dtype=bool)
    in_class = exists & (np.asarray(is_class) == 1)
    num = np.zeros(exists.shape, dtype=np.int64)
    total = np.zeros(exists.shape, dtype=np.int64)
    for dr, dc in MOORE:
        num += RasterBackend.shift2d(in_class, dr, dc)
        total += RasterBackend.shift2d(exists, dr, dc)
    return num, total


def neighbour_share(is_class: np.ndarray, exists: np.ndarray) -> np.ndarray:
    """``numNeigh / totalNeigh``; 0 for a cell with no neighbour."""
    num, total = neighbour_counts(is_class, exists)
    return np.where(total > 0, num / np.where(total > 0, total, 1), 0.0)
