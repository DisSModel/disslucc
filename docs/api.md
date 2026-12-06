# API — disslucc

Reference for all public classes and functions. Every parameter listed
was extracted from the real signature (`inspect.signature`), not from
memory.

```python
import disslucc as d
```

exposes everything below directly (`d.PotentialLinearRegression`, etc.)
-- no need to import from submodules.

**Names.** A component ported from a LuccME component keeps LuccME's name,
with its `C` (continuous) or `D` (discrete) prefix -- `PotentialCSampleBased`
is LuccME's `PotentialCSampleBased`, `AllocationDClueSNeighOrdering` is
`AllocationDClueSNeighOrdering` -- so a LuccME model reads across directly.
The first components ported keep the names they were released with
(`PotentialLinearRegression` is LuccME's `PotentialCLinearRegression`,
`AllocationClueLike` its `AllocationCClueLike`, `PotentialSpatialLagRegression`
its `PotentialCSpatialLagRegression`). Each section below names its LuccME
component and the LuccME lab that checks it (in
[disslucc-benchmark](https://github.com/LambdaGeo/disslucc-benchmark)).

**Cell order.** Where LuccME's result depends on the order of `cs.cells` (ties
in a sort, values carried from one cell to the next), the components take
`cell_order` (flat raster indices) and default to TerraME's order: the cells'
ids `"C{col}L{row}"` sorted as text (`C100L5` before `C41L197`). It is
`disslucc.cellspace.terrame_id_order(mask)`, if you need it outside a component.

---

## Demand

### `DemandPreComputedValues`

Land use demand precomputed per step. It's a `dissmodel.core.Model`
-- registers itself in the active `Environment` when constructed.

```python
DemandPreComputedValues(
    annual_demand: list[list[float]],  # [step][class], step 0 = env.now()==0
    land_use_types: list[str],          # class names, same order as the columns
)
```

Use `load_demand_csv()` to build `annual_demand` from a CSV instead of
writing the list by hand.

Implements `DemandProtocol`:

| Method | Returns |
|---|---|
| `get_current_lu_demand(i)` | demand for class `i` at the current step |
| `get_previous_lu_demand(i)` | demand for class `i` at the previous step |
| `get_current_lu_direction(i)` | `1` growing, `-1` shrinking, `0` stable |
| `change_lu_direction(i)` | flips and returns the direction (used by Allocation when elasticity saturates) |

### `DemandInline`

Same as `DemandPreComputedValues`, but takes the matrix directly as a
Python list (`values`) instead of `annual_demand` coming from a CSV.
**Doesn't exist in the original repository** -- convenience for
scripts, no external file needed.

```python
DemandInline(values: list[list[float]], land_use_types: list[str])
```

### `DemandComputeTwoDates` and `DemandComputeThreeDates`

Demand computed from the land-use layers instead of a table (LuccME's
components of the same names). The start-year area of each class is read
from the layers at construction; the later area(s) from other columns of the
layer (for example `f2014`); the years in between are interpolated linearly.
Both subclass `DemandPreComputedValues`, so they implement the same
`DemandProtocol`. Create them **before** `env.run()`.

```python
DemandComputeTwoDates(
    backend,                          # layers: land_use_types + final_land_use_types (+ optional "mask")
    land_use_types: list[str],        # e.g. ["f", "d", "outros"], layers at start_year
    final_land_use_types: list[str],  # e.g. ["f2014", "d2014", "outros"], same order
    start_year: int, end_year: int,   # rows = end_year - start_year + 1
    final_year: int,                  # year the final layers describe
    cell_area: float,                 # unit of the demand
    direction_for_interpolation: list[str] | None = None,  # "Increase" / "Decrease" per class
)

DemandComputeThreeDates(
    backend, land_use_types,
    middle_land_use_types,            # e.g. ["f2011", "d2011", "outros"]
    final_land_use_types,
    start_year, end_year, middle_year, final_year,   # start < middle < final
    cell_area, direction_for_interpolation=None,
)
```

Rounding follows LuccME: each year adds the step to the **already rounded**
previous demand and rounds half up (`floor(x + 0.5)`); the reference years are
set to their exact area, rounded. So the demand is integer-valued and can
differ by a few units from exact linear interpolation. The final year may lie
after `end_year` (lab17); beyond it the same step keeps being applied. With
float32 layers the areas carry float32 rounding: use float64 layers when the
demand must match a reference to the unit. The pure functions
`interpolate_two_dates` / `interpolate_three_dates` (areas in, rows out) are
exported from `disslucc.components.demand` too.

### `load_demand_csv(raw: str, land_use_types: list[str]) -> list[list[float]]`

Parses a CSV with one column per class, one row per step. Column order
in the CSV doesn't need to match `land_use_types` -- mapping is by
header name.

```python
from disslucc.components.demand import load_demand_csv
annual_demand = load_demand_csv(Path("demand.csv").read_text(), ["f", "d", "outros"])
```

---

## Potential

### `PotentialLinearRegression` (continuous)

Potential for change via linear regression (Verburg et al. 1999).
Writes `<lu>_pot` to the backend -- that's what `AllocationClueLike`
reads.

```python
PotentialLinearRegression(
    backend,
    potential_data: list[list[RegressionSpec]],  # [region][class]
    demand,                                        # object with DemandProtocol
    land_use_types: list[str],
    land_use_no_data: str | None = None,  # array in [0,1]: scales potential down by (1 - value); NOT a binary exclusion mask
    region_attr: str = "region",           # region array in the backend; created as 1 if absent
)
```

`potential_data` is an outer list per REGION (the same scenario can
have different coefficients per zone) -- for a single-region scenario,
use a list with one element: `[[class1_spec, class2_spec, ...]]`.

Each step, `_adapt_constants()` adjusts the regression constant
proportionally to the change in demand -- it's the implicit "learning"
that keeps the model close to the target without manual recalibration.

### `PotentialDLogisticRegression` (discrete, CLUE-S)

Transition potential via logistic regression (Verburg et al. 2002).
**No raster version exists in the original repository** -- this one
was written following the same pattern as `PotentialLinearRegression`,
it's not a literal translation.

```python
PotentialDLogisticRegression(
    backend,
    potential_data: list[list[LogisticRegressionSpec]],
    land_use_types: list[str],
    region_attr: str = "region",
)
```

Writes two arrays per class: `<lu>_reg` (raw logistic probability) and
`<lu>_pot` (`prob + elasticity`, used by Allocation -- elasticity
reinforces the class a cell already has, "locking" pixels into their
current class).

Doesn't implement `.modify()` -- CLUE-S doesn't use per-potential
feedback, it adjusts a global correction vector in
`AllocationDClueSLike` instead (same behavior as the original).

---

### `PotentialSpatialLagRegression` (continuous)

Port of LuccME's `PotentialCSpatialLagRegression`, the potential of LuccME-BR.
For each class: `reg = newconst + Σ beta·x + ro·Y`, where `Y` is the mean share
of the class over the cell and its Moore neighbours (each share divided by
`1 - no-data share`; all-no-data neighbours left out); cells whose
`const + Σ beta·x + ro·Y` exceeds `max_reg` get 1, below `min_reg` get 0; then
`reg · (1 - no-data share)`, and `pot = reg - past share`. Writes `<lu>_pot` and
`<lu>_reg`.

```python
PotentialSpatialLagRegression(
    backend,
    potential_data: list[list[SpatialLagRegressionSpec]],  # [region][class]
    demand,                                  # DemandProtocol
    land_use_types: list[str],
    land_use_no_data: str | None = None,     # share of the no-data class, as in PotentialLinearRegression
    region_attr: str = "region",             # created as 1 if absent
    mask_attr: str = "mask",                 # cells that exist; created as 1 if absent
)
```

Unlike `PotentialLinearRegression`, the constant adaptation **accumulates**
(LuccME writes the adapted value back into `const` every step), and
`modify_driver(attr, rate)` ports LuccME's `modifyDriver` (used by
`AllocationClueLikeSaturation`). The pure function `spatial_lag_regression()`
in the same module computes one class, for tests and reuse.

### `PotentialDInverseDistanceRule` (discrete) -- Lab11

LuccME's `PotentialDInverseDistanceRule`. For each class, the sum over its
drivers of `beta · const / x` (`const` where `x <= 0`), capped at 1; a class
with no drivers gets 0. Reads neither the cell's class nor the step: the same
potential every step. Writes `<lu>_pot` (float64).

```python
PotentialDInverseDistanceRule(
    backend,
    potential_data: list[list[InverseDistanceRuleSpec]],  # [region][class]
    land_use_types: list[str],
    region_attr: str = "region",
)
```

### `PotentialDNeighInverseDistanceRule` (discrete) -- Lab12

LuccME's `PotentialDNeighInverseDistanceRule`: `numNeigh / totalNeigh` (the
share of the cell's Moore neighbours in the class) **plus** the rule above.
Only the rule is capped at 1, so the potential can exceed 1, as in the Lua.

```python
PotentialDNeighInverseDistanceRule(
    backend,
    potential_data: list[list[InverseDistanceRuleSpec]],
    land_use_types: list[str],
    region_attr: str = "region",
    mask_attr: str = "mask",                 # cells that exist
)
```

The neighbourhood is TerraME's default (`cs:createNeighborhood()`): the 8 Moore
neighbours, the cell itself excluded, only cells that exist -- a border cell
has fewer than 8 (`components/potential/neighbourhood.py`: `neighbour_counts`,
`neighbour_share`).

### `PotentialDNeighSimpleRule` (discrete) -- Lab10

LuccME's `PotentialDNeighSimpleRule`: `numNeigh / totalNeigh` (0 for a cell with
no neighbour). No parameters. The shares take few values, so many cells tie;
`AllocationDSimpleOrdering` breaks the ties as TerraME does.

```python
PotentialDNeighSimpleRule(backend, land_use_types: list[str], mask_attr: str = "mask")
```

LuccME's `filename` option (a GAL neighbourhood file) is not supported.

### `PotentialDLogisticRegressionNeighAttract` (discrete) -- Lab14

LuccME's `PotentialDLogisticRegressionNeighAttract`: the potential of
`PotentialDLogisticRegression` (`prob + elasticity`), times
`numNeigh / (totalNeigh · p)` when `numNeigh > totalNeigh · p - 1`
(`p = perc_neighbors_use`; the `- 1` is the Lua's: with 8 neighbours and
`p = 0.5` the factor applies from 4 neighbours on).

```python
PotentialDLogisticRegressionNeighAttract(
    backend,
    potential_data: list[list[NeighAttractSpec]],   # checked at setup
    land_use_types: list[str],
    region_attr: str = "region",
    mask_attr: str = "mask",
)
```

Kept as in the Lua: `totalNeigh · p == 0` (an isolated cell, or `p = 0`)
divides by zero (`inf`/`nan`).

### `PotentialDLogisticRegressionNeighAttractRepulsion` (discrete) -- Lab19, Lab20

LuccME's `PotentialDLogisticRegressionNeighAttractRepulsion`. With
`T = totalNeigh - 1`, `d = p · T` and `w = 0 if numNeigh < d else (numNeigh - d) / (T - d)`:

```
tau_<lu> = affinity[region][class of the cell][lu] · w     # written to the backend
pot      = prob + elasticity · tau                          # elasticity only if the cell is in lu
pot     *= numNeigh / (T · p)    if numNeigh > T · p - 1
```

`tau_<lu>` is what `AllocationDClueSLike` and `AllocationDClueSNeighOrdering`
add to the potential, `(1 + tau) · pot`.

```python
PotentialDLogisticRegressionNeighAttractRepulsion(
    backend,
    potential_data: list[list[NeighAttractSpec]],
    land_use_types: list[str],
    region_attr: str = "region",
    *,
    affinity_matrix: list[list[list[float]]],   # [region][cell's class][class]; required
    mask_attr: str = "mask",
    cell_order: np.ndarray | None = None,       # cs.cells order (see "Cell order")
)
```

Kept as in the Lua: `T` subtracts 1 from a neighbourhood that already excludes
the cell, so `w` can exceed 1; the elasticity acts only through `tau`;
divisions by zero give `inf`/`nan` (two Lab20 cells, NaN in TerraME too); a
cell in no class takes the class of the previous cell in `cs.cells` order.

### `PotentialDSampleBased` / `PotentialCSampleBased` -- Lab18 / Lab09

LuccME's `PotentialDSampleBased` and `PotentialCSampleBased`. For each class,
the *sample* is the region's cells currently in it (`== 1`, or `>=
cell_use_percentage / 100` in the continuous version); a cell passes when each
`attributes_perc` driver lies in the sample's [min, max] and each
`attributes_class` value was seen in the sample, and then scores
`min(mean of the positive |1 - |avg - x| / avg|, 1)`.

```python
PotentialDSampleBased(            # same signature for PotentialCSampleBased
    backend,
    potential_data: list[list[SampleBasedSpec]],
    land_use_types: list[str],
    region_attr: str = "region",
    mask_attr: str = "mask",
    cell_order: np.ndarray | None = None,
)
```

`modify(r_number, lu_idx, direction)` is a no-op in the discrete version and
adds `0.1 · direction` to the class's potential on every cell in the continuous
one, as in the Lua. Kept as in the Lua: `avg = sum / (n + 1)`; no positive
score gives `0/0 = NaN` and, since `NaN <= 1` is false, a potential of **1**;
`avg <= 0` is divided by 0.1; only the first 75 categorical values are checked;
the scores are written to every cell, not only the region's.

### `PotentialCSpatialLagLinearRegressionMix` (continuous) -- Lab08

LuccME's `PotentialCSpatialLagLinearRegressionMix`: `PotentialSpatialLagRegression`
plus an optional `roads_model` per class (`SpatialLagMixSpec.roads_model`). A
cell switches to the roads regression (`const + Σ beta·x`, no spatial lag) for
3 years once one of its `attrs` drops (`change < 0`) or rises (`change > 0`) by
more than `|change|` from the previous step; `change = 0` never switches.

```python
PotentialCSpatialLagLinearRegressionMix(
    backend,
    potential_data: list[list[SpatialLagMixSpec]],
    demand,
    land_use_types: list[str],
    land_use_no_data: str | None = None,
    region_attr: str = "region",              # ignored: every cell is in region 1, as in the Lua
    mask_attr: str = "mask",
    *,
    start_year: float,                        # required: LuccME's startTime (a year)
)
```

The roads model compares years: its time is `start_year` plus the steps run
(LuccME's event time), not the step number -- with the step number the 3-year
window would open at the start.

## Allocation

### `AllocationClueLike` (continuous)

CLUE allocation -- elasticity + iterative convergence + proportional
correction between classes + `complementar_lu`. Cell fraction in
`[0,1]`, not categorical.

```python
AllocationClueLike(
    backend,
    demand,                            # DemandProtocol
    potential,                         # PotentialProtocol (only uses .modify())
    land_use_types: list[str],
    static: dict[str, int],            # -1 follows demand | 0 free | 1 fixed, per class
    complementar_lu: str,               # class that absorbs the remainder (sum always = 1)
    cell_area: float,
    max_difference: float = 1643,       # convergence tolerance (scales with total area!)
    max_iteration: int = 1000,
    initial_elasticity: float = 0.1,
    min_elasticity: float = 0.001,
    max_elasticity: float = 1.5,
    allocation_data: list[AllocationSpec] | None = None,  # min/max per class, in land_use_types order
    cell_correction: bool = True,       # False reproduces TerraME (see below)
    land_use_no_data: str | None = None,  # LuccME's landUseNoData (see below)
)
```

> `land_use_no_data`: when the classes other than `complementar_lu` sum to more
> than 1 in a cell, `complementar_lu` becomes 0 and the excess is taken from the
> largest of the others -- never from `land_use_no_data`, as in LuccME. Pass the
> same no-data class you give the potential (e.g. `"outros"`); without it, every
> class can absorb the excess. As in the Lua, the result is not clipped at 0.

> `cell_correction=True` (default) runs `_correct_cell_change`, which brings
> each cell's classes back to a total of 1. LuccME meant to do the same, but its
> `correctCellChange` never runs (the guard reads `cell.regionregionAloc`, a typo,
> in `AllocationCClueLike.lua`). So the default is the intended algorithm and
> differs from TerraME; `cell_correction=False` reproduces TerraME year by year
> (`tests/test_goldens_per_year.py`).
>
> After a run, `iterations_per_step` lists the convergence-loop iterations of
> each step, same meaning as LuccME's "Number of iterations" (0 = first
> allocation accepted).

> `max_difference` has to be calibrated to the scenario's scale -- the
> default (1643) is the value used in the real Lab1 (~900k ha). In a
> synthetic scenario with 900 cells, using the default never triggers
> the iteration; lower it to something like `5.0`.

Reads `backend.get(lu + "_pot")` directly (doesn't call
`potential.get_potential()` -- that indirection only existed on an
experimental branch of the original repository, not on `main`).

### `AllocationDClueSLike` (discrete, CLUE-S)

Cell-by-cell competition allocation with a transition matrix. Each
cell belongs to exactly one class (binary 0/1 array).
**New raster version, no equivalent in the original** (same situation
as `PotentialDLogisticRegression`).

```python
AllocationDClueSLike(
    backend,
    demand,                                       # DemandProtocol
    land_use_types: list[str],
    transition_matrix: list[list[list[int]]],      # [region][from][to], 1=allowed
    cell_area: float = 1.0,
    max_difference: float = 10.0,
    max_iteration: int = 2000,
    factor_iteration: float = 0.0001,               # correction-vector adjustment rate
    region_attr: str = "region",
)
```

Optional `tau_<lu>` arrays in the backend act as per-cell/class
attraction/repulsion; if absent, `tau=0` (default behavior).

After a run, `iterations_per_step` lists the convergence-loop iterations of
each step (the largest `n` in LuccME's `Iteration -> n` log; 0 = first pass
accepted). It matches TerraME in every year of `lab15_md10` (0, 67, 56, 56, 61, 61).

---

### `AllocationClueLikeSaturation` (continuous)

Port of LuccME's `AllocationCClueLikeSaturation`, the allocation of LuccME-BR:
`AllocationClueLike`'s CLUE loop plus a per-cell **saturation indicator** —
the share of the available area (not no-data, not protected) no longer in
`complementar_lu`, averaged over the 3 × 3 window with the cell, recomputed each
step. Where it exceeds a class's `change_limiar_value`, the change in the
demand's direction is halved or capped at `max_change_above_limiar`.

```python
AllocationClueLikeSaturation(
    backend,
    demand,                                   # DemandProtocol
    potential,                                # RegionalPotentialProtocol
    land_use_types: list[str],
    allocation_data: list[list[SaturationAllocationSpec]],  # [region][class], static per class
    complementar_lu: str,
    cell_area: float,
    land_use_no_data: str | None = None,
    attr_protection: str | None = None,       # protected share, left out of the indicator
    saturation_indicator: str = "saturationLimiar",  # array written each step
    max_difference: float = 1643,
    max_iteration: int = 1000,
    initial_elasticity: float = 0.1,
    min_elasticity: float = 0.001,
    max_elasticity: float = 1.5,
    region_attr: str = "regionAloc",
    mask_attr: str = "mask",
    order_attr: str | None = None,            # LuccME's cell order (see below); default row-major
)
```

> Unlike `AllocationClueLike`, this is LuccME's own `correctCellChange`, which
> runs in the Saturation variant (the region test is spelled right there). Its
> `BACKP` is declared outside the loop over cells, so a cell that lowers it lowers
> it for the cells visited after it: the result depends on the order of the
> cells, which `order_attr` gives (TerraME visits them in the order of the layer).
>
> `iterations_per_step` and `max_error_per_step` record, per step, what LuccME
> logs as "Number of iterations" and "Maximum error".

### `AllocationDSimpleOrdering` (discrete) -- Lab10 to Lab13

LuccME's `AllocationDSimpleOrdering`. No convergence loop: each class, in
`land_use_types` order (except `land_use_no_data`), takes the not-yet-allocated
cells with the highest `<lu>_pot`, as many as its demand; `max_difference` only
checks `Σ|demand - allocated|` afterwards (`RuntimeError` where LuccME exits).

```python
AllocationDSimpleOrdering(
    backend,
    demand,                                  # DemandProtocol
    land_use_types: list[str],
    land_use_no_data: str | None = None,     # cells in it never change
    cell_area: float = 1.0,
    max_difference: float = 0.0,
    cell_order: np.ndarray | None = None,    # cs.cells order (see "Cell order")
)
```

Ties are broken as in TerraME: the candidates, in `cs.cells` order, are sorted
with a step-by-step port of Lua 5.3's `table.sort` (`allocation/lua_sort.py`), a
quicksort, not stable. If Lua would have drawn a clock-based pivot (very
unbalanced partitions) the order cannot be reproduced, not even by TerraME,
and a `RuntimeWarning` says so. Kept as in the Lua: the number of cells taken
is compared with a demand in area units (`j <= dem` and `j <= n · cellArea`).
After a run, `difference_per_step` lists `Σ|demand - allocated|` per step.

### `AllocationDClueSNeighOrdering` (discrete) -- Lab19, Lab21

LuccME's `AllocationDClueSNeighOrdering`: `AllocationDClueSLike` (same
arguments) plus the Lua's "ordering" block, which runs once per step before the
convergence loop. Read literally, the block does not order the cells: it swaps
the `<lu>_out` values upward while cell k's `(1 + tau) · pot` beats the cell
above. So **the classes are the same as `AllocationDClueSLike`'s**; what differs
is `<lu>_out`, LuccME's output, which this class writes.

```python
AllocationDClueSNeighOrdering(
    backend, demand, land_use_types, transition_matrix,   # as AllocationDClueSLike
    ...,
    cell_order: np.ndarray | None = None,                  # cs.cells order (see "Cell order")
)
```

LuccME's `changeUse` writes `_out` only for a cell's class before and after
each pass, so the other classes keep the block's values: `<lu>_out` can sum
to more or less than 1 in a cell (428 cell-years in Lab21, 2,052 in Lab19,
all reproduced).

## Validation

### `pontius_millones(pred, ref) -> dict`

Pontius & Millones (2011) decomposition into quantity + allocation
disagreement. Accepts continuous `[0,1]` fraction OR `0/1` categorical
-- reduces exactly to the classic discrete formula in the binary case
(proof embedded in `validation/pontius.py`, run
`python3 src/disslucc/validation/pontius.py` to see the self-test).

```python
pontius_millones(pred: array-like, ref: array-like) -> {
    "n": int, "mae": float,
    "quantity_disagreement": float, "allocation_disagreement": float,
    "total_disagreement": float,  # == mae
}
```

`pred`/`ref` are the per-cell value of **one class** -- to compare
several classes, call once per class.

### `confusion_metrics(pred, ref, threshold=0.5) -> dict`

Accuracy/precision/recall/F1, binarizes at `threshold` before
comparing. Only makes sense for categorical comparison -- for
genuinely continuous maps, use `pontius_millones()` without binarizing
(binarizing throws away fractional information).

```python
confusion_metrics(pred, ref, threshold=0.5) -> {
    "n": int, "tp": int, "tn": int, "fp": int, "fn": int,
    "accuracy": float,  # in %
    "precision": float, "recall": float, "f1": float,
}
```

---

## Schemas (`disslucc.schemas`)

Plain dataclasses -- type validation, no logic.

```python
@dataclass
class RegressionSpec:
    const: float
    betas: dict[str, float] = {}
    is_log: bool = False          # if True, applies 10**reg before the clip

@dataclass
class LogisticRegressionSpec:
    const: float
    elasticity: float = 0.0
    betas: dict[str, float] = {}

@dataclass
class AllocationSpec:
    static: int = -1              # -1 follows demand | 0 free | 1 fixed
    min_value: float = 0.0
    max_value: float = 1.0
    min_change: float = 0.0
    max_change: float = 1.0

@dataclass
class SpatialLagRegressionSpec:
    const: float                  # adapted every step, cumulatively
    ro: float                     # spatial autoregressive coefficient
    betas: dict[str, float] = {}
    is_log: bool = False
    min_reg: float = 0.0
    max_reg: float = 1.0

@dataclass
class SaturationAllocationSpec:
    static: int = -1
    min_value: float = 0.0
    max_value: float = 1.0
    min_change: float = 0.0
    max_change: float = 1.0
    change_limiar_value: float = 1.0      # saturation above this limits the change...
    max_change_above_limiar: float = 0.0  # ...to half, or to this

@dataclass
class InverseDistanceRuleSpec:            # PotentialD(Neigh)InverseDistanceRule
    const: float
    betas: dict[str, float] = {}

@dataclass
class NeighAttractSpec(LogisticRegressionSpec):   # ...NeighAttract, ...NeighAttractRepulsion
    perc_neighbors_use: float             # keyword-only, required

@dataclass
class SampleBasedSpec:                    # PotentialDSampleBased, PotentialCSampleBased
    cell_use_percentage: float = 100.0    # continuous only: share (%) above which a cell is in the sample
    attributes_perc: list[str] = []       # continuous drivers: [min, max] range and distance to the mean
    attributes_class: list[str] = []      # categorical drivers: value seen in the sample

@dataclass
class RoadsModelSpec:                     # SpatialLagMixSpec.roads_model
    attrs: list[str] = []                 # drivers whose change switches the model
    const: float = 0.0
    change: float = 0.0                   # < 0: a drop beyond |change|; > 0: a rise; 0: never
    betas: dict[str, float] = {}

@dataclass
class SpatialLagMixSpec(SpatialLagRegressionSpec):   # PotentialCSpatialLagLinearRegressionMix
    roads_model: RoadsModelSpec | None = None
```

---

## Protocols (`disslucc.protocols`)

Contracts between roles -- `@runtime_checkable`, so
`isinstance(obj, DemandProtocol)` actually works at runtime.

```python
class DemandProtocol(Protocol):
    def get_current_lu_demand(self, lu_index: int) -> float: ...
    def get_previous_lu_demand(self, lu_index: int) -> float: ...
    def get_current_lu_direction(self, lu_index: int) -> int: ...
    def change_lu_direction(self, lu_index: int) -> int: ...

class PotentialProtocol(Protocol):
    def modify(self, r_number: int, lu_idx: int, direction: int) -> None: ...

class RegionalPotentialProtocol(PotentialProtocol, Protocol):   # AllocationClueLikeSaturation
    potential_data: list                                         # one entry per region
    def modify_driver(self, attr_protection: str, rate: float) -> None: ...
```

---

## Executors (`disslucc.executors`)

Second entry point, with automatic provenance (`ExperimentRecord`) --
coexists with direct construction in a script, doesn't replace it.
Not imported by `import disslucc` (heavier import, pulls in
`geopandas`/rasterization) -- import it explicitly:

```python
from disslucc.executors import LuccContinuousExecutor, LuccDiscreteExecutor
```

Each executor builds one fixed combination (continuous: linear + CLUE;
discrete: logistic + CLUE-S; saturation: spatial lag + saturation) -- see
`executors/base.py` for why they do not try to cover every combination. The
other components (Lab08 to Lab21) are used from a script.

### `LuccExecutorBase`

Base shared by `LuccContinuousExecutor`/`LuccDiscreteExecutor`,
extracted after measuring with `diff` that `validate()`/`load()` were
identical between the two and `save()` had the same skeleton -- not
premature abstraction. Provides:

- `validate()` -- checks `record.source.uri` and
  `self.required_parameters` (list of required keys, declared per
  subclass)
- `load()` -- a `.tif`/`.tiff` source is a **GeoTIFF with named bands**
  (a `name` tag per band, as `dissmodel.io.save_geotiff` writes): read as
  it is, with its georeference, after checking that every land use and
  driver has a band. Any other source is loaded as a GeoDataFrame via
  `load_dataset`, gets `column_map`, **and is already rasterized**
  (`vector_to_raster_backend`). Either way it returns the `RasterBackend`
  ready to use, not the GeoDataFrame.
  Same convention as the real `LUCCRasterExecutor`, checked against the
  source: rasterizing is expensive, it runs once inside `load()`,
  never inside `run()`.
- `save()` -- a default that serves both cases: writes the land-use
  bands (+ `"mask"`, if present) as a GeoTIFF to `record.output_path`
  -- local path or `s3://` (MinIO), via `dissmodel.io.raster.save_geotiff`
  -- then `record.metrics.update(result["metrics"])`, output checksum
  (of the written file), status, final log. `crs`/`transform` come
  straight off the `RasterBackend` (`load()` sets both, from the
  GeoTIFF or via `vector_to_raster_backend`). Same mechanism as
  `brmangue-dissmodel`'s `RasterExecutor.save()`.

`run(data, record)` remains abstract -- `data` arrives as the
`RasterBackend` already built (not the GeoDataFrame); subclasses just
run the model on top of it and return
`{"backend", "land_use_types", "metrics", "final_log"}`.

### `LuccContinuousExecutor`

`name = "lucc_continuous"`. Expects in `record.parameters`:

| Key | Type | Required |
|---|---|---|
| `land_use_types` | `list[str]` | yes |
| `demand_csv` | `str` (path) | yes |
| `potential_data` | `list[dict]` (one per class: `const`, `betas`, `is_log`) | yes |
| `static` | `dict[str, int]` | yes |
| `complementar_lu` | `str` | yes |
| `allocation_data` | `list[dict]` (`AllocationSpec` fields) | yes |
| `cell_area`, `n_steps`, `resolution`, `max_difference`, `land_use_no_data` | -- | no (defaults) |

`record.source.uri` points to the input shapefile/GeoDataFrame
(rasterized via `vector_to_raster_backend`, `resolution` parameter).

### `LuccDiscreteExecutor`

`name = "lucc_discrete"`. Same shape, swapping `potential_data` for
`LogisticRegressionSpec` specs (`const`, `elasticity`, `betas`) and
`static`/`complementar_lu`/`allocation_data` for `transition_matrix`
(`list[list[list[int]]]`, `[region][from][to]`).

### `LuccSaturationExecutor`

`name = "lucc_continuous_saturation"`: `DemandPreComputedValues` +
`PotentialSpatialLagRegression` + `AllocationClueLikeSaturation`, the
continuous model of LuccME-BR. Parameters as the components', plus:

- each `potential_data`/`allocation_data` entry names its class (`lu`) and,
  optionally, its `region` (default 1) — one entry per class per region;
- `record.source.uri` is usually a **GeoTIFF with named bands** (read by the
  base's `load()`): land uses, drivers and, optionally, `mask`,
  `region`/`regionAloc` and the cell order (`order_attr`);
- `save_steps: list[int]` writes those steps too, as `<output>_step<k>.tif`.

`examples/dissmodel-configs/lucc_saturation.toml` is LuccME's lab03;
`tests/test_executor_saturation.py` runs it through the local CLI and matches
the lab03 golden:

```bash
python -m disslucc.executors.saturation run \
    --toml examples/dissmodel-configs/lucc_saturation.toml \
    --input cellspace.tif --param demand_csv=demand.csv --output out.tif
```

### Example

```python
from dissmodel.executor import ExperimentRecord
from dissmodel.executor.runner import execute_lifecycle
from disslucc.executors import LuccContinuousExecutor

record = ExperimentRecord(
    model_name=LuccContinuousExecutor.name,
    source={"uri": "my_shapefile.zip"},
    parameters={...},
)
record, timings = execute_lifecycle(LuccContinuousExecutor(), record)
print(record.metrics, record.artifacts, record.source.checksum)
```

See `examples/run_lab1_via_executor.py` and
`examples/run_lab15_via_executor.py` for a full example with real data.

### Registering with `dissmodel-configs` (TOML)

The Executors are also the entry point registered in
[`dissmodel-configs`](https://github.com/DisSModel/dissmodel-configs)
for running on `dissmodel-platform`, and (as of the `dissmodel` fix
below) runnable locally too, via `dissmodel.executor.cli.run_cli`
(`continuous.py`/`discrete.py` each have an `if __name__ == "__main__"`
block):

```bash
python -m disslucc.executors.continuous run \
  --toml examples/dissmodel-configs/lucc_continuous.toml \
  --input data/input/csAC.zip \
  --param demand_csv=data/input/examples_demand_lab1.csv
```

`examples/dissmodel-configs/` has one TOML per executor --
[`lucc_continuous.toml`](https://github.com/DisSModel/disslucc/blob/main/examples/dissmodel-configs/lucc_continuous.toml)
and
[`lucc_discrete.toml`](https://github.com/DisSModel/disslucc/blob/main/examples/dissmodel-configs/lucc_discrete.toml)
-- each encoding the exact same coefficients as its `*_via_executor.py`
sibling above (verified: same final metrics, same output checksum for
the continuous/Lab1 case). Everything under `[model]` besides
`[model.parameters]` (`land_use_types`, `[[model.potential_data]]`,
`[[model.allocation_data]]`, `static`, `transition_matrix`, ...) is
what gets merged into `record.parameters` before `run()` is called --
by the platform when registered in `dissmodel-configs`, and (as of the
fix below) by `dissmodel.executor.cli` for local `--toml` runs too.
Table names match this package's own `required_parameters`
(`potential_data`/`allocation_data`, not the shorter `potential`/
`allocation` used in some other `dissmodel-configs` entries) --
`disslucc`'s executors read those keys as-is, with no renaming layer
of its own.

> **Fixed in `dissmodel` 0.6.4.** The local-`--toml` merge above
> didn't exist in `dissmodel`'s CLI before this was found (only
> `[model.parameters]` was ever read into `record.parameters`,
> matching the docstring's promise but not the code). A fix was
> written and validated (full `dissmodel` test suite + new regression
> tests for the merge, `mypy` clean, and this exact
> `lucc_continuous.toml`/`lucc_discrete.toml` run end-to-end through
> the real CLI with matching output checksums) and shipped in
> `dissmodel` 0.6.4 -- `disslucc` pins `dissmodel>=0.6.4`, so both
> commands above work as written. See `docs/decisions.md`, "TOML
> config example added for the executors path", for the full history.
