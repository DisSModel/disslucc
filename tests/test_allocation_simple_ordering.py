"""
AllocationDSimpleOrdering (LuccME's AllocationDSimpleOrdering, Lab13).

Agreement with TerraME on Lab13 is checked in LambdaGeo/disslucc-benchmark;
these tests pin the rules of the Lua on small synthetic grids.
"""
from __future__ import annotations

import numpy as np
import pytest
from dissmodel.core import Environment
from dissmodel.geo.raster.backend import RasterBackend

from disslucc import AllocationDSimpleOrdering


class _Demand:
    """Fixed demand per class (only what the allocation reads)."""

    def __init__(self, values):
        self.values = values

    def get_current_lu_demand(self, lu_index: int) -> float:
        return self.values[lu_index]


def _run(uses, pots, demand, *, no_data=None, cell_area=1.0, max_difference=0.0, mask=None, steps=1):
    """`uses`: class index per cell (-1 = none); `pots`: one potential array per class."""
    uses = np.asarray(uses)
    lus = ["f", "d", "o"]
    backend = RasterBackend(shape=uses.shape)
    for j, lu in enumerate(lus):
        backend.set(lu, (uses == j).astype(np.float32))
        backend.set(lu + "_pot", np.asarray(pots[j], dtype=np.float64))
    if mask is not None:
        backend.set("mask", np.asarray(mask, dtype=np.float32))
    env = Environment(end_time=steps - 1)
    alloc = AllocationDSimpleOrdering(
        backend=backend, demand=_Demand(demand), land_use_types=lus, land_use_no_data=no_data,
        cell_area=cell_area, max_difference=max_difference,
    )
    env.run()
    out = np.full(uses.shape, -1)
    for j, lu in enumerate(lus):
        out[backend.get(lu) == 1] = j
    return out, alloc


F, D, O = 0, 1, 2


def test_each_class_takes_its_highest_potential_cells_in_order():
    uses = [[F, F, F, F]]
    f_pot = [[0.9, 0.1, 0.8, 0.2]]
    d_pot = [[0.9, 0.9, 0.9, 0.9]]  # d comes second: it only gets what f left
    out, _ = _run(uses, [f_pot, d_pot, np.zeros((1, 4))], demand=[2, 2, 0], no_data="o")
    assert out.tolist() == [[F, D, F, D]]


def test_no_data_cells_never_change_and_no_data_is_not_allocated():
    uses = [[O, F, F]]
    f_pot = [[0.99, 0.1, 0.2]]
    out, _ = _run(uses, [f_pot, np.zeros((1, 3)), np.ones((1, 3))], demand=[1, 1, 3], no_data="o")
    # the O cell is not a candidate for f, even with the highest f potential;
    # demand for o (3) is never allocated.
    assert out.tolist() == [[O, D, F]]


def test_difference_above_max_difference_fails_the_step():
    uses = [[F, F]]
    pots = [np.ones((1, 2)), np.ones((1, 2)), np.zeros((1, 2))]
    with pytest.raises(RuntimeError, match="max_difference"):
        _run(uses, pots, demand=[3, 0, 0], no_data="o", max_difference=0.5)  # only 2 cells for 3


def test_difference_within_max_difference_is_accepted_and_recorded():
    uses = [[F, F]]
    pots = [np.ones((1, 2)), np.ones((1, 2)), np.zeros((1, 2))]
    _, alloc = _run(uses, pots, demand=[3, 0, 0], no_data="o", max_difference=1.0)
    assert alloc.difference_per_step == [1.0]
    assert alloc.iterations_per_step == []  # no convergence loop


def test_demand_is_compared_with_a_cell_count_as_in_the_lua():
    # Lua: `while j <= dem[lu] and j <= trj_size * cellarea` -- j counts cells.
    # cell_area 2, demand 3 (area): 3 cells are allocated, so the allocated area is 6.
    uses = [[F, F, F, F, F]]
    f_pot = [[0.5, 0.4, 0.3, 0.2, 0.1]]
    out, alloc = _run(uses, [f_pot, np.zeros((1, 5)), np.zeros((1, 5))], demand=[3, 2, 0],
                      no_data="o", cell_area=2.0, max_difference=100)
    assert out.tolist() == [[F, F, F, D, D]]
    assert alloc.difference_per_step == [abs(3 - 6) + abs(2 - 4)]


def test_fractional_demand_rounds_down():
    uses = [[F, F, F]]
    f_pot = [[0.3, 0.2, 0.1]]
    out, alloc = _run(uses, [f_pot, np.zeros((1, 3)), np.zeros((1, 3))], demand=[1.9, 1.2, 0],
                      no_data="o", max_difference=2.0)
    assert out.tolist() == [[F, D, F]]  # f gets 1 cell, d gets 1, the third keeps its use
    assert alloc.difference_per_step == pytest.approx([0.9 + 0.2])


def test_ties_follow_lua_table_sort():
    # 2 x 2, all equal: candidates in TerraME id order (C0L0, C0L1, C1L0, C1L1); Lua 5.3's
    # quicksort moves C1L0 ahead of C0L1, so the top row gets f
    uses = [[F, F], [F, F]]
    f_pot = [[0.5, 0.5], [0.5, 0.5]]
    out, _ = _run(uses, [f_pot, np.zeros((2, 2)), np.zeros((2, 2))], demand=[2, 2, 0], no_data="o")
    assert out.tolist() == [[F, F], [D, D]]


def test_cells_outside_the_mask_are_untouched():
    uses = [[F, F, F]]
    f_pot = [[0.1, 0.9, 0.8]]
    mask = [[1, 1, 0]]
    out, _ = _run(uses, [f_pot, np.zeros((1, 3)), np.zeros((1, 3))], demand=[1, 1, 0],
                  no_data="o", mask=mask)
    assert out.tolist() == [[D, F, F]]


def test_unknown_no_data_class_is_rejected():
    with pytest.raises(ValueError, match="land_use_no_data"):
        _run([[F]], [np.ones((1, 1))] * 3, demand=[1, 0, 0], no_data="x")
