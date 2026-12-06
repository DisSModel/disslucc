"""
AllocationDClueSNeighOrdering (LuccME's AllocationDClueSNeighOrdering, Lab21).

Agreement with TerraME on Lab21 is checked in LambdaGeo/disslucc-benchmark;
these tests pin the ordering block and the ``_out`` it leaves.
"""
from __future__ import annotations

import numpy as np
import pytest
from dissmodel.core import Environment
from dissmodel.geo.raster.backend import RasterBackend

from disslucc import AllocationDClueSLike, AllocationDClueSNeighOrdering
from disslucc.cellspace import terrame_id_order
from disslucc.components.allocation.clue_s_neigh_ordering import bubble_out


def _literal(out, key):
    """Line-by-line transcription of the Lua block for one class (0-based)."""
    out = list(out)
    for k in range(1, len(out)):
        j, cell, pc, pu = k - 1, k, key[k], key[k - 1]
        while pc > pu:  # potentialCell is never updated
            out[cell], out[j] = out[j], out[cell]
            cell, j = j, j - 1
            if j >= 0:
                pu = key[j]
            else:
                break
    return np.array(out)


def test_bubble_rotates_out_values_and_leaves_keys_alone():
    out = np.array([1.0, 0.0, 0.0, 0.0])
    key = np.array([0.1, 0.5, 0.2, 0.9])
    # keys stay put; k=1: 0.5 > 0.1 -> out[0:2] rotates -> [0, 1, 0, 0]
    # k=2: 0.2 > 0.5? no.  k=3: 0.9 beats every key above -> out[0:4] rotates -> [0, 0, 1, 0]
    np.testing.assert_array_equal(bubble_out(out, key), [0.0, 0.0, 1.0, 0.0])
    np.testing.assert_array_equal(bubble_out(out, key), _literal(out, key))


def test_bubble_matches_the_literal_lua_on_random_cases():
    rng = np.random.default_rng(42)
    for trial in range(2000):
        n = int(rng.integers(1, 25))
        key = rng.integers(0, 4, n).astype(float) if trial % 2 else rng.random(n)
        if trial % 9 == 0:
            key[rng.integers(0, n)] = np.nan
        out = rng.integers(0, 2, n).astype(float)
        np.testing.assert_array_equal(bubble_out(out, key), _literal(out, key))


def test_bubble_does_nothing_on_non_increasing_keys():
    out = np.array([1.0, 0.0, 1.0])
    np.testing.assert_array_equal(bubble_out(out, np.array([0.9, 0.5, 0.5])), out)  # ties do not move


def test_terrame_id_order_is_the_text_order_of_the_ids():
    mask = np.zeros((3, 101), dtype=bool)
    mask[2, 41] = mask[1, 100] = mask[0, 5] = True
    order = terrame_id_order(mask)
    rows, cols = np.unravel_index(order, mask.shape)
    # "C100L1" < "C41L2" < "C5L0" as strings
    assert list(zip(cols.tolist(), rows.tolist())) == [(100, 1), (41, 2), (5, 0)]


class _Demand:
    def __init__(self, values):
        self.values = values

    def get_current_lu_demand(self, lu_index: int) -> float:
        return self.values[lu_index]


LUS = ["f", "d", "o"]


def _run(cls, uses, pots, demand, transitions, **kw):
    uses = np.asarray(uses)
    backend = RasterBackend(shape=uses.shape)
    for j, lu in enumerate(LUS):
        backend.set(lu, (uses == j).astype(np.float32))
        backend.set(lu + "_pot", np.asarray(pots[j], dtype=np.float64))
    env = Environment(end_time=0)
    cls(backend=backend, demand=_Demand(demand), land_use_types=LUS, transition_matrix=transitions,
        cell_area=1.0, max_difference=0.0, max_iteration=200, factor_iteration=0.1, **kw)
    env.run()
    return backend


def test_classes_equal_clue_s_and_out_keeps_the_ordering_for_untouched_classes():
    rng = np.random.default_rng(7)
    uses = np.array([[0, 0, 2, 1, 0, 2]])
    pots = [rng.random((1, 6)) for _ in LUS]
    transitions = [[[1, 1, 0], [1, 1, 0], [0, 0, 1]]]   # o never changes
    demand = [2, 2, 2]
    plain = _run(AllocationDClueSLike, uses, pots, demand, transitions)
    neigh = _run(AllocationDClueSNeighOrdering, uses, pots, demand, transitions)
    for lu in LUS:
        np.testing.assert_array_equal(neigh.get(lu), plain.get(lu))   # same allocation
    # o cells (columns 2 and 5) never hold f or d: their f_out/d_out come from the ordering block
    order = terrame_id_order(np.ones((1, 6), dtype=bool))
    for j, lu in enumerate(["f", "d"]):
        key = pots[j].ravel()[order]
        expected = np.empty(6)
        expected[order] = bubble_out((uses.ravel() == j).astype(float)[order], key)
        out = neigh.get(lu + "_out").ravel()
        np.testing.assert_array_equal(out[[2, 5]], expected[[2, 5]])
    # for classes a cell held, _out equals the class
    held_o = (uses.ravel() == 2)
    np.testing.assert_array_equal(neigh.get("o_out").ravel()[held_o], neigh.get("o").ravel()[held_o])


def test_cell_order_can_be_given():
    uses = np.array([[1, 2, 0, 1]])                       # d, o, f, d
    pots = [np.array([[0.1, 0.3, 0.6, 0.9]]), np.zeros((1, 4)), np.zeros((1, 4))]
    transitions = [[[1, 0, 0], [0, 1, 0], [0, 0, 1]]]     # nothing changes class
    kw = {"uses": uses, "pots": pots, "demand": [1, 2, 1], "transitions": transitions}
    a = _run(AllocationDClueSNeighOrdering, **kw, cell_order=np.array([0, 1, 2, 3]))
    b = _run(AllocationDClueSNeighOrdering, **kw, cell_order=np.array([3, 2, 1, 0]))
    # the o cell's f_out comes from the ordering block, which depends on the order
    assert a.get("f_out")[0, 1] == 1.0 and b.get("f_out")[0, 1] == 0.0
    for lu in LUS:
        np.testing.assert_array_equal(a.get(lu), b.get(lu))   # the classes do not depend on it


@pytest.mark.parametrize("n", [5914])
def test_bubble_is_fast_on_lab_sized_inputs(n):
    rng = np.random.default_rng(0)
    out = bubble_out(rng.integers(0, 2, n).astype(float), rng.random(n))   # O(n) search, numpy rotations
    assert out.size == n
