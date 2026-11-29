"""
disslucc.allocation.clue_s_neigh_ordering
-----------------------------------------
RASTER port of LuccME's ``AllocationDClueSNeighOrdering``
(``lua/AllocationDClueSNeighOrdering.lua``, LuccME 3.1), used by Lab19 and Lab21.

The Lua is ``AllocationDClueSLike`` plus one block that runs once per step,
before the convergence loop. Read literally, that block does not order the
cells: it moves the ``<lu>_out`` values between cells and leaves the
potentials where they are. The convergence loop then decides each cell's class
from ``cell[lu]`` and the potentials, exactly as ``AllocationDClueSLike`` does,
so **the allocation (the class arrays) is the same as AllocationDClueSLike's**.
What differs is ``<lu>_out``, the output LuccME saves.
"""
from __future__ import annotations

import numpy as np

from .clue_s import AllocationDClueSLike


def bubble_out(out: np.ndarray, key: np.ndarray) -> np.ndarray:
    """The Lua's ordering block for one class, on cells in ``cs.cells`` order.

    ``out``: the class's ``_out`` per cell, in ``cs.cells`` order (a copy is
    returned); ``key``: ``(1 + tau) * pot`` in the same order. For k = 2..n,
    LuccME swaps ``out`` upward from position k while ``key[k]`` (cell k's, never
    updated in the loop) is greater than the key of the cell above::

        while potentialCell > potentialupCell do  -- potentialCell stays cell k's
            swap(Cell._out, upCell._out); Cell = cells[j]; j = j - 1; ...

    which rotates ``out[m+1 .. k]`` one step (``out[k]`` lands at ``m+1``), where
    ``m`` is the nearest position above ``k`` with ``key[m] >= key[k]``.
    """
    out = np.array(out, copy=True)
    key = np.asarray(key, dtype=np.float64)
    # The keys never move, so ``m`` does not depend on the swaps: find all of
    # them first, then apply the rotations in order (they do depend on each other).
    for k, m in enumerate(_first_moved(key)):
        if m < k:
            out[m:k + 1] = np.roll(out[m:k + 1], 1)
    return out


def _first_moved(key: np.ndarray) -> np.ndarray:
    """For each k, ``m`` = 1 + the nearest j < k with ``not key[k] > key[j]`` (0 if none)."""
    n = key.size
    m = np.empty(n, dtype=np.int64)
    if np.isnan(key).any():
        # NaN compares False (as in Lua), which breaks the stack's transitivity: walk as the Lua does.
        for k in range(n):
            j = k - 1
            while j >= 0 and key[k] > key[j]:
                j -= 1
            m[k] = j + 1
        return m
    stack: list[int] = []  # positions with non-increasing keys
    for k in range(n):
        while stack and key[k] > key[stack[-1]]:
            stack.pop()
        m[k] = stack[-1] + 1 if stack else 0
        stack.append(k)
    return m


def terrame_id_order(mask: np.ndarray) -> np.ndarray:
    """Flat (row-major) indices of the cells of ``mask``, in the text order of TerraME's cell ids.

    A TerraME cell's id is ``"C" .. col .. "L" .. row`` (e.g. ``C41L197``); sorted
    as strings, ``C100L5`` comes before ``C41L197``. This is the order of
    ``cs.cells`` for cs_moju (it equals the layer's order and its ``object_id_``
    order), and the Lab21 golden needs it: the numeric column-major order differs
    in 76 cell-years.
    """
    rows, cols = np.nonzero(np.asarray(mask, dtype=bool))
    ids = np.array([f"C{c}L{r}" for r, c in zip(rows.tolist(), cols.tolist())])
    idx = np.argsort(ids, kind="stable")
    return np.asarray(np.ravel_multi_index((rows[idx], cols[idx]), np.shape(mask)), dtype=np.int64)


class AllocationDClueSNeighOrdering(AllocationDClueSLike):
    """
    ``AllocationDClueSLike`` plus LuccME's ``<lu>_out`` arrays, written as the Lua writes them:

    1. at the start of the step, ``<lu>_out = <lu>``;
    2. the ordering block (``bubble_out``) moves the ``_out`` values of each
       class between cells, in ``cs.cells`` order, by ``(1 + tau) * pot``;
    3. in every pass of the convergence loop, LuccME's ``changeUse`` writes
       ``_out = 0`` for the cell's class before the pass and ``_out = 1`` for
       its class after it -- and nothing else. A class that is neither keeps
       whatever value step 2 left.

    So in the end, for each cell, ``<lu>_out`` equals ``<lu>`` for every class
    the cell held at any point of the step, and the value from step 2 for the
    others (with three classes and Lab21's transitions, e.g. ``f_out`` and
    ``d_out`` of a cell in ``o``). The Lab21 golden has 428 cell-years whose
    ``_out`` do not sum to 1 because of this.

    ``cell_order``: flat raster indices of the cells in ``cs.cells`` order; the
    ``_out`` arrays depend on it (the classes do not). Default: the cells of
    ``mask`` in the text order of their TerraME ids (``terrame_id_order``), which
    is cs_moju's ``cs.cells`` order. For a cellular space whose layer is in
    another order, pass the layer's order.
    """

    def setup(self, backend, *args, cell_order: np.ndarray | None = None, **kwargs) -> None:
        super().setup(backend, *args, **kwargs)
        self.cell_order = None if cell_order is None else np.asarray(cell_order, dtype=np.int64)
        for lu in self.land_use_types:
            if lu + "_out" not in self.backend.arrays:
                self.backend.set(lu + "_out", np.zeros(self.shape, dtype=np.float32))

    def execute(self) -> None:
        lu_types = self.land_use_types
        order = self.cell_order if self.cell_order is not None else terrame_id_order(self._mask())
        flat = [self.backend.get(lu).ravel() for lu in lu_types]

        # 1-2. _out from the classes at the start of the step, then the ordering block.
        self._out = {}
        for j, lu in enumerate(lu_types):
            tau = self.backend.arrays.get(f"tau_{lu}")
            tau_flat = np.zeros(flat[j].size) if tau is None else np.asarray(tau, dtype=np.float64).ravel()
            key = (1.0 + tau_flat[order]) * self.backend.get(lu + "_pot").ravel()[order]
            out = flat[j].copy()
            out[order] = bubble_out(flat[j][order], key)
            self._out[lu] = out

        # 3. classes each cell holds during the step (before and after every pass).
        start = np.argmax(np.stack(flat, axis=1), axis=1)
        self._held = np.zeros((start.size, len(lu_types)), dtype=bool)
        self._held[np.arange(start.size), start] = True
        super().execute()

        mask = self._mask()
        for j, lu in enumerate(lu_types):
            final = self.backend.get(lu).ravel()
            out = np.where(self._held[:, j], final, self._out[lu]).reshape(self.shape)
            self.backend.arrays[lu + "_out"] = np.where(mask, out, self.backend.get(lu + "_out")).astype(np.float32)

    def _on_iteration(self, best_lu_idx: np.ndarray) -> None:
        self._held[np.arange(best_lu_idx.size), best_lu_idx] = True
