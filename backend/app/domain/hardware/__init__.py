"""Semiconductor and datacenter hardware automation domain."""

from .engine import HardwareAutomationEngine
from .models import (
    CompatibilityFinding,
    CompatibilityReport,
    CPUInventory,
    DependencyBlastRadius,
    DriverCompatibilityRule,
    FanHealthReading,
    FirmwareCompatibilityRule,
    FleetHealthSummary,
    GPUInventory,
    HardwareSoftwareDependency,
    MemoryErrorReading,
    NICSwitchInventory,
    ServerInventory,
    StorageInventory,
    TelemetryAnomaly,
    TelemetrySample,
)
from .synthetic_fleet import build_synthetic_fleet

__all__ = [
    "CPUInventory",
    "CompatibilityFinding",
    "CompatibilityReport",
    "DependencyBlastRadius",
    "DriverCompatibilityRule",
    "FanHealthReading",
    "FirmwareCompatibilityRule",
    "FleetHealthSummary",
    "GPUInventory",
    "HardwareAutomationEngine",
    "HardwareSoftwareDependency",
    "MemoryErrorReading",
    "NICSwitchInventory",
    "ServerInventory",
    "StorageInventory",
    "TelemetryAnomaly",
    "TelemetrySample",
    "build_synthetic_fleet",
]
