"""
PotentialDInverseDistanceRule (Lab11) and PotentialDNeighInverseDistanceRule (Lab12).

Agreement with TerraME on Lab11 is checked in LambdaGeo/disslucc-benchmark
(5e-13 with float64 drivers); these tests pin the rule itself.
"""
from __future__ import annotations

import numpy as np
import pytest
from dissmodel.core import Environment
from dissmodel.geo.raster.backend import RasterBackend

from disslucc import (
    InverseDistanceRuleSpec,
    PotentialDInverseDistanceRule,
    PotentialDNeighInverseDistanceRule,
)
from disslucc.components.potential.inverse_distance import neighbour_share

LUS = ["f", "d", "o"]


def _pots(drivers: dict, specs, region=None, steps=1):
    shape = np.asarray(next(iter(drivers.values()))).shape
    backend = RasterBackend(shape=shape)
    for lu in LUS:  # the class arrays a real run always has (SyncRasterModel synchronizes them)
        backend.set(lu, np.zeros(shape, dtype=np.float32))
    for name, arr in drivers.items():
        backend.set(name, np.asarray(arr, dtype=np.float64))
    if region is not None:
        backend.set("region", np.asarray(region, dtype=np.int32))
    env = Environment(end_time=steps - 1)
    PotentialDInverseDistanceRule(backend=backend, potential_data=specs, land_use_types=LUS)
    env.run()
    return {lu: backend.get(lu + "_pot") for lu in LUS}


def test_sum_of_coef_times_const_over_distance():
    pots = _pots({"a": [[2.0, 4.0]], "b": [[5.0, 10.0]]}, [[
        InverseDistanceRuleSpec(const=0.01, betas={"a": -0.3, "b": -0.3}),
        InverseDistanceRuleSpec(const=0.01, betas={"a": 0.3}),
        InverseDistanceRuleSpec(const=0.01, betas={}),
    ]])
    np.testing.assert_allclose(pots["f"], [[-0.3 / 2 * 0.01 - 0.3 / 5 * 0.01, -0.3 / 4 * 0.01 - 0.3 / 10 * 0.01]])
    np.testing.assert_allclose(pots["d"], [[0.3 / 2 * 0.01, 0.3 / 4 * 0.01]])
    np.testing.assert_array_equal(pots["o"], [[0.0, 0.0]])  # no drivers -> 0


def test_zero_or_negative_driver_contributes_const():
    pots = _pots({"a": [[0.0, -1.0, 1.0]]}, [[
        InverseDistanceRuleSpec(const=0.5, betas={"a": 2.0}),
        InverseDistanceRuleSpec(const=0.5, betas={}),
        InverseDistanceRuleSpec(const=0.5, betas={}),
    ]])
    # 0 and -1 -> const (0.5); 1 -> min(2 / 1 * 0.5, 1) = 1
    np.testing.assert_allclose(pots["f"], [[0.5, 0.5, 1.0]])


def test_capped_at_one_but_not_below():
    pots = _pots({"a": [[0.001, 0.001]]}, [[
        InverseDistanceRuleSpec(const=1.0, betas={"a": 1.0}),    # 1000 -> 1
        InverseDistanceRuleSpec(const=1.0, betas={"a": -1.0}),   # -1000 stays
        InverseDistanceRuleSpec(const=1.0, betas={}),
    ]])
    np.testing.assert_array_equal(pots["f"], [[1.0, 1.0]])
    np.testing.assert_allclose(pots["d"], [[-1000.0, -1000.0]])


def test_regions_use_their_own_rules():
    rule = lambda c: [InverseDistanceRuleSpec(const=c, betas={"a": 1.0}), InverseDistanceRuleSpec(const=c),
                      InverseDistanceRuleSpec(const=c)]
    pots = _pots({"a": [[10.0, 10.0]]}, [rule(0.1), rule(0.2)], region=[[1, 2]])
    np.testing.assert_allclose(pots["f"], [[0.01, 0.02]])


def test_same_potential_in_every_step():
    one = _pots({"a": [[3.0, 7.0]]}, [[InverseDistanceRuleSpec(const=0.01, betas={"a": -0.3})] * 3], steps=1)
    many = _pots({"a": [[3.0, 7.0]]}, [[InverseDistanceRuleSpec(const=0.01, betas={"a": -0.3})] * 3], steps=4)
    np.testing.assert_array_equal(one["f"], many["f"])


def test_one_rule_per_land_use_type():
    with pytest.raises(ValueError, match="rules for 3 land use types"):
        _pots({"a": [[1.0]]}, [[InverseDistanceRuleSpec(const=0.01)] * 2])


# --- PotentialDNeighInverseDistanceRule (Lab12) -------------------------------

def test_neighbour_share_counts_existing_moore_neighbours_without_the_cell():
    is_f = np.array([[1, 1, 0],
                     [0, 1, 0],
                     [0, 0, 0]])
    exists = np.ones((3, 3), dtype=bool)
    share = neighbour_share(is_f, exists)
    assert share[1, 1] == pytest.approx(2 / 8)   # centre: 2 of 8, itself not counted
    assert share[0, 0] == pytest.approx(2 / 3)   # corner: 3 neighbours, 2 in f
    assert share[0, 1] == pytest.approx(2 / 5)   # edge: 5 neighbours


def test_cells_that_do_not_exist_are_not_neighbours():
    is_f = np.array([[1, 1, 1]])
    exists = np.array([[True, True, False]])
    share = neighbour_share(is_f, exists)
    assert share[0, 0] == 1.0          # one neighbour (the middle), in f
    assert share[0, 1] == 1.0          # the right cell does not exist: one neighbour, not two
    assert neighbour_share([[1]], [[True]])[0, 0] == 0.0   # no neighbour at all -> 0


def _neigh_pots(uses, drivers, specs, mask=None, steps=1):
    uses = np.asarray(uses)
    backend = RasterBackend(shape=uses.shape)
    for j, lu in enumerate(LUS):
        backend.set(lu, (uses == j).astype(np.float32))
    for name, arr in drivers.items():
        backend.set(name, np.asarray(arr, dtype=np.float64))
    if mask is not None:
        backend.set("mask", np.asarray(mask, dtype=np.float32))
    env = Environment(end_time=steps - 1)
    PotentialDNeighInverseDistanceRule(backend=backend, potential_data=specs, land_use_types=LUS)
    env.run()
    return {lu: backend.get(lu + "_pot") for lu in LUS}


def test_share_plus_rule_only_the_rule_is_capped():
    # all four cells in f: each has 3 neighbours, all in f -> share 1; rule capped at 1 -> pot 2
    pots = _neigh_pots([[0, 0], [0, 0]], {"a": [[0.001] * 2] * 2}, [[
        InverseDistanceRuleSpec(const=1.0, betas={"a": 1.0}),
        InverseDistanceRuleSpec(const=1.0, betas={}),
        InverseDistanceRuleSpec(const=1.0, betas={}),
    ]])
    np.testing.assert_allclose(pots["f"], 2.0)
    np.testing.assert_allclose(pots["d"], 0.0)   # no d neighbours, no drivers


def test_share_follows_the_current_classes():
    specs = [[InverseDistanceRuleSpec(const=0.01)] * 3]
    a = _neigh_pots([[0, 0, 0]], {}, specs)   # middle cell: both neighbours in f
    b = _neigh_pots([[1, 0, 1]], {}, specs)   # middle cell: both neighbours in d
    assert a["f"][0, 1] == pytest.approx(1.0) and b["f"][0, 1] == pytest.approx(0.0)
    assert b["d"][0, 1] == pytest.approx(1.0)
