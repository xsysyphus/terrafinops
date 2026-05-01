"""Analysis modules: cost calculation, risk detection, pattern matching, ML, carbon, simulation."""

from terrafinops.analysis.carbon import CarbonFootprintEstimator, CarbonReport
from terrafinops.analysis.cost_calculator import (
    CostCalculator,
    CostEstimate,
    ResourceCost,
)
from terrafinops.analysis.pattern_matcher import PatternMatch, PatternMatcher
from terrafinops.analysis.risk_detector import RiskDetector, RiskFinding, RiskLevel
from terrafinops.analysis.simulation import (
    CostSimulator,
    SimulationReport,
    SimulationScenario,
)

__all__ = [
    "CostCalculator",
    "CostEstimate",
    "ResourceCost",
    "RiskDetector",
    "RiskFinding",
    "RiskLevel",
    "PatternMatcher",
    "PatternMatch",
    "CarbonFootprintEstimator",
    "CarbonReport",
    "CostSimulator",
    "SimulationReport",
    "SimulationScenario",
]
