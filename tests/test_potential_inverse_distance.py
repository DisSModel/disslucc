"""
PotentialDInverseDistanceRule (LuccME's PotentialDInverseDistanceRule, Lab11).

Agreement with TerraME on Lab11 is checked in LambdaGeo/disslucc-benchmark
(5e-13 with float64 drivers); these tests pin the rule itself.
"""
from __future__ import annotations

import numpy as np
import pytest
from dissmodel.core import Environment
from dissmodel.geo.raster.backend import RasterBackend

from disslucc import InverseDistanceRuleSpec, PotentialDInverseDistanceRule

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
