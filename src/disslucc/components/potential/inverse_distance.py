"""
disslucc.potential.inverse_distance
-----------------------------------
Potential by an inverse-distance rule -- discrete. RASTER port of LuccME's
``PotentialDInverseDistanceRule`` (``lua/PotentialDInverseDistanceRule.lua``,
LuccME 3.1), used by Lab11.

For each cell and each land use, with the class's ``const`` and its
coefficient ``beta_k`` for each driver ``x_k``:

    term_k = beta_k * const / x_k   if x_k > 0
           = const                  otherwise (a zero or negative driver)
    pot    = min(sum_k term_k, 1)

A class with no drivers gets 0. The rule reads neither the cell's current
class nor the step, so the potential is the same in every step.
"""
from __future__ import annotations

import numpy as np
from dissmodel.geo import SyncRasterModel

from ...cellspace import exists_mask
from ...schemas import InverseDistanceRuleSpec
from .neighbourhood import neighbour_share


class PotentialDInverseDistanceRule(SyncRasterModel):
    """
    Arrays written
    ---------------
    <lu>_pot : the rule's value, capped at 1 -- what Allocation reads

    Computed in float64 (LuccME computes in Lua doubles). Drivers near zero
    make the potential very negative (in Lab11 ``f_pot`` reaches -489), so
    float32 would lose digits exactly where values are largest.

    Note: doesn't implement .modify() -- the discrete allocations do not use
    potential feedback (same as PotentialDLogisticRegression).
    """

    def setup(
        self,
        backend,
        potential_data: list[list[InverseDistanceRuleSpec]],
        land_use_types: list[str],
        region_attr: str = "region",
    ) -> None:
        super().setup(backend)
        for r_idx, region_specs in enumerate(potential_data):
            if len(region_specs) != len(land_use_types):
                raise ValueError(
                    f"region {r_idx + 1}: {len(region_specs)} rules for {len(land_use_types)} land use types"
                )
        self.potential_data = potential_data
        self.land_use_types = land_use_types
        self.region_attr = region_attr

        if region_attr not in self.backend.arrays:
            self.backend.set(region_attr, np.ones(self.shape, dtype=np.int32))

        for lu in land_use_types:
            self.backend.set(lu + "_pot", np.zeros(self.shape, dtype=np.float64))

    def execute(self) -> None:
        for r_idx, region_specs in enumerate(self.potential_data):
            mask = self.backend.get(self.region_attr) == r_idx + 1
            for lu_idx, spec in enumerate(region_specs):
                lu = self.land_use_types[lu_idx]
                pot = np.minimum(self.rule(spec, self.backend.get), 1.0)
                self.backend.arrays[lu + "_pot"] = np.where(mask, pot, self.backend.get(lu + "_pot"))

    def rule(self, spec: InverseDistanceRuleSpec, get) -> np.ndarray:
        """Sum of the per-driver terms (before the cap at 1); ``get(name)`` returns a driver array."""
        total = np.zeros(self.shape, dtype=np.float64)
        for col, beta in spec.betas.items():
            x = np.asarray(get(col), dtype=np.float64)
            positive = x > 0
            safe = np.where(positive, x, 1.0)  # no division by zero where the term is const
            # Same order of operations as the Lua, `coef * 1 / cell[var] * const`.
            total += np.where(positive, (beta / safe) * spec.const, spec.const)
        return total


class PotentialDNeighInverseDistanceRule(PotentialDInverseDistanceRule):
    """
    RASTER port of LuccME's ``PotentialDNeighInverseDistanceRule``
    (``lua/PotentialDNeighInverseDistanceRule.lua``), used by Lab12::

        pot = numNeigh / totalNeigh + min(sum_k term_k, 1)

    ``numNeigh / totalNeigh`` is the share of the cell's Moore neighbours that
    are currently in the class (``neighbourhood.neighbour_share``); the second part is
    ``PotentialDInverseDistanceRule``'s rule. Only the rule is capped at 1, so
    the potential can exceed 1, as in the Lua. The share follows the current
    classes, so unlike Lab11 the potential changes from step to step.

    Cells that exist are the ``mask_attr`` array (all cells when it is absent).
    """

    def setup(
        self,
        backend,
        potential_data: list[list[InverseDistanceRuleSpec]],
        land_use_types: list[str],
        region_attr: str = "region",
        mask_attr: str = "mask",
    ) -> None:
        super().setup(backend, potential_data, land_use_types, region_attr)
        self.mask_attr = mask_attr

    def execute(self) -> None:
        exists = exists_mask(self.backend, self.mask_attr, self.shape)
        shares = {lu: neighbour_share(self.backend.get(lu), exists) for lu in self.land_use_types}
        for r_idx, region_specs in enumerate(self.potential_data):
            mask = self.backend.get(self.region_attr) == r_idx + 1
            for lu_idx, spec in enumerate(region_specs):
                lu = self.land_use_types[lu_idx]
                pot = shares[lu] + np.minimum(self.rule(spec, self.backend.get), 1.0)
                self.backend.arrays[lu + "_pot"] = np.where(mask, pot, self.backend.get(lu + "_pot"))
