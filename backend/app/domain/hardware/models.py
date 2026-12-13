"""Typed hardware inventory, telemetry, compatibility, and dependency models."""

from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field


class ServerInventory(BaseModel):
    asset_id: str
    hostname: str
    rack: str
    u_position: int = Field(..., ge=1, le=52)
    manufacturer: str
    model: str
    serial_number: str
    bios_version: str
    bmc_firmware: str
    os_version: str
    kernel_version: str
    power_budget_watts: float = Field(..., gt=0)
    status: Literal["active", "degraded", "maintenance", "failed"] = "active"


class GPUInventory(BaseModel):
    asset_id: str
    server_id: str
    slot_index: int = Field(..., ge=0)
    manufacturer: str
    model: str
    architecture: str
    vram_gb: int = Field(..., gt=0)
    vbios_version: str
    driver_version: str
    cuda_version: Optional[str] = None
    tdp_watts: float = Field(..., gt=0)
    nvlink_enabled: bool = True
    status: Literal["active", "degraded", "failed"] = "active"


class CPUInventory(BaseModel):
    asset_id: str
    server_id: str
    socket_index: int = Field(..., ge=0)
    manufacturer: str
    model: str
    cores: int = Field(..., gt=0)
    threads: int = Field(..., gt=0)
    base_clock_ghz: float = Field(..., gt=0)
    microcode_version: str
    tdp_watts: float = Field(..., gt=0)
    status: Literal["active", "degraded", "failed"] = "active"


class NICSwitchInventory(BaseModel):
    asset_id: str
    role: Literal["nic", "switch"]
    server_id: Optional[str] = None
    rack: str
    manufacturer: str
    model: str
    fabric: Literal["infiniband", "ethernet", "roce"]
    link_speed_gbps: int = Field(..., gt=0)
    port_count: int = Field(1, ge=1)
    firmware_version: str
    driver_version: Optional[str] = None
    status: Literal["active", "degraded", "failed"] = "active"


class StorageInventory(BaseModel):
    asset_id: str
    server_id: str
    media_type: Literal["nvme", "ssd", "hdd"]
    manufacturer: str
    model: str
    capacity_tb: float = Field(..., gt=0)
    firmware_version: str
    wear_level_pct: float = Field(0.0, ge=0.0, le=100.0)
    smart_status: Literal["healthy", "warning", "critical"] = "healthy"


class FanHealthReading(BaseModel):
    fan_id: str
    rpm: float = Field(..., ge=0.0)
    min_safe_rpm: float = Field(1800.0, ge=0.0)
    max_rpm: float = Field(12000.0, gt=0.0)


class MemoryErrorReading(BaseModel):
    correctable_ecc: int = Field(0, ge=0)
    uncorrectable_ecc: int = Field(0, ge=0)
    retired_pages: int = Field(0, ge=0)


class TelemetrySample(BaseModel):
    timestamp: str
    asset_id: str
    asset_class: Literal["server", "gpu", "cpu", "nic", "switch", "storage"]
    temperature_c: Optional[float] = None
    power_watts: Optional[float] = None
    gpu_utilization_pct: Optional[float] = Field(None, ge=0.0, le=100.0)
    fans: List[FanHealthReading] = Field(default_factory=list)
    memory_errors: Optional[MemoryErrorReading] = None
    synthetic: bool = False


class TelemetryAnomaly(BaseModel):
    asset_id: str
    metric: str
    observed_value: Any
    threshold: Any
    severity: Literal["warning", "critical"]
    recommendation: str


class FirmwareCompatibilityRule(BaseModel):
    rule_id: str
    component_model: str
    min_firmware_version: str
    blocked_versions: List[str] = Field(default_factory=list)
    required_bmc_min: Optional[str] = None
    advisory: str


class DriverCompatibilityRule(BaseModel):
    rule_id: str
    hardware_model: str
    min_driver_version: str
    supported_os_prefixes: List[str] = Field(default_factory=list)
    required_cuda_prefix: Optional[str] = None
    advisory: str


class CompatibilityFinding(BaseModel):
    asset_id: str
    rule_id: str
    category: Literal["firmware", "driver"]
    compatible: bool
    severity: Literal["info", "warning", "critical"]
    details: str
    remediation: Optional[str] = None


class CompatibilityReport(BaseModel):
    total_checked: int
    compatible_count: int
    incompatible_count: int
    findings: List[CompatibilityFinding]


class HardwareSoftwareDependency(BaseModel):
    source_id: str
    source_layer: Literal["hardware", "firmware", "driver", "runtime", "workload"]
    target_id: str
    target_layer: Literal["hardware", "firmware", "driver", "runtime", "workload"]
    relationship: str = "depends_on"


class DependencyBlastRadius(BaseModel):
    root_id: str
    affected_nodes: List[str]
    affected_by_layer: Dict[str, List[str]]
    blast_radius_count: int
    risk_level: Literal["low", "medium", "high", "critical"]


class FleetHealthSummary(BaseModel):
    counts: Dict[str, int]
    total_assets: int
    total_power_watts: float
    avg_gpu_utilization_pct: Optional[float]
    active_anomalies: int
    critical_anomalies: int
    firmware_incompatible: int
    driver_incompatible: int
