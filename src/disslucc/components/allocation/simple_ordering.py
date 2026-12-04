"""
disslucc.allocation.simple_ordering
-----------------------------------
Discrete allocation by simple ordering. RASTER port of LuccME's
``AllocationDSimpleOrdering`` (``lua/AllocationDSimpleOrdering.lua``, LuccME 3.1),
used by Lab13.

There is no convergence loop: in each step every land-use class takes, in
the order of ``land_use_types``, the cells with the highest potential for it,
as many as its demand. ``max_difference`` only checks the result afterwards.
"""
from __future__ import annotations

import math
import warnings
from typing import cast

import numpy as np
from dissmodel.geo import SyncRasterModel

from ...protocols import DemandProtocol
from .clue_s_neigh_ordering import terrame_id_order
from .lua_sort import lua_sort_indices


class AllocationDSimpleOrdering(SyncRasterModel):
    """
    Algorithm (per step), as in the Lua
    -------------------------------------
    1. ``sim_use`` = each cell's current class (the first class whose array is 1).
    2. For each class ``lu`` in ``land_use_types`` order, except ``land_use_no_data``:

       a. candidates: cells not yet allocated in this step whose ``sim_use`` is
          not ``land_use_no_data``;
       b. sort them by ``<lu>_pot``, highest first;
       c. the first ``n`` take ``lu`` and leave the candidate set, where
          ``n = min(floor(demand), floor(n_candidates * cell_area), n_candidates)``;
       d. ``difference[lu] = demand - n * cell_area``.

    3. If ``sum(|difference|) > max_difference`` the step fails (LuccME calls
       ``os.exit()``; here a ``RuntimeError``). Otherwise each cell whose
       ``sim_use`` changed moves to it.

    Faithful to the Lua, including two details:

    * ``n`` counts **cells** against a demand in **area** units (the Lua loop
      ``while j <= dem[lu] and j <= trj_size * cellarea``). With ``cell_area = 1``
      (Lab13) the two are the same.
    * Cells whose current class is ``land_use_no_data`` never change, and no class
      is allocated to ``land_use_no_data`` itself.

    Ties in ``<lu>_pot``: LuccME sorts with a TerraME ``Trajectory``, i.e.
    Lua 5.3's ``table.sort(cells, greater)`` on the candidates in ``cs.cells``
    order -- a quicksort, not stable. The same algorithm is used here
    (``lua_sort``), on the candidates in ``cell_order`` (default: TerraME's,
    ``terrame_id_order``), so equal potentials come out as in TerraME. Lab10,
    whose neighbour shares have many ties, needs it; Lab11-Lab13 have none.
    If Lua would have drawn a clock-based pivot (very unbalanced partitions),
    the order cannot be reproduced -- not even by TerraME -- and a warning says so.
    """

    def setup(
        self,
        backend,
        demand: DemandProtocol,
        land_use_types: list[str],
        land_use_no_data: str | None = None,
        cell_area: float = 1.0,
        max_difference: float = 0.0,
        cell_order: np.ndarray | None = None,
    ) -> None:
        super().setup(backend)
        if land_use_no_data is not None and land_use_no_data not in land_use_types:
            raise ValueError(f"land_use_no_data {land_use_no_data!r} is not in land_use_types")
        self.demand = demand
        self.land_use_types = land_use_types
        self.land_use_no_data = land_use_no_data
        self.cell_area = cell_area
        self.max_difference = max_difference
        self.cell_order = None if cell_order is None else np.asarray(cell_order, dtype=np.int64)
        # No convergence loop: nothing to count. Kept so the step record has
        # the same attributes as the other allocations.
        self.iterations_per_step: list[int] = []
        # sum(|demand - allocated area|) of each step, the value LuccME tests
        # against maxDifference.
        self.difference_per_step: list[float] = []

    def _mask(self) -> np.ndarray:
        arr = self.backend.arrays.get("mask", np.ones(self.shape, dtype=bool))
        return cast(np.ndarray, arr.astype(bool))

    def execute(self) -> None:
        lu_types = self.land_use_types
        # cs.cells order: the order the Lua's Trajectory receives the candidates in
        cells = self.cell_order if self.cell_order is not None else terrame_id_order(self._mask())

        # Current class: the first class equal to 1 (LuccME's currentUse);
        # -1 for a cell with none.
        lu_matrix = np.stack([self.backend.get(lu).ravel()[cells] for lu in lu_types], axis=1)
        is_one = lu_matrix == 1
        current = np.where(is_one.any(axis=1), np.argmax(is_one, axis=1), -1)

        no_data = lu_types.index(self.land_use_no_data) if self.land_use_no_data is not None else -2
        sim = current.copy()
        free = sim != no_data  # not allocated in this step, not no-data

        total_diff = 0.0
        for j, lu in enumerate(lu_types):
            if j == no_data:
                continue
            idx = np.flatnonzero(free)
            dem = float(self.demand.get_current_lu_demand(j))
            n = max(0, min(math.floor(dem), math.floor(idx.size * self.cell_area), idx.size))
            if n:
                pot = self.backend.get(lu + "_pot").ravel()[cells[idx]].astype(np.float64)
                order, randomized = lua_sort_indices(pot.tolist())
                if randomized:
                    warnings.warn(
                        f"step {int(self.env.now())}, class {lu!r}: Lua 5.3 would draw a clock-based pivot "
                        "here; cells with equal potentials may not come out as in TerraME",
                        RuntimeWarning, stacklevel=2,
                    )
                chosen = idx[np.asarray(order[:n], dtype=np.int64)]
                sim[chosen] = j
                free[chosen] = False
            total_diff += abs(dem - n * self.cell_area)

        self.difference_per_step.append(total_diff)
        if total_diff > self.max_difference:
            raise RuntimeError(
                f"Demand not allocated at step {int(self.env.now())}: "
                f"sum of |demand - allocated| = {total_diff:g} > max_difference = {self.max_difference:g}"
            )

        changed = sim != current
        for j, lu in enumerate(lu_types):
            arr = self.backend.get(lu)
            flat = arr.ravel().copy()
            sel = cells[changed]
            # LuccME's changeUse: the old class goes to 0, the new one to 1.
            flat[sel] = np.where(sim[changed] == j, 1, np.where(current[changed] == j, 0, flat[sel]))
            self.backend.arrays[lu] = flat.reshape(arr.shape).astype(arr.dtype, copy=False)
