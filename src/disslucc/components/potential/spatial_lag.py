"""
disslucc.components.potential.spatial_lag
-----------------------------------------
Port of LuccME's ``PotentialCSpatialLagRegression`` (TerraME, LuccME 3.1,
commit 6244dd4 — ``luccme/lua/PotentialCSpatialLagRegression.lua``), raster
only. Used by LuccME-BR (Bezerra et al. 2022) for every class.

For each class, in every cell of a region::

    Y      = mean of the class share over the cell and its Moore neighbours,
             each share divided by (1 - no-data share); neighbours that are
             all no-data left out
    reg    = newconst + Σ beta·x + ro·Y            (log10 space if is_log)
    limit  = const    + Σ beta·x + ro·Y
    reg    = 1 if limit > max_reg, 0 if limit < min_reg
    reg    = reg · (1 - no-data share)
    pot    = reg - past share

Quirks of the original, kept on purpose:
- the clip tests ``limit`` (built with ``const``) but writes 1 or 0, not
  ``max_reg`` / ``min_reg`` — exercised by the goldens;
- ``adapt_constants`` writes the adapted constant back into ``const``, so the
  adaptation accumulates year after year — the goldens reject the other reading;
- a cell with no neighbour at all gets Y = 0, not its own share — no cell of
  csAC is isolated; checked against the Lua itself instead.

Validated against the LuccME goldens of lab03 and lab06 (2008–2014, every
cell, |Δ| < 1e-10: tests/test_spatial_lag_golden.py) and against the original
Lua function run with lupa, log-transformed classes, isolated and all-no-data
cells included (tests/test_lua_differential.py).
"""

from __future__ import annotations

import math

import numpy as np
from dissmodel.geo import RasterBackend, SyncRasterModel

from ...protocols import DemandProtocol
from ...schemas import SpatialLagMixSpec, SpatialLagRegressionSpec

MOORE = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]
LOG_OFFSET = 0.0001  # LuccME's "ANAP" offset for log-transformed classes
CONST_CHANGE = 0.1  # LuccME's constChange: the allocation's step on newconst


def spatial_lag_regression(
    spec: SpatialLagRegressionSpec,
    past: np.ndarray,
    drivers: dict[str, np.ndarray],
    valid: np.ndarray,
    no_data: np.ndarray | None = None,
    newconst: float | None = None,
    alternative: tuple[np.ndarray, np.ndarray] | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """``(reg, pot)`` of one class, on every cell (callers apply the region mask).

    ``past``: share of the class at the start of the step; ``valid``: cells
    that exist (LuccME cells); ``no_data``: share of the no-data class, or
    None; ``newconst``: defaults to ``spec.const``; ``alternative``: ``(active,
    value)`` -- where ``active`` and ``value`` differs from the regression,
    both the regression and its limit become ``value`` before the log
    back-transform and the clip (the Mix's ``roadsModel``).
    """
    past = np.asarray(past, dtype=np.float64)
    valid = np.asarray(valid, dtype=bool)
    nd = np.zeros_like(past) if no_data is None else np.asarray(no_data, dtype=np.float64)
    newconst = spec.const if newconst is None else newconst

    with np.errstate(divide="ignore", invalid="ignore"):
        scaled = np.where(nd != 1, past / (1 - nd), past)
    eligible = valid & (nd < 1)

    neigh_sum = np.zeros_like(past)
    count = np.zeros(past.shape, dtype=np.int64)
    exists = np.zeros(past.shape, dtype=np.int64)
    for dr, dc in MOORE:
        e = RasterBackend.shift2d(eligible, dr, dc)
        neigh_sum += np.where(e, RasterBackend.shift2d(scaled, dr, dc), 0.0)
        count += e
        exists += RasterBackend.shift2d(valid, dr, dc)

    y = np.where(count > 0, (scaled + neigh_sum) / (count + 1), np.where(exists > 0, scaled, 0.0))
    if spec.is_log:
        y = np.log10(y + LOG_OFFSET)
    y = y * spec.ro

    x = np.zeros_like(past)
    for name, beta in spec.betas.items():
        x = x + beta * np.asarray(drivers[name], dtype=np.float64)

    reg = newconst + x + y
    limit = spec.const + x + y
    if alternative is not None:
        active, value = alternative
        swap = np.asarray(active, dtype=bool) & (value != reg)
        reg = np.where(swap, value, reg)
        limit = np.where(swap, value, limit)
    if spec.is_log:
        reg = 10.0**reg - LOG_OFFSET
        limit = 10.0**limit - LOG_OFFSET
    reg = np.where(limit > spec.max_reg, 1.0, reg)
    reg = np.where(limit < spec.min_reg, 0.0, reg)
    reg = reg * (1 - nd)
    return reg, reg - past


class PotentialSpatialLagRegression(SyncRasterModel):
    """Potential by spatial-lag regression — interface of ``PotentialLinearRegression``.

    Arrays in the backend: the land uses, their ``<lu>_past`` (kept by
    ``SyncRasterModel``), the drivers named in the betas, ``region_attr``
    (default: all cells in region 1) and ``mask`` (cells that exist).
    Writes ``<lu>_pot`` and ``<lu>_reg``.
    """

    def setup(
        self,
        backend,
        potential_data: list[list[SpatialLagRegressionSpec]],
        demand: DemandProtocol,
        land_use_types: list[str],
        land_use_no_data: str | None = None,
        region_attr: str = "region",
        mask_attr: str = "mask",
    ) -> None:
        super().setup(backend)
        self.potential_data = potential_data
        self.demand = demand
        self.land_use_types = land_use_types
        self.land_use_no_data = land_use_no_data
        self.region_attr = region_attr
        self.mask_attr = mask_attr

        if region_attr not in self.backend.arrays:
            self.backend.set(region_attr, np.ones(self.shape, dtype=np.int32))
        if mask_attr not in self.backend.arrays:
            self.backend.set(mask_attr, np.ones(self.shape, dtype=np.float32))
        for region in self.potential_data:
            for spec in region:
                spec.newconst = spec.const
        for lu in self.land_use_types:
            self.backend.set(lu + "_pot", np.zeros(self.shape, dtype=np.float64))
            self.backend.set(lu + "_reg", np.zeros(self.shape, dtype=np.float64))

    def execute(self) -> None:
        step = int(self.env.now())
        for r_idx, region in enumerate(self.potential_data):
            for spec in region:
                spec.newconst = spec.const
            if step > 0:
                self.adapt_constants(r_idx + 1)
            for lu_idx in range(len(self.land_use_types)):
                self.compute_potential(r_idx + 1, lu_idx)

    def adapt_constants(self, r_number: int) -> None:
        """LuccME ``adaptRegressionConstants``: const += 0.01 · relative change of demand."""
        for lu_idx, spec in enumerate(self.potential_data[r_number - 1]):
            curr = self.demand.get_current_lu_demand(lu_idx)
            prev = self.demand.get_previous_lu_demand(lu_idx)
            plus = 0.01 * ((curr - prev) / prev)
            spec.newconst = spec.const
            if spec.is_log:
                unlog = 10**spec.newconst + plus
                if unlog != 0:
                    spec.newconst = math.log10(unlog)
            else:
                spec.newconst = spec.newconst + plus
            spec.const = spec.newconst

    def compute_potential(self, r_number: int, lu_idx: int) -> None:
        lu = self.land_use_types[lu_idx]
        spec = self.potential_data[r_number - 1][lu_idx]
        in_region = self.backend.get(self.region_attr) == r_number
        drivers = {name: self.backend.get(name) for name in spec.betas}
        no_data = self.backend.get(self.land_use_no_data) if self.land_use_no_data else None
        reg, pot = spatial_lag_regression(
            spec,
            self.backend.get(lu + "_past"),
            drivers,
            self.backend.get(self.mask_attr) > 0,
            no_data,
            spec.newconst,
        )
        self.backend.arrays[lu + "_reg"] = np.where(in_region, reg, self.backend.get(lu + "_reg"))
        self.backend.arrays[lu + "_pot"] = np.where(in_region, pot, self.backend.get(lu + "_pot"))

    def modify_driver(self, attr_protection: str, rate: float) -> None:
        """LuccME ``modifyDriver``: scale the protection driver's beta in every regression.

        Called by the saturation allocation when it has not converged after half
        its iterations. As in the Lua, only the first class is recomputed: the loop
        meant to find the complementary class shadows its own variable and always
        stops at index 1. Not exercised by the lab03/lab06 goldens.
        """
        for r_idx, region in enumerate(self.potential_data):
            for spec in region:
                if attr_protection in spec.betas:
                    spec.betas[attr_protection] *= rate
            self.compute_potential(r_idx + 1, 0)

    def modify(self, r_number: int, lu_idx: int, direction: int) -> None:
        """LuccME ``modify``: the allocation moves newconst by ±constChange and recomputes."""
        spec = self.potential_data[r_number - 1][lu_idx]
        if spec.is_log:
            unlog = 10**spec.newconst + CONST_CHANGE * direction
            if unlog != 0:
                spec.newconst = math.log10(unlog)
        else:
            spec.newconst = spec.newconst + CONST_CHANGE * direction
        self.compute_potential(r_number, lu_idx)


class PotentialCSpatialLagLinearRegressionMix(PotentialSpatialLagRegression):
    """
    RASTER port of LuccME's ``PotentialCSpatialLagLinearRegressionMix``
    (``lua/PotentialCSpatialLagLinearRegressionMix.lua``), used by Lab08.

    ``PotentialSpatialLagRegression`` plus, per class, an optional
    ``roads_model`` (``RoadsModelSpec``). In each cell, at time ``t``::

        roads = roads.const + sum(beta * x)          # no spatial lag
        if t < alternate_model + 3:  use roads       # still in a 3-year window
        if t == alternate_model + 3: alternate_model = 0
        if any attr dropped (change < 0) or rose (change > 0) by more than
           |change| since the previous step: alternate_model = t; use roads
        else: keep the spatial-lag regression

    ``roads`` replaces both the regression and its limit before the log
    back-transform and the clip, as in the Lua.

    Kept as in the Lua:

    * ``t`` is LuccME's event time, the **year** (``start_year`` + steps), not
      the step number. ``alternate_model`` starts at 0 in every cell (the Lua's
      ``verify``), so a model whose times are below 3 is in the window from the
      start;
    * every cell is in region 1 (the Lua's ``verify`` sets ``cell.region = 1``),
      whatever ``region_attr`` holds;
    * "since the previous step": ``cell.past[attr]`` is the value at the last
      ``synchronize``, which ``AllocationCClueLike`` does once per step. Here,
      the attribute's value seen in the previous step (no change in the first).

    In Lab08 nothing changes the drivers (no ``updateYears``), so the roads
    model never switches there; ``tests/test_potential_spatial_lag_mix.py``
    exercises it.
    """

    def setup(  # type: ignore[override]
        self,
        backend,
        potential_data: list[list[SpatialLagMixSpec]],
        demand: DemandProtocol,
        land_use_types: list[str],
        land_use_no_data: str | None = None,
        region_attr: str = "region",
        mask_attr: str = "mask",
        *,
        start_year: float | None = None,
    ) -> None:
        if start_year is None:
            raise TypeError("start_year is required: LuccME's startTime, the year of the first step")
        super().setup(backend, potential_data, demand, land_use_types, land_use_no_data,  # type: ignore[arg-type]
                      region_attr, mask_attr)
        self.start_year = start_year
        # The Lua's verify: every cell in region 1 (kept apart from the shared region array).
        self.region_attr = "_mix_region"
        self.backend.set(self.region_attr, np.ones(self.shape, dtype=np.int32))
        self.alternate_model = np.zeros(self.shape, dtype=np.float64)
        attrs = sorted({a for region in potential_data for spec in region if spec.roads_model
                        for a in spec.roads_model.attrs})
        self._attr_past = {a: np.asarray(self.backend.get(a), dtype=np.float64).copy() for a in attrs}
        self._attr_seen: dict[str, np.ndarray] | None = None

    def time(self) -> float:
        """LuccME's event time: ``start_year`` plus the steps run so far."""
        return float(self.start_year + (self.env.now() - self.env.start_time))

    def execute(self) -> None:
        # cell.past[attr]: the value from the previous step (first step: no change).
        if self._attr_seen is not None:
            self._attr_past = self._attr_seen
        super().execute()
        self._attr_seen = {a: np.asarray(self.backend.get(a), dtype=np.float64).copy() for a in self._attr_past}

    def _roads(self, roads) -> tuple[np.ndarray, np.ndarray]:
        """``(active, value)`` of the roads model; updates ``alternate_model`` as the Lua does."""
        t = self.time()
        value = np.full(self.shape, float(roads.const))
        for var, beta in roads.betas.items():
            value = value + beta * np.asarray(self.backend.get(var), dtype=np.float64)
        in_window = t < self.alternate_model + 3
        self.alternate_model = np.where(~in_window & (t == self.alternate_model + 3), 0.0, self.alternate_model)
        triggered = np.zeros(self.shape, dtype=bool)
        for attr in roads.attrs:
            diff = np.asarray(self.backend.get(attr), dtype=np.float64) - self._attr_past[attr]
            triggered |= ((roads.change < 0) & (diff < 0) & (diff < roads.change)) | \
                         ((roads.change > 0) & (diff > 0) & (diff > roads.change))
        triggered &= ~in_window
        self.alternate_model = np.where(triggered, t, self.alternate_model)
        return in_window | triggered, value

    def compute_potential(self, r_number: int, lu_idx: int) -> None:
        lu = self.land_use_types[lu_idx]
        spec = self.potential_data[r_number - 1][lu_idx]
        assert isinstance(spec, SpatialLagMixSpec)
        in_region = self.backend.get(self.region_attr) == r_number
        if not in_region.any():
            raise ValueError(f"Region {r_number} is not set into database.")
        drivers = {name: self.backend.get(name) for name in spec.betas}
        no_data = self.backend.get(self.land_use_no_data) if self.land_use_no_data else None
        alternative = self._roads(spec.roads_model) if spec.roads_model is not None else None
        reg, pot = spatial_lag_regression(
            spec,
            self.backend.get(lu + "_past"),
            drivers,
            self.backend.get(self.mask_attr) > 0,
            no_data,
            spec.newconst,
            alternative,
        )
        self.backend.arrays[lu + "_reg"] = np.where(in_region, reg, self.backend.get(lu + "_reg"))
        self.backend.arrays[lu + "_pot"] = np.where(in_region, pot, self.backend.get(lu + "_pot"))
