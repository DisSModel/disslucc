"""
PotentialDLogisticRegressionNeighAttract (LuccME's
PotentialDLogisticRegressionNeighAttract, Lab14).

Agreement with TerraME on Lab14 is checked in LambdaGeo/disslucc-benchmark;
these tests pin the neighbour factor.
"""
from __future__ import annotations

import numpy as np
import pytest
from dissmodel.core import Environment
from dissmodel.geo.raster.backend import RasterBackend
from scipy.special import expit

from disslucc import LogisticRegressionSpec, NeighAttractSpec, PotentialDLogisticRegressionNeighAttract

LUS = ["f", "d", "o"]
F, D, O = 0, 1, 2


def _pots(uses, specs, mask=None):
    uses = np.asarray(uses)
    backend = RasterBackend(shape=uses.shape)
    for j, lu in enumerate(LUS):
        backend.set(lu, (uses == j).astype(np.float32))
    if mask is not None:
        backend.set("mask", np.asarray(mask, dtype=np.float32))
    env = Environment(end_time=0)
    PotentialDLogisticRegressionNeighAttract(backend=backend, potential_data=[specs], land_use_types=LUS)
    env.run()
    return {lu: backend.get(lu + "_pot") for lu in LUS}


def _spec(p=0.5, elasticity=0.0, const=0.0):
    return NeighAttractSpec(const=const, elasticity=elasticity, perc_neighbors_use=p)


def _ring(n_f: int) -> np.ndarray:
    """3x3 grid, centre in d, `n_f` of its 8 neighbours in f, the rest in d."""
    uses = np.full(9, D)
    ring = [0, 1, 2, 3, 5, 6, 7, 8]
    uses[ring[:n_f]] = F
    return uses.reshape(3, 3)


@pytest.mark.parametrize("n_f, factor", [(3, 1.0), (4, 4 / 4), (5, 5 / 4), (8, 8 / 4)])
def test_factor_applies_above_total_times_p_minus_one(n_f, factor):
    # 8 neighbours, p = 0.5: threshold 8 * 0.5 - 1 = 3. Up to 3: no factor; from 4: n / 4.
    pots = _pots(_ring(n_f), [_spec(), _spec(), _spec()])
    assert pots["f"][1, 1] == pytest.approx(expit(0.0) * factor, rel=1e-6)


def test_elasticity_is_inside_the_factor():
    uses = np.full((3, 3), F)                      # centre in f, 8 neighbours in f -> factor 8 / 4
    pots = _pots(uses, [_spec(elasticity=0.5), _spec(), _spec()])
    assert pots["f"][1, 1] == pytest.approx((expit(0.0) + 0.5) * 2, rel=1e-6)


def test_border_cells_use_their_own_neighbour_count():
    uses = np.full((3, 3), F)
    pots = _pots(uses, [_spec(), _spec(), _spec()])
    # corner: 3 neighbours, all f; threshold 3 * 0.5 - 1 = 0.5 < 3 -> factor 3 / 1.5 = 2
    assert pots["f"][0, 0] == pytest.approx(expit(0.0) * 2, rel=1e-6)


def test_missing_cells_are_not_neighbours():
    uses = np.full((1, 3), F)
    mask = [[1, 1, 0]]
    pots = _pots(uses, [_spec(), _spec(), _spec()], mask=mask)
    # left cell: one existing neighbour, in f; threshold 1 * 0.5 - 1 = -0.5 -> factor 1 / 0.5 = 2
    assert pots["f"][0, 0] == pytest.approx(expit(0.0) * 2, rel=1e-6)


def test_isolated_cell_divides_by_zero_as_in_the_lua():
    pots = _pots([[F]], [_spec(), _spec(), _spec()])
    assert np.isnan(pots["f"][0, 0])   # 0 > 0 * p - 1, then 0 / (0 * p)


def test_needs_perc_neighbors_use():
    with pytest.raises(TypeError, match="NeighAttractSpec"):
        _pots([[F, F]], [LogisticRegressionSpec(const=0.0)] * 3)
