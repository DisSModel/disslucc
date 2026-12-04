"""
disslucc -- raster-only, "script-first" port of disslucc-continuous
(main branch). See README for what was simplified and what wasn't
(the CLUE algorithm itself is faithful to the original).
"""
from .components.allocation import (
    AllocationClueLike,
    AllocationClueLikeSaturation,
    AllocationDClueSLike,
    AllocationDClueSNeighOrdering,
    AllocationDSimpleOrdering,
)
from .components.demand import (
    DemandComputeThreeDates,
    DemandComputeTwoDates,
    DemandInline,
    DemandPreComputedValues,
    load_demand_csv,
)
from .components.potential import (
    PotentialCSampleBased,
    PotentialCSpatialLagLinearRegressionMix,
    PotentialDInverseDistanceRule,
    PotentialDLogisticRegression,
    PotentialDLogisticRegressionNeighAttract,
    PotentialDLogisticRegressionNeighAttractRepulsion,
    PotentialDNeighInverseDistanceRule,
    PotentialDNeighSimpleRule,
    PotentialDSampleBased,
    PotentialLinearRegression,
    PotentialSpatialLagRegression,
)
from .protocols import DemandProtocol, PotentialProtocol, RegionalPotentialProtocol
from .schemas import (
    AllocationSpec,
    InverseDistanceRuleSpec,
    LogisticRegressionSpec,
    NeighAttractSpec,
    RegressionSpec,
    RoadsModelSpec,
    SampleBasedSpec,
    SaturationAllocationSpec,
    SpatialLagMixSpec,
    SpatialLagRegressionSpec,
)
from .validation import confusion_metrics, pontius_millones

# Explicit public API: these are re-exports (nothing here is used within
# this module itself), so without __all__ ruff's default rule set flags
# every one of them as an unused import.
__all__ = [
    "AllocationClueLike",
    "AllocationClueLikeSaturation",
    "AllocationDClueSLike",
    "AllocationDClueSNeighOrdering",
    "AllocationDSimpleOrdering",
    "AllocationSpec",
    "DemandComputeThreeDates",
    "DemandComputeTwoDates",
    "DemandInline",
    "DemandPreComputedValues",
    "DemandProtocol",
    "InverseDistanceRuleSpec",
    "LogisticRegressionSpec",
    "NeighAttractSpec",
    "PotentialCSampleBased",
    "PotentialCSpatialLagLinearRegressionMix",
    "PotentialDInverseDistanceRule",
    "PotentialDLogisticRegression",
    "PotentialDLogisticRegressionNeighAttract",
    "PotentialDLogisticRegressionNeighAttractRepulsion",
    "PotentialDNeighInverseDistanceRule",
    "PotentialDNeighSimpleRule",
    "PotentialDSampleBased",
    "PotentialLinearRegression",
    "PotentialProtocol",
    "PotentialSpatialLagRegression",
    "RegionalPotentialProtocol",
    "RegressionSpec",
    "RoadsModelSpec",
    "SampleBasedSpec",
    "SaturationAllocationSpec",
    "SpatialLagMixSpec",
    "SpatialLagRegressionSpec",
    "confusion_metrics",
    "load_demand_csv",
    "pontius_millones",
]
