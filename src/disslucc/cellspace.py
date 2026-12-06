"""
disslucc.cellspace
------------------
Two facts about TerraME's cellular space that several components need, kept
apart from any one of them:

* which cells exist (``exists_mask``): the ``mask`` array, or every cell when
  there is none -- in LuccME a cell outside the cellular space does not exist,
  so it is no one's neighbour and is never allocated;
* the order TerraME visits them in (``terrame_id_order``): where a LuccME
  result depends on it -- ties in a sort, a value carried from one cell to the
  next -- disslucc needs the same order.
"""
from __future__ import annotations

import numpy as np


def exists_mask(backend, mask_attr: str, shape: tuple[int, ...]) -> np.ndarray:
    """Boolean array of the cells that exist: ``backend[mask_attr]``, or all True if absent."""
    return np.asarray(backend.arrays.get(mask_attr, np.ones(shape, dtype=bool))).astype(bool)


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
