"""
PotentialCSpatialLagLinearRegressionMix (LuccME's PotentialCSpatialLagLinearRegressionMix, Lab08).

Lab08 (disslucc-benchmark) checks the spatial-lag part and the rodovias term,
and that the time is the year (with the step number instead, the roads model's
3-year window opens at the start and the result is 0.71 off). Its drivers never
change, so the roads model never switches there: these tests exercise it.
"""
from __future__ import annotations

import numpy as np
import pytest
from dissmodel.core import Environment, Model
from dissmodel.geo.raster.backend import RasterBackend

from disslucc import PotentialCSpatialLagLinearRegressionMix, RoadsModelSpec, SpatialLagMixSpec

LUS = ["f", "d", "outros"]


class _Demand:
    def get_current_lu_demand(self, i):
        return 1.0

    def get_previous_lu_demand(self, i):
        return 1.0


ROADS = RoadsModelSpec(attrs=["road"], const=0.8, change=-1.5, betas={})


def _run(road_by_step: list[float], roads=ROADS, start_year=2008, region=None):
    """1 x 1 grid, f = 0.5; the driver 'road' takes road_by_step[k] at step k. Returns f_reg per step."""
    backend = RasterBackend(shape=(1, 1))
    backend.set("f", np.full((1, 1), 0.5, dtype=np.float32))
    backend.set("d", np.full((1, 1), 0.5, dtype=np.float32))
    backend.set("outros", np.zeros((1, 1), dtype=np.float32))
    backend.set("road", np.full((1, 1), road_by_step[0]))
    if region is not None:
        backend.set("region", np.full((1, 1), region, dtype=np.int32))
    env = Environment(end_time=len(road_by_step) - 1)

    class SetRoad(Model):
        def execute(self):
            backend.set("road", np.full((1, 1), road_by_step[int(self.env.now())]))

    SetRoad()
    spec = SpatialLagMixSpec(const=0.1, ro=0.0, betas={}, roads_model=roads)   # spatial-lag regression = 0.1
    other = SpatialLagMixSpec(const=0.0, ro=0.0)
    pot = PotentialCSpatialLagLinearRegressionMix(
        backend=backend, potential_data=[[spec, other, other]], demand=_Demand(), land_use_types=LUS,
        land_use_no_data="outros", start_year=start_year)
    regs = []

    class Record(Model):
        def execute(self):
            regs.append(float(backend.get("f_reg")[0, 0]))

    Record()
    env.run()
    return regs, pot


def test_no_change_keeps_the_spatial_lag_regression():
    regs, _ = _run([10, 10, 10, 10])
    assert regs == pytest.approx([0.1] * 4)


def test_a_drop_beyond_change_switches_for_three_years():
    # step 1 (2009): road drops by 2 (> 1.5) -> roads model from 2009; window: t < 2009 + 3
    regs, pot = _run([10, 8, 8, 8, 8, 8])
    assert regs == pytest.approx([0.1, 0.8, 0.8, 0.8, 0.1, 0.1])
    assert pot.alternate_model[0, 0] == 0.0   # reset at 2012 (= 2009 + 3)


def test_a_drop_not_beyond_change_does_not_switch():
    regs, _ = _run([10, 9, 8.5])              # drops of 1 and 0.5, never more than 1.5
    assert regs == pytest.approx([0.1, 0.1, 0.1])


def test_change_zero_never_switches():
    regs, _ = _run([10, 0, 0], roads=RoadsModelSpec(attrs=["road"], const=0.8, change=0))
    assert regs == pytest.approx([0.1, 0.1, 0.1])


def test_a_rise_switches_when_change_is_positive():
    regs, _ = _run([0, 2, 2], roads=RoadsModelSpec(attrs=["road"], const=0.8, change=1.5))
    assert regs == pytest.approx([0.1, 0.8, 0.8])


def test_the_time_is_the_year_not_the_step():
    # with times below 3 the window (t < alternate_model + 3, alternate_model = 0) is open from the start
    regs, _ = _run([10, 10, 10, 10], start_year=0)
    assert regs == pytest.approx([0.8, 0.8, 0.8, 0.1])


def test_every_cell_is_in_region_one():
    regs, _ = _run([10, 10], region=7)        # the Lua's verify sets cell.region = 1
    assert regs == pytest.approx([0.1, 0.1])


def test_start_year_is_required():
    with pytest.raises(TypeError, match="start_year"):
        _run([10], start_year=None)
