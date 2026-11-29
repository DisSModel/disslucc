"""
PotentialDLogisticRegressionNeighAttract (Lab14) and
PotentialDLogisticRegressionNeighAttractRepulsion (Lab19, Lab20).

Agreement with TerraME on Lab14 is checked in LambdaGeo/disslucc-benchmark;
these tests pin the neighbour factor.
"""
from __future__ import annotations

import numpy as np
import pytest
from dissmodel.core import Environment
from dissmodel.geo.raster.backend import RasterBackend
from scipy.special import expit

from disslucc import (
    LogisticRegressionSpec,
    NeighAttractSpec,
    PotentialDLogisticRegressionNeighAttract,
    PotentialDLogisticRegressionNeighAttractRepulsion,
)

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


# --- PotentialDLogisticRegressionNeighAttractRepulsion (Lab19, Lab20) ----------


AFFINITY = [[[1, -1, 0], [-1, 1, 0], [0, 0, 0]]]


def _ar(uses, specs, affinity=AFFINITY, mask=None):
    uses = np.asarray(uses)
    backend = RasterBackend(shape=uses.shape)
    for j, lu in enumerate(LUS):
        backend.set(lu, (uses == j).astype(np.float32))
    if mask is not None:
        backend.set("mask", np.asarray(mask, dtype=np.float32))
    env = Environment(end_time=0)
    PotentialDLogisticRegressionNeighAttractRepulsion(
        backend=backend, potential_data=[specs], land_use_types=LUS, affinity_matrix=affinity)
    env.run()
    return backend


def test_tau_is_affinity_times_w_with_total_minus_one():
    # centre cell in d with 6 of its 8 neighbours in f: T = 8 - 1 = 7, d = 0.5 * 7 = 3.5,
    # w_f = (6 - 3.5) / (7 - 3.5); the cell is d, f repels d: tau_f = -1 * w_f
    uses = np.full(9, D); uses[[0, 1, 2, 3, 5, 6]] = F
    b = _ar(uses.reshape(3, 3), [_spec(), _spec(), _spec()])
    assert b.get("tau_f")[1, 1] == pytest.approx(-(6 - 3.5) / (7 - 3.5))
    assert b.get("tau_d")[1, 1] == 0.0          # 2 d neighbours < 3.5 -> w = 0


def test_elasticity_multiplies_tau_and_the_factor_uses_t():
    uses = np.full((3, 3), F)                   # centre in f, 8 f neighbours: T = 7, d = 3.5
    b = _ar(uses, [_spec(elasticity=0.6), _spec(), _spec()])
    w = (8 - 3.5) / (7 - 3.5)                   # > 1: with the Lua's - 1, numNeigh can exceed T
    assert b.get("tau_f")[1, 1] == pytest.approx(w)
    assert b.get("f_pot")[1, 1] == pytest.approx((expit(0.0) + 0.6 * w) * 8 / 3.5, rel=1e-6)


def test_no_neighbour_attraction_means_no_elasticity():
    uses = np.full(9, D); uses[4] = F           # centre in f, no f neighbour: w_f = 0, tau_f = 0
    b = _ar(uses.reshape(3, 3), [_spec(elasticity=0.6), _spec(), _spec()])
    assert b.get("f_pot")[1, 1] == pytest.approx(expit(0.0), rel=1e-6)


def test_one_neighbour_gives_nan_as_in_the_lua():
    b = _ar([[F, F]], [_spec(), _spec(), _spec()])   # each cell: 1 neighbour -> T = 0 -> 0/0
    assert np.isnan(b.get("f_pot")).all()


def test_affinity_matrix_is_required_and_checked():
    with pytest.raises(TypeError, match="affinity_matrix"):
        _ar([[F]], [_spec()] * 3, affinity=None)
    with pytest.raises(ValueError, match="affinity_matrix must be"):
        _ar([[F]], [_spec()] * 3, affinity=[[[1, 0], [0, 1]]])


def test_a_cell_in_no_class_takes_the_previous_cells_class():
    # 1 x 3: cells in order (TerraME id text order: C0L0, C1L0, C2L0) d, none, f.
    uses = np.array([[D, -1, F]])
    b = _ar(uses, [_spec(), _spec(), _spec()])
    # the middle cell has 2 neighbours (T = 1, d = 0.5): one f -> w_f = (1 - .5) / (1 - .5) = 1;
    # its class is carried from the d cell before it, and f repels d -> tau_f = -1
    assert b.get("tau_f")[0, 1] == pytest.approx(-1.0)
