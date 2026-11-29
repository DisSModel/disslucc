"""
disslucc.potential.logistic
------------------------------
Potential via logistic regression -- discrete CLUE-S. RASTER port of
disslucc_discrete.components.potential.vector.logistic_regression (only
vector exists in the original repository -- this raster version is
new, written following the same mask/backend pattern as
potential/linear.py, not a literal translation like the modules
"faithful to main").

Verburg et al. (2002). For each cell and each land use:

    z    = const + sum(beta_k * driver_k)
    prob = sigmoid(z)
    pot  = prob + elasticity * I(cell is already this class)

Elasticity reinforces the cell's current use -- the higher it is, the
more "locked in" the pixel stays in its current class (spatial
lock-in).
"""
from __future__ import annotations

import numpy as np
from dissmodel.geo import SyncRasterModel
from scipy.special import expit

from ...schemas import LogisticRegressionSpec, NeighAttractSpec
from .neighbourhood import neighbour_counts


class PotentialDLogisticRegression(SyncRasterModel):
    """
    Arrays written
    ---------------
    <lu>_reg : raw logistic probability (no elasticity)
    <lu>_pot : prob + elasticity -- what Allocation reads

    Note: doesn't implement .modify() -- the discrete algorithm
    (CLUE-S) doesn't use per-potential elasticity feedback like
    continuous CLUE; it adjusts a global correction vector (iter_vec)
    in allocation/clue_s.py instead. PotentialProtocol.modify() goes
    unused here, same as in the original vector version.
    """

    def setup(
        self,
        backend,
        potential_data: list[list[LogisticRegressionSpec]],
        land_use_types: list[str],
        region_attr: str = "region",
    ) -> None:
        super().setup(backend)
        self.potential_data = potential_data
        self.land_use_types = land_use_types
        self.region_attr = region_attr

        if region_attr not in self.backend.arrays:
            self.backend.set(region_attr, np.ones(self.shape, dtype=np.int32))

        for lu in land_use_types:
            self.backend.set(lu + "_reg", np.zeros(self.shape, dtype=np.float32))
            self.backend.set(lu + "_pot", np.zeros(self.shape, dtype=np.float32))

    def execute(self) -> None:
        for r_idx, region_specs in enumerate(self.potential_data):
            r_number = r_idx + 1
            mask = self.backend.get(self.region_attr) == r_number
            for lu_idx, spec in enumerate(region_specs):
                self._compute_potential(mask, lu_idx, spec)

    def _compute_potential(self, mask: np.ndarray, lu_idx: int, spec: LogisticRegressionSpec) -> None:
        lu = self.land_use_types[lu_idx]

        z = np.full(self.shape, spec.const, dtype=np.float32)
        for col, beta in spec.betas.items():
            z = z + beta * self.backend.get(col).astype(np.float32)

        # scipy.special.expit is the standard, numerically stable sigmoid
        # (no manual overflow clipping needed -- it handles extreme z from
        # cells outside the mask, e.g. nodata=-1, without over/underflow).
        prob = expit(z)
        elas = np.where(self.backend.get(lu) == 1, spec.elasticity, 0.0).astype(np.float32)
        pot = prob + elas

        self.backend.arrays[lu + "_reg"] = np.where(mask, prob, self.backend.get(lu + "_reg"))
        self.backend.arrays[lu + "_pot"] = np.where(mask, pot, self.backend.get(lu + "_pot"))


class PotentialDLogisticRegressionNeighAttract(PotentialDLogisticRegression):
    """
    RASTER port of LuccME's ``PotentialDLogisticRegressionNeighAttract``
    (``lua/PotentialDLogisticRegressionNeighAttract.lua``), used by Lab14.

    The logistic potential of ``PotentialDLogisticRegression`` (``prob + elasticity``),
    multiplied by a neighbour factor when enough neighbours are in the class::

        p = perc_neighbors_use
        pot = prob + elas                                   if numNeigh <= totalNeigh * p - 1
            = (prob + elas) * numNeigh / (totalNeigh * p)   otherwise

    ``numNeigh``/``totalNeigh``: existing Moore neighbours in the class / existing
    Moore neighbours (``neighbourhood.neighbour_counts``). The ``- 1`` in the
    threshold is the Lua's: with 8 neighbours and p = 0.5 the factor applies
    from 4 neighbours on, and it is then >= 1.

    Kept as in the Lua: with ``totalNeigh * p == 0`` (an isolated cell, or
    p = 0 as in the Lua's own documentation example) the second branch divides
    by zero, giving ``inf`` or ``nan``. Cells that exist are the ``mask_attr``
    array (all cells when it is absent).
    """

    def setup(
        self,
        backend,
        potential_data: list[list[LogisticRegressionSpec]],
        land_use_types: list[str],
        region_attr: str = "region",
        mask_attr: str = "mask",
    ) -> None:
        for r_idx, region_specs in enumerate(potential_data):
            for lu, spec in zip(land_use_types, region_specs):
                if not isinstance(spec, NeighAttractSpec):
                    raise TypeError(f"region {r_idx + 1}, class {lu!r}: needs a NeighAttractSpec (perc_neighbors_use)")
        super().setup(backend, potential_data, land_use_types, region_attr)
        self.mask_attr = mask_attr

    def execute(self) -> None:
        exists = self.backend.arrays.get(self.mask_attr, np.ones(self.shape, dtype=bool)).astype(bool)
        # Counts from the classes at the start of the step, before any potential is written.
        counts = {lu: neighbour_counts(self.backend.get(lu), exists) for lu in self.land_use_types}
        super().execute()  # prob + elasticity in <lu>_pot, prob in <lu>_reg
        for r_idx, region_specs in enumerate(self.potential_data):
            mask = self.backend.get(self.region_attr) == r_idx + 1
            for lu_idx, spec in enumerate(region_specs):
                lu = self.land_use_types[lu_idx]
                num, total = counts[lu]
                assert isinstance(spec, NeighAttractSpec)
                p = spec.perc_neighbors_use
                base = self.backend.get(lu + "_pot").astype(np.float64)
                with np.errstate(divide="ignore", invalid="ignore"):
                    attracted = base * (num / (total * p))
                pot = np.where(num <= total * p - 1, base, attracted)
                self.backend.arrays[lu + "_pot"] = np.where(mask, pot, self.backend.get(lu + "_pot"))


class PotentialDLogisticRegressionNeighAttractRepulsion(PotentialDLogisticRegression):
    """
    RASTER port of LuccME's ``PotentialDLogisticRegressionNeighAttractRepulsion``
    (``lua/PotentialDLogisticRegressionNeighAttractRepulsion.lua``), used by Lab19
    and Lab20. For each cell and class ``lu``, with ``p = perc_neighbors_use``::

        T    = totalNeigh - 1                 # the Lua's `#cell:getNeighborhood() - 1`
        d    = p * T
        w    = 0 if numNeigh < d else (numNeigh - d) / (T - d)
        tau  = affinity[region][class of the cell][lu] * w      -> written to tau_<lu>
        pot  = prob + elas * tau                                (elas: elasticity if the cell is in lu)
        pot *= numNeigh / (T * p)             if numNeigh > T * p - 1

    ``prob`` is the logistic probability of ``PotentialDLogisticRegression``;
    ``numNeigh``/``totalNeigh`` count existing Moore neighbours
    (``neighbourhood.neighbour_counts``). ``tau_<lu>`` is what
    ``AllocationDClueSLike``/``AllocationDClueSNeighOrdering`` add to the
    potential, ``(1 + tau) * pot``.

    Kept as in the Lua:

    * ``T`` subtracts 1 from a neighbourhood that already excludes the cell
      (``PotentialDLogisticRegressionNeighAttract`` does not);
    * the elasticity multiplies ``tau``, so a cell in ``lu`` with no neighbour
      attraction gets no elasticity at all;
    * divisions by zero (``T == d``, ``T * p == 0``) give ``inf``/``nan``;
    * the cell's class is a variable kept across cells: a cell in no class uses
      the class of the previous cell in ``cs.cells`` order (``cell_order``,
      default ``terrame_id_order``); if the first cell has none, the Lua fails
      (here a ``ValueError``).
    """

    def setup(
        self,
        backend,
        potential_data: list[list[LogisticRegressionSpec]],
        land_use_types: list[str],
        region_attr: str = "region",
        *,
        affinity_matrix: list[list[list[float]]] | None = None,
        mask_attr: str = "mask",
        cell_order: np.ndarray | None = None,
    ) -> None:
        if affinity_matrix is None:
            raise TypeError("affinity_matrix is required (the Lua's affinityMatrix)")
        for r_idx, region_specs in enumerate(potential_data):
            for lu, spec in zip(land_use_types, region_specs):
                if not isinstance(spec, NeighAttractSpec):
                    raise TypeError(f"region {r_idx + 1}, class {lu!r}: needs a NeighAttractSpec (perc_neighbors_use)")
        self.affinity = np.asarray(affinity_matrix, dtype=np.float64)
        n_lu = len(land_use_types)
        if self.affinity.shape != (len(potential_data), n_lu, n_lu):
            raise ValueError(
                f"affinity_matrix must be (regions, classes, classes) = "
                f"({len(potential_data)}, {n_lu}, {n_lu}), got {self.affinity.shape}"
            )
        super().setup(backend, potential_data, land_use_types, region_attr)
        self.mask_attr = mask_attr
        self.cell_order = None if cell_order is None else np.asarray(cell_order, dtype=np.int64)
        for lu in land_use_types:
            self.backend.set("tau_" + lu, np.zeros(self.shape, dtype=np.float64))

    def _cell_type(self, exists: np.ndarray) -> np.ndarray:
        """Index of each cell's class; a cell in none takes the previous one's in cs.cells order."""
        from ..allocation.clue_s_neigh_ordering import terrame_id_order

        is_one = np.stack([self.backend.get(lu).ravel() == 1 for lu in self.land_use_types], axis=1)
        own = np.where(is_one.any(axis=1), np.argmax(is_one, axis=1), -1)
        if (own[exists.ravel()] >= 0).all():
            return own.reshape(self.shape)
        order = self.cell_order if self.cell_order is not None else terrame_id_order(exists)
        seq = own[order]
        if seq[0] < 0:
            raise ValueError("the first cell (in cs.cells order) is in no class: LuccME fails here too")
        filled = seq.copy()
        for k in range(1, filled.size):  # carry the last class forward, as the Lua's variable does
            if filled[k] < 0:
                filled[k] = filled[k - 1]
        own[order] = filled
        return own.reshape(self.shape)

    def execute(self) -> None:
        exists = self.backend.arrays.get(self.mask_attr, np.ones(self.shape, dtype=bool)).astype(bool)
        counts = {lu: neighbour_counts(self.backend.get(lu), exists) for lu in self.land_use_types}
        cell_type = self._cell_type(exists)
        super().execute()  # logistic probability in <lu>_reg
        regions = self.backend.get(self.region_attr)
        for r_idx, region_specs in enumerate(self.potential_data):
            mask = regions == r_idx + 1
            ct = np.clip(cell_type, 0, len(self.land_use_types) - 1)
            for lu_idx, spec in enumerate(region_specs):
                lu = self.land_use_types[lu_idx]
                assert isinstance(spec, NeighAttractSpec)
                p = spec.perc_neighbors_use
                num, total = counts[lu]
                t = (total - 1).astype(np.float64)
                d = p * t
                with np.errstate(divide="ignore", invalid="ignore"):
                    w = np.where(num < d, 0.0, (num - d) / (t - d))
                    tau = self.affinity[r_idx, ct, lu_idx] * w
                    prob = self.backend.get(lu + "_reg").astype(np.float64)
                    elas = np.where(self.backend.get(lu) == 1, spec.elasticity, 0.0)
                    pot = prob + elas * tau
                    pot = np.where(num > t * p - 1, pot * (num / (t * p)), pot)
                self.backend.arrays["tau_" + lu] = np.where(mask, tau, self.backend.get("tau_" + lu))
                self.backend.arrays[lu + "_pot"] = np.where(mask, pot, self.backend.get(lu + "_pot"))
