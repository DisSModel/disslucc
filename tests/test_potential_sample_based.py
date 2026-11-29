"""
PotentialDSampleBased (Lab18) and PotentialCSampleBased (Lab09).

Agreement with TerraME on Lab18 is checked in LambdaGeo/disslucc-benchmark
(the n + 1 mean is what the golden needs: with sum / n, f_pot is 2.5e-4 off);
these tests pin each rule and quirk of the Lua.
"""
from __future__ import annotations

import numpy as np
import pytest
from dissmodel.core import Environment
from dissmodel.geo.raster.backend import RasterBackend

from disslucc import PotentialCSampleBased, PotentialDSampleBased, SampleBasedSpec

LUS = ["f", "d", "o"]


def _run(cls, f, drivers, specs, mask=None):
    f = np.asarray(f, dtype=np.float32)
    backend = RasterBackend(shape=f.shape)
    backend.set("f", f)
    backend.set("d", (1 - f).astype(np.float32))
    backend.set("o", np.zeros(f.shape, dtype=np.float32))
    for name, arr in drivers.items():
        backend.set(name, np.asarray(arr))
    if mask is not None:
        backend.set("mask", np.asarray(mask, dtype=np.float32))
    env = Environment(end_time=0)
    pot = cls(backend=backend, potential_data=[specs], land_use_types=LUS)
    env.run()
    return backend, pot


def test_score_uses_the_sample_mean_over_n_plus_one():
    # sample (f cells): x = 2, 4 -> avg = 6 / 3 = 2 (not 3); range [2, 4]
    f = [[1, 1, 0, 0]]
    b, _ = _run(PotentialDSampleBased, f, {"x": [[2.0, 4.0, 3.0, 5.0]]},
                [SampleBasedSpec(attributes_perc=["x"]), SampleBasedSpec(), SampleBasedSpec()])
    # x = 3: |1 - |2 - 3| / 2| = 0.5; x = 4: |1 - 2/2| = 0 -> no positive score -> 0/0 -> NaN -> 1
    # x = 5 is out of range -> 0
    np.testing.assert_allclose(b.get("f_pot"), [[1.0, 1.0, 0.5, 0.0]])


def test_mean_of_positive_scores_capped_at_one():
    f = [[1, 1, 1, 0]]
    drivers = {"x": [[1.0, 2.0, 9.0, 1.0]], "y": [[1.0, 1.0, 1.0, 1.0]]}
    b, _ = _run(PotentialDSampleBased, f, drivers,
                [SampleBasedSpec(attributes_perc=["x", "y"]), SampleBasedSpec(), SampleBasedSpec()])
    # avg_x = 12 / 4 = 3, avg_y = 3 / 4; cell 3 (x=1, y=1): |1 - 2/3| = 1/3, |1 - 0.25/0.75| = 2/3 -> 0.5
    assert b.get("f_pot")[0, 3] == pytest.approx(0.5)
    # cell 2 (x=9): |1 - 6/3| = 1 and 2/3 -> mean 5/6
    assert b.get("f_pot")[0, 2] == pytest.approx((1 + 2 / 3) / 2)


def test_non_positive_mean_divides_by_point_one():
    f = [[1, 0]]
    b, _ = _run(PotentialDSampleBased, f, {"x": [[0.0, 0.0]]},
                [SampleBasedSpec(attributes_perc=["x"]), SampleBasedSpec(), SampleBasedSpec()])
    # avg = 0 -> divisor 0.1: |1 - 0 / 0.1| = 1 for both cells (both in [0, 0])
    np.testing.assert_allclose(b.get("f_pot"), [[1.0, 1.0]])


def test_class_attributes_pass_when_the_value_is_in_the_sample():
    f = [[1, 1, 0, 0]]
    b, _ = _run(PotentialDSampleBased, f, {"soil": [[3, 7, 7, 5]]},
                [SampleBasedSpec(attributes_class=["soil"]), SampleBasedSpec(), SampleBasedSpec()])
    # only class attributes: no score -> NaN -> 1 where the value was seen, 0 elsewhere
    np.testing.assert_array_equal(b.get("f_pot"), [[1.0, 1.0, 1.0, 0.0]])


def test_only_the_first_75_class_values_are_checked():
    n = 80
    soil = np.arange(n, dtype=float).reshape(1, n)
    f = np.ones((1, n))
    b, _ = _run(PotentialDSampleBased, f, {"soil": soil},
                [SampleBasedSpec(attributes_class=["soil"]), SampleBasedSpec(), SampleBasedSpec()])
    pot = b.get("f_pot").ravel()
    # cells in TerraME id order: C0L0, C10L0, C11L0, ... -> the first 75 values seen in that order pass
    from disslucc.components.allocation.clue_s_neigh_ordering import terrame_id_order
    order = terrame_id_order(np.ones((1, n), dtype=bool))
    assert pot[order[:75]].tolist() == [1.0] * 75 and pot[order[75:]].tolist() == [0.0] * 5


def test_empty_sample_gives_zero_and_no_attributes_gives_zero():
    f = [[0, 0]]
    b, _ = _run(PotentialDSampleBased, f, {"x": [[1.0, 2.0]]},
                [SampleBasedSpec(attributes_perc=["x"]), SampleBasedSpec(), SampleBasedSpec()])
    np.testing.assert_array_equal(b.get("f_pot"), [[0.0, 0.0]])   # min 1e9 / max -1e9: nobody passes
    np.testing.assert_array_equal(b.get("o_pot"), [[0.0, 0.0]])   # no attribute


def test_continuous_sample_threshold_and_modify():
    f = [[0.9, 0.4, 0.95]]
    drivers = {"x": [[1.0, 2.0, 1.0]]}
    specs = [SampleBasedSpec(cell_use_percentage=90, attributes_perc=["x"]), SampleBasedSpec(), SampleBasedSpec()]
    b, pot = _run(PotentialCSampleBased, f, drivers, specs)
    # sample: cells with f >= 0.9 (x = 1, 1): range [1, 1], avg 2/3; the middle cell (x = 2) is out
    assert b.get("f_pot")[0, 1] == 0.0
    assert b.get("f_pot")[0, 0] == pytest.approx(abs(1 - abs(2 / 3 - 1) / (2 / 3)))
    before = b.get("f_pot").copy()
    pot.modify(1, 0, -1)                                          # every cell -0.1, as in the Lua
    np.testing.assert_allclose(b.get("f_pot"), before - 0.1)


def test_discrete_modify_is_a_no_op():
    b, pot = _run(PotentialDSampleBased, [[1, 0]], {"x": [[1.0, 1.0]]},
                  [SampleBasedSpec(attributes_perc=["x"]), SampleBasedSpec(), SampleBasedSpec()])
    before = b.get("f_pot").copy()
    pot.modify(1, 0, 1)
    np.testing.assert_array_equal(b.get("f_pot"), before)


def test_one_spec_per_land_use_type():
    with pytest.raises(ValueError, match="specs for 3 land use types"):
        _run(PotentialDSampleBased, [[1]], {}, [SampleBasedSpec()] * 2)
