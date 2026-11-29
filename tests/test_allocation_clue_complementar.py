"""
AllocationClueLike._apply_complementar: the complementary class and, when the
other classes sum to more than 1, where the excess goes.

LuccME (AllocationCClueLike.lua): the complementary class becomes 1 - total;
if that is negative it is set to 0 and the excess is taken from the largest
of the other classes, never from landUseNoData, with no clip at 0. Lab09 (in
disslucc-benchmark) is the first lab that reaches this branch.
"""
from __future__ import annotations

import numpy as np
from dissmodel.core import Environment
from dissmodel.geo.raster.backend import RasterBackend

from disslucc import AllocationClueLike, AllocationSpec

LUS = ["f", "d", "outros"]


class _Demand:
    def get_current_lu_demand(self, i):
        return 0.0

    def get_current_lu_direction(self, i):
        return 1


class _Potential:
    def modify(self, r_number, lu_idx, direction):
        pass


def _alloc(values: dict, land_use_no_data=None):
    shape = np.asarray(next(iter(values.values()))).shape
    backend = RasterBackend(shape=shape)
    for lu in LUS:
        backend.set(lu, np.asarray(values[lu], dtype=np.float32))
    Environment(end_time=0)
    alloc = AllocationClueLike(
        backend=backend, demand=_Demand(), potential=_Potential(), land_use_types=LUS,
        static={"f": 0, "d": 0, "outros": 1}, complementar_lu="f", cell_area=1.0,
        allocation_data=[AllocationSpec() for _ in LUS], land_use_no_data=land_use_no_data,
    )
    return alloc, backend


def test_complementary_class_is_one_minus_the_others():
    alloc, b = _alloc({"f": [[0.9]], "d": [[0.3]], "outros": [[0.5]]})
    alloc._apply_complementar()
    np.testing.assert_allclose(b.get("f")[0, 0], 1 - 0.3 - 0.5, atol=1e-7)


def test_excess_comes_from_the_largest_class_that_is_not_no_data():
    # d + outros = 1.04 > 1: f -> 0; the excess 0.04 comes out of d (outros is no-data), as in TerraME
    alloc, b = _alloc({"f": [[0.0]], "d": [[0.06]], "outros": [[0.98]]}, land_use_no_data="outros")
    alloc._apply_complementar()
    assert b.get("f")[0, 0] == 0.0
    np.testing.assert_allclose(b.get("d")[0, 0], 0.02, atol=1e-7)
    assert b.get("outros")[0, 0] == np.float32(0.98)


def test_without_no_data_the_largest_other_class_absorbs_it():
    alloc, b = _alloc({"f": [[0.0]], "d": [[0.06]], "outros": [[0.98]]})
    alloc._apply_complementar()
    np.testing.assert_allclose(b.get("outros")[0, 0], 0.94, atol=1e-7)
    assert b.get("d")[0, 0] == np.float32(0.06)


def test_no_clip_at_zero_as_in_the_lua():
    # excess 0.5 larger than d (0.2): LuccME leaves d negative
    alloc, b = _alloc({"f": [[0.0]], "d": [[0.2]], "outros": [[1.3]]}, land_use_no_data="outros")
    alloc._apply_complementar()
    np.testing.assert_allclose(b.get("d")[0, 0], -0.3, atol=1e-6)
