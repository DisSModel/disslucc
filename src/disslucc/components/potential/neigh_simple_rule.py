"""
disslucc.potential.neigh_simple_rule
------------------------------------
RASTER port of LuccME's ``PotentialDNeighSimpleRule``
(``lua/PotentialDNeighSimpleRule.lua``, LuccME 3.1), used by Lab10::

    <lu>_pot = numNeigh / totalNeigh      (0 for a cell with no neighbour)

the share of the cell's existing Moore neighbours currently in ``lu``
(``neighbourhood.neighbour_share``). The shares take few distinct values (k/8,
k/5, k/3, ...), so many cells tie; ``AllocationDSimpleOrdering`` breaks the ties
as TerraME does (Lua 5.3's ``table.sort``).
"""
from __future__ import annotations

import numpy as np
from dissmodel.geo import SyncRasterModel

from ...cellspace import exists_mask
from .neighbourhood import neighbour_share


class PotentialDNeighSimpleRule(SyncRasterModel):
    """
    Arrays written: ``<lu>_pot``. Cells that exist are the ``mask_attr`` array
    (all cells when absent). No parameters: the Lua's ``potentialData`` is empty
    (and its ``filename``, a GAL neighbourhood file, is not supported).
    """

    def setup(self, backend, land_use_types: list[str], mask_attr: str = "mask") -> None:
        super().setup(backend)
        self.land_use_types = land_use_types
        self.mask_attr = mask_attr
        for lu in land_use_types:
            self.backend.set(lu + "_pot", np.zeros(self.shape, dtype=np.float64))

    def execute(self) -> None:
        exists = exists_mask(self.backend, self.mask_attr, self.shape)
        for lu in self.land_use_types:
            share = neighbour_share(self.backend.get(lu), exists)
            self.backend.arrays[lu + "_pot"] = np.where(exists, share, 0.0)
