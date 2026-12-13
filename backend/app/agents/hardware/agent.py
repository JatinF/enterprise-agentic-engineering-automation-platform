"""Hardware Engineering Agent for the enterprise platform.

Implements hardware inventory, specifications, diagnostics and failure analysis.
"""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional, cast

from pydantic import BaseModel, Field, field_validator


class HardwareAsset(BaseModel):
    """Represent a hardware asset in the inventory."""

    asset_id: str = Field(..., description="Unique asset identifier")
    asset_type: str = Field(..., description="Type: server, gpu, cpu, nic, switch, storage")
    manufacturer: str = Field(..., description="e.g., Dell, HPE, NVIDIA, AMD")
    model: str = Field(..., description="Product model")
    serial_number: str = Field(..., description="Hardware serial number")
    location: Optional[str] = Field(None, description="Rack/location")
    firmware_version: Optional[str] = Field(None, description="Current firmware")
    driver_version: Optional[str] = Field(None, description="Current driver")
    status: str = Field("active", description="active, degraded, failed")
    temperature: Optional[float] = Field(None, description="Current temperature (°C)")
    utilization: Optional[float] = Field(None, description="Current utilization (%)")
    power_consumption: Optional[float] = Field(None, description="Current power (W)")
    memory_errors: int = Field(0, description="Count of memory errors")
    device_health: str = Field("healthy", description="healthy, warning, critical")

    @field_validator("asset_type")
    def validate_asset_type(cls, v):
        allowed = ["server", "gpu", "cpu", "nic", "switch", "storage"]
        if v not in allowed:
            raise ValueError(f"asset_type must be one of {allowed}")
        return v

    @field_validator("status")
    def validate_status(cls, v):
        allowed = ["active", "degraded", "failed"]
        if v not in allowed:
            raise ValueError(f"status must be one of {allowed}")
        return v

    @field_validator("device_health")
    def validate_device_health(cls, v):
        allowed = ["healthy", "warning", "critical"]
        if v not in allowed:
            raise ValueError(f"device_health must be one of {allowed}")
        return v


class HardwareTelemetry(BaseModel):
    """Hardware telemetry data point."""

    timestamp: str = Field(..., description="ISO 8601 timestamp")
    asset_id: str = Field(..., description="Associated asset")
    temperature: Optional[float] = Field(None, description="CPU/GPU temperature (°C)")
    fan_speed: Optional[float] = Field(None, description="Fan speed (RPM)")
    power_draw: Optional[float] = Field(None, description="Power draw (W)")
    memory_usage: Optional[float] = Field(None, description="Memory usage (%)")
    cpu_usage: Optional[float] = Field(None, description="CPU usage (%)")
    error_count: int = Field(0, description="Error counter since last reading")

    @field_validator("timestamp")
    def validate_timestamp(cls, v):
        if not v.startswith("20") or "T" not in v:
            raise ValueError("timestamp must be ISO 8601 format")
        return v


class HardwareDiagnostic(BaseModel):
    """Hardware diagnostic result."""

    asset_id: str
    diagnostic_id: str = Field(..., description="Unique diagnostic identifier")
    timestamp: str = Field(..., description="ISO 8601 timestamp")
    anomalies: List[str] = Field(default_factory=list, description="Detected anomalies")
    failure_recommendations: List[str] = Field(
        default_factory=list, description="Recommended actions")
    severity: str = Field("info", description="info, warning, critical")
    telemetry_correlation: List[HardwareTelemetry] = Field(
        default_factory=list, description="Correlated telemetry data")
    root_cause: Optional[str] = Field(None, description="Identified root cause")
    resolved: bool = Field(False, description="Whether issue is resolved")

    @field_validator("severity")
    def validate_severity(cls, v):
        allowed = ["info", "warning", "critical"]
        if v not in allowed:
            raise ValueError(f"severity must be one of {allowed}")
        return v


class HardwareEngineeringAgent:
    """Hardware Engineering Agent responsible for:

    - Hardware inventory management and querying
    - Hardware telemetry collection and analysis
    - Hardware diagnostics and failure analysis
    - Component health monitoring and recommendations
    """

    def __init__(self, name: str = "hardware-engineering-agent", seed_synthetic: bool = True):
        from ...domain.hardware import HardwareAutomationEngine, build_synthetic_fleet

        self.name = name
        self.inventory: Dict[str, HardwareAsset] = {}
        self.telemetry_history: Dict[str, List[HardwareTelemetry]] = {}
        self.engine: HardwareAutomationEngine = (
            build_synthetic_fleet() if seed_synthetic else HardwareAutomationEngine()
        )

    async def execute(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """Execute hardware engineering tasks based on context.

        Supported operations:
        - inventory: Query or update legacy hardware inventory
        - diagnostics: Run diagnostic on specific asset
        - telemetry: Analyze telemetry data for anomalies
        - health_check: Perform health check on assets
        - fleet_summary: Summarize full semiconductor cluster fleet health
        - query_inventory: Query structured server/GPU/CPU/NIC/switch/storage inventory
        - record_telemetry: Ingest and evaluate structured telemetry sample
        - check_firmware: Validate firmware compatibility matrix
        - check_drivers: Validate driver compatibility matrix
        - dependency_blast_radius: Map hardware/software dependency blast radius
        """

        operation = context.get("operation", "fleet_summary" if "task" in context and "asset_id" not in context else "health_check")
        asset_id = context.get("asset_id")

        if operation == "inventory":
            return await self._handle_inventory(context)
        elif operation == "diagnostics":
            if not asset_id:
                raise ValueError("asset_id required for diagnostics operation")
            return await self._handle_diagnostics(context)
        elif operation == "telemetry":
            return await self._handle_telemetry(context)
        elif operation == "health_check":
            return await self._handle_health_check(context)
        elif operation == "fleet_summary":
            return {"status": "completed", "summary": self.engine.fleet_summary().model_dump()}
        elif operation == "query_inventory":
            return {
                "status": "completed",
                "inventory": self.engine.query_inventory(
                    asset_class=context.get("asset_class"),
                    server_id=context.get("server_id"),
                    rack=context.get("rack"),
                    status=context.get("status"),
                ),
            }
        elif operation == "record_telemetry":
            from ...domain.hardware.models import TelemetrySample

            sample_data = context.get("sample")
            if not sample_data:
                raise ValueError("sample required for record_telemetry operation")
            sample = sample_data if isinstance(sample_data, TelemetrySample) else TelemetrySample(**sample_data)
            anomalies = self.engine.record_telemetry(sample)
            return {
                "status": "completed",
                "asset_id": sample.asset_id,
                "anomalies": [a.model_dump() for a in anomalies],
                "anomaly_count": len(anomalies),
            }
        elif operation == "check_firmware":
            return {"status": "completed", "report": self.engine.check_firmware_compatibility().model_dump()}
        elif operation == "check_drivers":
            return {"status": "completed", "report": self.engine.check_driver_compatibility().model_dump()}
        elif operation == "dependency_blast_radius":
            root_id = context.get("root_id") or asset_id
            if not root_id:
                raise ValueError("root_id required for dependency_blast_radius operation")
            return {
                "status": "completed",
                "blast_radius": self.engine.map_dependency_blast_radius(root_id).model_dump(),
            }
        else:
            raise ValueError(f"Unknown operation: {operation}")

    async def _handle_inventory(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """Handle hardware inventory operations."""
        action = context.get("action", "query")

        if action == "query_all":
            assets = [asset.model_dump() for asset in self.inventory.values()]
            return {
                "status": "completed",
                "assets": assets,
                "total_count": len(assets),
            }
        elif action == "query_by_type":
            asset_type = context.get("asset_type")
            assets = [
                asset.model_dump() for asset in self.inventory.values()
                if asset.asset_type == asset_type
            ]
            return {
                "status": "completed",
                "assets": assets,
                "total_count": len(assets),
            }
        elif action == "add":
            asset_data = context.get("asset_data")
            if not asset_data:
                raise ValueError("asset_data required for add operation")
            try:
                asset = HardwareAsset(**asset_data)
                self.inventory[asset.asset_id] = asset
                return {
                    "status": "completed",
                    "asset_id": asset.asset_id,
                    "message": f"Asset {asset.asset_id} added to inventory",
                }
            except Exception as e:
                raise ValueError(f"Invalid asset data: {e}")
        elif action == "update":
            asset_id = context.get("asset_id")
            update_data = context.get("update_data")
            if not asset_id or not update_data:
                raise ValueError("asset_id and update_data required")
            if asset_id in self.inventory:
                asset = self.inventory[asset_id]
                for key, value in update_data.items():
                    if hasattr(asset, key):
                        setattr(asset, key, value)
                return {
                    "status": "completed",
                    "asset_id": asset_id,
                    "message": f"Asset {asset_id} updated",
                }
            raise ValueError(f"Asset {asset_id} not found in inventory")
        else:
            raise ValueError(f"Unknown inventory action: {action}")

    async def _handle_diagnostics(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """Handle hardware diagnostics operations."""
        asset_id = context.get("asset_id", "")

        if asset_id not in self.inventory:
            # Return diagnostic for unknown asset
            return {
                "status": "completed",
                "diagnostic_id": f"diag-{asset_id}-{len(self.inventory)}",
                "asset_id": asset_id,
                "anomalies": ["Asset not found in inventory - cannot perform full diagnostic"],
                "failure_recommendations": [
                    "Add asset to hardware inventory first",
                    "Verify asset connectivity and power",
                ],
                "severity": "warning",
                "root_cause": "Asset not registered in system",
                "resolved": False,
            }

        asset = self.inventory[asset_id]
        anomalies: List[str] = []
        recommendations: List[str] = []

        # Analyze telemetry if available
        telemetry = self.telemetry_history.get(asset_id, [])

        if asset.temperature is not None and asset.temperature > 85:
            anomalies.append(f"High temperature: {asset.temperature}°C")
            recommendations.append("Check cooling system and airflow")
            recommendations.append("Consider reducing load or increasing fan speed")

        if asset.utilization is not None and asset.utilization > 90:
            anomalies.append("High utilization detected")
            recommendations.append("Monitor for thermal throttling")

        if asset.power_consumption is not None and asset.power_consumption > 300:
            anomalies.append("High power consumption")
            recommendations.append("Verify power supply adequacy")

        if asset.memory_errors > 0:
            anomalies.append(f"{asset.memory_errors} memory errors detected")
            recommendations.append("Run memory diagnostics (memtest)")
            recommendations.append("Consider ECC memory upgrade")

        # Generate diagnostic ID
        diagnostic_id = f"diag-{asset_id}-{len(anomalies)}"

        # Create correlated telemetry
        correlated_telemetry = telemetry[-5:] if telemetry else []

        diagnostic = HardwareDiagnostic(
            asset_id=asset_id,
            diagnostic_id=diagnostic_id,
            timestamp=self._get_timestamp(),
            anomalies=anomalies,
            failure_recommendations=recommendations,
            severity="critical" if anomalies else "info",
            telemetry_correlation=correlated_telemetry,
            root_cause=self._determine_root_cause(anomalies, recommendations),
            resolved=False,
        )

        return {
            "status": "completed",
            "diagnostic": diagnostic.model_dump(),
        }

    async def _handle_telemetry(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """Handle telemetry analysis operations."""
        asset_id = context.get("asset_id", "")
        new_telemetry = context.get("telemetry")

        if not asset_id:
            raise ValueError("asset_id required for telemetry operation")

        if new_telemetry:
            # Add new telemetry reading
            if asset_id not in self.telemetry_history:
                self.telemetry_history[asset_id] = []

            # Validate and store
            try:
                telemetry_record = HardwareTelemetry(**new_telemetry)
                self.telemetry_history[asset_id].append(telemetry_record)

                # Keep only last 100 readings per asset
                if len(self.telemetry_history[asset_id]) > 100:
                    self.telemetry_history[asset_id] = self.telemetry_history[asset_id][-100:]

                return {
                    "status": "completed",
                    "message": f"Telemetry recorded for {asset_id}",
                    "total_readings": len(self.telemetry_history[asset_id]),
                }
            except Exception as e:
                raise ValueError(f"Invalid telemetry data: {e}")

        # Return recent telemetry
        history = self.telemetry_history.get(asset_id, [])
        return {
            "status": "completed",
            "asset_id": asset_id,
            "recent_readings": [t.model_dump() for t in history[-10:]],
            "total_readings": len(history),
        }

    async def _handle_health_check(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """Handle health check operations."""
        asset_id = context.get("asset_id", "")

        if asset_id and asset_id in self.inventory:
            asset = self.inventory[asset_id]
            # Run basic health checks
            issues: List[str] = []

            if asset.temperature is not None and asset.temperature > 80:
                issues.append("Temperature above threshold")
            if asset.utilization is not None and asset.utilization > 85:
                issues.append("High utilization")
            if asset.memory_errors > 5:
                issues.append("High memory error count")
            if asset.power_consumption is not None and asset.power_consumption > 250:
                issues.append("High power consumption")

            health_status = "critical" if issues else "healthy"

            return {
                "status": "completed",
                "asset_id": asset_id,
                "health_status": health_status,
                "issues": issues,
                "asset_type": asset.asset_type,
            }

        # Health check all assets
        results = []
        for aid, asset in self.inventory.items():
            check_result = await self._handle_health_check({"asset_id": aid})
            results.append(check_result)

        return {
            "status": "completed",
            "total_assets_checked": len(results),
            "healthy_assets": sum(1 for r in results if r.get("health_status") == "healthy"),
            "results": results,
        }

    @staticmethod
    def _get_timestamp() -> str:
        from datetime import datetime, timezone
        return datetime.now(timezone.utc).isoformat()

    @staticmethod
    def _determine_root_cause(anomalies: List[str], recommendations: List[str]) -> Optional[str]:
        """Determine root cause from anomalies and recommendations."""
        if not anomalies:
            return None

        if any("temperature" in a.lower() for a in anomalies):
            return "Thermal management issue"
        if any("utilization" in a.lower() for a in anomalies):
            return "Resource contention"
        if any("memory" in a.lower() for a in anomalies):
            return "Memory subsystem issue"
        if any("power" in a.lower() for a in anomalies):
            return "Power delivery issue"
        return "Unknown hardware issue"