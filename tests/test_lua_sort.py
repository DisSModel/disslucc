"""
lua_sort: Lua 5.3's table.sort, so ties come out as in TerraME 2.0.1.

The comparison with Lua itself needs ``lupa`` (skipped without it). Lab10
(disslucc-benchmark) depends on it: with a stable sort instead, 498
cell-years are allocated differently; with this one, none.
"""
from __future__ import annotations

import random

import numpy as np
import pytest
from dissmodel.core import Environment
from dissmodel.geo.raster.backend import RasterBackend

from disslucc import PotentialDNeighSimpleRule
from disslucc.components.allocation.lua_sort import LuaSort, lua_sort_indices


def test_distinct_keys_sort_descending():
    keys = [0.3, 0.9, 0.1, 0.5]
    order, randomized = lua_sort_indices(keys)
    assert [keys[i] for i in order] == [0.9, 0.5, 0.3, 0.1] and not randomized


def test_ties_are_not_kept_in_input_order():
    # four equal keys: Lua 5.3's quicksort moves the third ahead of the second
    order, _ = lua_sort_indices([1.0, 1.0, 1.0, 1.0])
    assert order == [0, 2, 1, 3]


def test_trivial_inputs():
    assert lua_sort_indices([]) == ([], False)
    assert lua_sort_indices([5.0]) == ([0], False)
    assert lua_sort_indices([1.0, 2.0])[0] == [1, 0]


def test_inconsistent_comparator_raises_as_lua_does():
    with pytest.raises(ValueError, match="invalid order function"):
        LuaSort(lambda a, b: a >= b).sort([1, 2, 3, 1, 2, 3, 1, 2, 3, 1])


def test_matches_lua_53_on_random_inputs_with_ties():
    lua53 = pytest.importorskip("lupa.lua53")
    runtime = lua53.LuaRuntime()
    lua = runtime.eval("""function(keys)
        local cells = {}
        for i = 1, #keys do cells[i] = {idx = i - 1, key = keys[i]} end
        table.sort(cells, function(c, d) return c.key > d.key end)
        local out = {}
        for i = 1, #cells do out[i] = cells[i].idx end
        return out
    end""")
    rng = random.Random(1)
    checked = 0
    for trial in range(400):
        n = rng.choice([2, 3, 7, 99, 100, 101, 400, 3000])
        keys = [rng.randrange(rng.choice([2, 5, 20, 1000])) / 8 for _ in range(n)]
        if trial % 7 == 0:
            keys.sort()
        ours, randomized = lua_sort_indices(keys)
        if randomized:      # Lua's pivot would depend on the clock
            continue
        t = lua(runtime.table_from(keys))
        assert ours == [t[i] for i in range(1, n + 1)]
        checked += 1
    assert checked > 350


# --- PotentialDNeighSimpleRule (Lab10) ------------------------------------------

def test_neigh_simple_rule_is_the_neighbour_share():
    uses = np.array([[0, 0, 1], [0, 1, 1], [2, 2, 2]])
    backend = RasterBackend(shape=uses.shape)
    lus = ["f", "d", "o"]
    for j, lu in enumerate(lus):
        backend.set(lu, (uses == j).astype(np.float32))
    mask = np.ones(uses.shape, dtype=np.float32)
    mask[2, 2] = 0                       # a missing cell is no one's neighbour
    backend.set("mask", mask)
    env = Environment(end_time=0)
    PotentialDNeighSimpleRule(backend=backend, land_use_types=lus)
    env.run()
    f_pot = backend.get("f_pot")
    assert f_pot[1, 1] == pytest.approx(3 / 7)   # 7 existing neighbours, 3 in f
    assert f_pot[0, 0] == pytest.approx(2 / 3)   # corner: 3 neighbours, 2 in f
    assert backend.get("o_pot")[2, 2] == 0.0      # missing cell
