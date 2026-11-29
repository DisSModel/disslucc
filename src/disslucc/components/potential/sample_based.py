"""
disslucc.potential.sample_based
-------------------------------
RASTER ports of LuccME's ``PotentialDSampleBased`` (Lab18) and
``PotentialCSampleBased`` (Lab09) -- ``lua/Potential{D,C}SampleBased.lua``,
LuccME 3.1. The two Lua files differ only in which cells form the sample and
in ``modify`` (see the classes).

For each class ``lu`` of a region, the *sample* is the region's cells currently
in ``lu``; every cell then gets a potential by how much it looks like the
sample:

* ``attributes_perc`` (continuous drivers): the cell's value must lie within the
  sample's [min, max]; its score for the driver is
  ``|1 - |avg - x| / avg|`` (``avg`` <= 0: divided by 0.1 instead);
* ``attributes_class`` (categorical drivers): the cell's value must be one of
  the values seen in the sample;
* ``pot = min(mean of the positive scores, 1)`` if every test passes, else 0.

Kept as in the Lua (all exercised or checked against it):

* ``avg`` is the sample sum divided by ``n + 1`` (``countSample`` starts at 1);
* an empty sample has min = 1e9, max = -1e9: no cell passes;
* with no positive score (no ``attributes_perc``, or every score exactly 0) the
  mean is 0/0 = NaN, and ``NaN <= 1`` is false, so the potential is **1**;
* the categorical values are kept in the order first seen in ``cs.cells`` and
  only the first 75 are checked (the Lua preallocates 75 tables);
* a class with no attributes gets 0 on the region's cells; the scores are
  written to **every** cell, not only the region's (with several regions, the
  last region's values stand), as the Lua's loop over ``cs.cells`` does.
"""
from __future__ import annotations

import numpy as np
from dissmodel.geo import SyncRasterModel

from ...schemas import SampleBasedSpec

MAX_CLASS_VALUES = 75  # the Lua's preallocated `values` tables
ZERO_AVG_DIVISOR = 0.1  # the Lua's `000000000000000000.1`


def sample_based_potential(
    spec: SampleBasedSpec,
    sample: np.ndarray,
    cells: np.ndarray,
    get,
) -> np.ndarray | None:
    """The potential of one class on ``cells`` (flat indices in ``cs.cells`` order), or ``None``.

    ``sample``: flat indices of the sample's cells, also in ``cs.cells`` order;
    ``get(name)``: a driver as a flat array. ``None`` when the class has no
    attribute (the Lua then leaves the potential alone; the caller writes 0 on
    the region's cells).
    """
    if not spec.attributes_perc and not spec.attributes_class:
        return None
    n = sample.size
    ok = np.ones(cells.size, dtype=bool)
    score_sum = np.zeros(cells.size)
    score_count = np.zeros(cells.size, dtype=np.int64)

    for attr in spec.attributes_perc:
        x_all = np.asarray(get(attr), dtype=np.float64)
        s = x_all[sample]
        lo = s.min() if n else 1e9
        hi = s.max() if n else -1e9
        avg = s.sum() / (n + 1)
        x = x_all[cells]
        ok &= (x >= lo) & (x <= hi)
        score = np.abs(1.0 - np.abs(avg - x) / (avg if avg > 0 else ZERO_AVG_DIVISOR))
        positive = score > 0
        score_sum += np.where(positive, score, 0.0)
        score_count += positive

    for attr in spec.attributes_class:
        x_all = np.asarray(get(attr))
        seen = list(dict.fromkeys(x_all[sample].tolist()))[:MAX_CLASS_VALUES]
        ok &= np.isin(x_all[cells], seen)

    with np.errstate(divide="ignore", invalid="ignore"):
        mean = score_sum / score_count  # 0/0 = NaN where no score is positive
    capped = np.where(mean <= 1, mean, 1.0)  # NaN <= 1 is False -> 1, as in Lua
    return np.where(ok, capped, 0.0)


class PotentialDSampleBased(SyncRasterModel):
    """
    LuccME's ``PotentialDSampleBased`` (Lab18): the sample is the region's cells
    with ``<lu> == 1``. ``modify`` does nothing, as in the Lua (the discrete
    allocations never call it).

    Arrays written: ``<lu>_pot``. Cells are the ``mask_attr`` array (all cells
    when absent), in ``cs.cells`` order (``cell_order``, default
    ``terrame_id_order``); the order only decides which 75 categorical values
    are kept.
    """

    def setup(
        self,
        backend,
        potential_data: list[list[SampleBasedSpec]],
        land_use_types: list[str],
        region_attr: str = "region",
        mask_attr: str = "mask",
        cell_order: np.ndarray | None = None,
    ) -> None:
        super().setup(backend)
        for r_idx, region_specs in enumerate(potential_data):
            if len(region_specs) != len(land_use_types):
                raise ValueError(
                    f"region {r_idx + 1}: {len(region_specs)} specs for {len(land_use_types)} land use types"
                )
        self.potential_data = potential_data
        self.land_use_types = land_use_types
        self.region_attr = region_attr
        self.mask_attr = mask_attr
        self.cell_order = None if cell_order is None else np.asarray(cell_order, dtype=np.int64)
        if region_attr not in self.backend.arrays:
            self.backend.set(region_attr, np.ones(self.shape, dtype=np.int32))
        for lu in land_use_types:
            self.backend.set(lu + "_pot", np.zeros(self.shape, dtype=np.float64))

    def in_sample(self, lu_values: np.ndarray, spec: SampleBasedSpec) -> np.ndarray:
        """Which cells of the class form the sample (the one line the two Lua files differ in)."""
        return np.asarray(lu_values == 1)

    def _cells(self) -> np.ndarray:
        from ..allocation.clue_s_neigh_ordering import terrame_id_order

        if self.cell_order is not None:
            return self.cell_order
        exists = self.backend.arrays.get(self.mask_attr, np.ones(self.shape, dtype=bool)).astype(bool)
        return terrame_id_order(exists)

    def execute(self) -> None:
        for r_idx in range(len(self.potential_data)):
            for lu_idx in range(len(self.land_use_types)):
                self._compute_potential(r_idx + 1, lu_idx)

    def _compute_potential(self, r_number: int, lu_idx: int) -> None:
        lu = self.land_use_types[lu_idx]
        spec = self.potential_data[r_number - 1][lu_idx]
        cells = self._cells()
        region = self.backend.get(self.region_attr).ravel()[cells] == r_number
        if not region.any():
            raise ValueError(f"Region {r_number} is not set into database.")
        lu_flat = self.backend.get(lu).ravel()
        sample = cells[region & self.in_sample(lu_flat[cells], spec)]
        pot = self.backend.get(lu + "_pot").astype(np.float64).ravel()
        value = sample_based_potential(spec, sample, cells, lambda name: self.backend.get(name).ravel())
        if value is None:
            pot[cells[region]] = 0.0
        else:
            pot[cells] = value
        self.backend.arrays[lu + "_pot"] = pot.reshape(self.shape)

    def modify(self, r_number: int, lu_idx: int, direction: int) -> None:
        """No-op, as LuccME's PotentialDSampleBased.modify."""


class PotentialCSampleBased(PotentialDSampleBased):
    """
    LuccME's ``PotentialCSampleBased`` (Lab09): the sample is the region's cells
    with ``<lu> >= cell_use_percentage / 100``. ``modify`` -- called by the
    continuous allocations -- adds ``0.1 * direction`` to the class's potential
    on every cell, as the Lua does (without recomputing it).
    """

    def in_sample(self, lu_values: np.ndarray, spec: SampleBasedSpec) -> np.ndarray:
        return np.asarray(lu_values >= spec.cell_use_percentage / 100)

    def modify(self, r_number: int, lu_idx: int, direction: int) -> None:
        lu = self.land_use_types[lu_idx]
        pot = self.backend.get(lu + "_pot").astype(np.float64).ravel()
        cells = self._cells()
        pot[cells] += 0.1 * direction
        self.backend.arrays[lu + "_pot"] = pot.reshape(self.shape)
