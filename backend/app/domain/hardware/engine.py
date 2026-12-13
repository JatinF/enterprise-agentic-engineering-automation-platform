"""Semiconductor hardware automation engine.

Deterministic inventory management, thermal/power/fan/GPU/ECC telemetry analysis,
firmware & driver compatibility verification, and hardware/software dependency mapping.
Never fabricates telemetry readings: analysis runs strictly on registered assets & samples.
"""

from __future__ import annotations

from collections import defaultdict, deque
from typing import Any, Dict, List, Optional, Tuple

from .models import (
    CompatibilityFinding,
    CompatibilityReport,
    CPUInventory,
    DependencyBlastRadius,
    DriverCompatibilityRule,
    FirmwareCompatibilityRule,
    FleetHealthSummary,
    GPUInventory,
    HardwareSoftwareDependency,
    NICSwitchInventory,
    ServerInventory,
    StorageInventory,
    TelemetryAnomaly,
    TelemetrySample,
)


def _parse_version(version: str) -> Tuple[int, ...]:
    """Parse dotted numeric version strings (e.g., '550.90.07' or '2.4.1-r1') for comparison."""
    parts: List[int] = []
    for token in version.replace("-", ".").split("."):
        digits = "".join(ch for ch in token if ch.isdigit())
        if digits:
            parts.append(int(digits))
    return tuple(parts) or (0,)


class HardwareAutomationEngine:
    """Core domain engine for semiconductor datacenter & AI cluster hardware operations."""

    def __init__(self) -> None:
        self.servers: Dict[str, ServerInventory] = {}
        self.gpus: Dict[str, GPUInventory] = {}
        self.cpus: Dict[str, CPUInventory] = {}
        self.network: Dict[str, NICSwitchInventory] = {}
        self.storage: Dict[str, StorageInventory] = {}
        self.telemetry: Dict[str, List[TelemetrySample]] = defaultdict(list)
        self.firmware_rules: List[FirmwareCompatibilityRule] = []
        self.driver_rules: List[DriverCompatibilityRule] = []
        self.dependencies: List[HardwareSoftwareDependency] = []

    # ------------------------------------------------------------------
    # Inventory Registration & Querying
    # ------------------------------------------------------------------

    def register_server(self, server: ServerInventory) -> ServerInventory:
        self.servers[server.asset_id] = server
        return server

    def register_gpu(self, gpu: GPUInventory) -> GPUInventory:
        self.gpus[gpu.asset_id] = gpu
        return gpu

    def register_cpu(self, cpu: CPUInventory) -> CPUInventory:
        self.cpus[cpu.asset_id] = cpu
        return cpu

    def register_network_device(self, dev: NICSwitchInventory) -> NICSwitchInventory:
        self.network[dev.asset_id] = dev
        return dev

    def register_storage(self, drive: StorageInventory) -> StorageInventory:
        self.storage[drive.asset_id] = drive
        return drive

    def query_inventory(
        self,
        asset_class: Optional[str] = None,
        server_id: Optional[str] = None,
        rack: Optional[str] = None,
        status: Optional[str] = None,
    ) -> Dict[str, List[Dict[str, Any]]]:
        """Query structured inventory across servers, GPUs, CPUs, NICs/switches, and storage."""
        out: Dict[str, List[Dict[str, Any]]] = {}

        if asset_class in (None, "server"):
            items = list(self.servers.values())
            if rack:
                items = [s for s in items if s.rack == rack]
            if status:
                items = [s for s in items if s.status == status]
            out["servers"] = [s.model_dump() for s in items]

        if asset_class in (None, "gpu"):
            items = list(self.gpus.values())
            if server_id:
                items = [g for g in items if g.server_id == server_id]
            if status:
                items = [g for g in items if g.status == status]
            out["gpus"] = [g.model_dump() for g in items]

        if asset_class in (None, "cpu"):
            items = list(self.cpus.values())
            if server_id:
                items = [c for c in items if c.server_id == server_id]
            if status:
                items = [c for c in items if c.status == status]
            out["cpus"] = [c.model_dump() for c in items]

        if asset_class in (None, "nic", "switch", "network"):
            items = list(self.network.values())
            if asset_class in ("nic", "switch"):
                items = [n for n in items if n.role == asset_class]
            if server_id:
                items = [n for n in items if n.server_id == server_id]
            if rack:
                items = [n for n in items if n.rack == rack]
            if status:
                items = [n for n in items if n.status == status]
            out["network"] = [n.model_dump() for n in items]

        if asset_class in (None, "storage"):
            items = list(self.storage.values())
            if server_id:
                items = [d for d in items if d.server_id == server_id]
            if status:
                items = [d for d in items if d.smart_status == status]
            out["storage"] = [d.model_dump() for d in items]

        return out

    # ------------------------------------------------------------------
    # Telemetry Ingestion & Physical Anomaly Detection
    # ------------------------------------------------------------------

    def record_telemetry(self, sample: TelemetrySample) -> List[TelemetryAnomaly]:
        """Store telemetry sample and immediately evaluate physical health thresholds."""
        self.telemetry[sample.asset_id].append(sample)
        return self.evaluate_sample(sample)

    def evaluate_sample(self, sample: TelemetrySample) -> List[TelemetryAnomaly]:
        """Evaluate temperature, power, fan RPM, GPU utilization, and ECC memory errors."""
        anomalies: List[TelemetryAnomaly] = []

        # 1. Thermal thresholds
        if sample.temperature_c is not None:
            crit_temp = 85.0 if sample.asset_class == "gpu" else 90.0
            warn_temp = 75.0 if sample.asset_class == "gpu" else 80.0
            if sample.temperature_c >= crit_temp:
                anomalies.append(
                    TelemetryAnomaly(
                        asset_id=sample.asset_id,
                        metric="temperature_c",
                        observed_value=sample.temperature_c,
                        threshold=crit_temp,
                        severity="critical",
                        recommendation="Throttle or drain workload immediately; inspect cooling loop, fans, and thermal paste.",
                    )
                )
            elif sample.temperature_c >= warn_temp:
                anomalies.append(
                    TelemetryAnomaly(
                        asset_id=sample.asset_id,
                        metric="temperature_c",
                        observed_value=sample.temperature_c,
                        threshold=warn_temp,
                        severity="warning",
                        recommendation="Monitor thermal trend and verify rack cold-aisle airflow.",
                    )
                )

        # 2. Power budget / TDP checks
        if sample.power_watts is not None:
            budget = self._resolve_power_limit(sample.asset_id, sample.asset_class)
            if budget is not None:
                if sample.power_watts > budget * 1.05:
                    anomalies.append(
                        TelemetryAnomaly(
                            asset_id=sample.asset_id,
                            metric="power_watts",
                            observed_value=sample.power_watts,
                            threshold=round(budget * 1.05, 1),
                            severity="critical",
                            recommendation="Power draw exceeds rated TDP/budget by >5%; enforce power cap and inspect PSU rail.",
                        )
                    )
                elif sample.power_watts > budget * 0.92:
                    anomalies.append(
                        TelemetryAnomaly(
                            asset_id=sample.asset_id,
                            metric="power_watts",
                            observed_value=sample.power_watts,
                            threshold=round(budget * 0.92, 1),
                            severity="warning",
                            recommendation="Power draw approaching rated ceiling; check rack PDU headroom.",
                        )
                    )

        # 3. Fan health
        for fan in sample.fans:
            if fan.rpm == 0:
                anomalies.append(
                    TelemetryAnomaly(
                        asset_id=sample.asset_id,
                        metric=f"fan_rpm:{fan.fan_id}",
                        observed_value=fan.rpm,
                        threshold=fan.min_safe_rpm,
                        severity="critical",
                        recommendation=f"Fan {fan.fan_id} stalled (0 RPM); schedule immediate hot-swap replacement.",
                    )
                )
            elif fan.rpm < fan.min_safe_rpm:
                anomalies.append(
                    TelemetryAnomaly(
                        asset_id=sample.asset_id,
                        metric=f"fan_rpm:{fan.fan_id}",
                        observed_value=fan.rpm,
                        threshold=fan.min_safe_rpm,
                        severity="warning",
                        recommendation=f"Fan {fan.fan_id} running below minimum safe RPM ({fan.min_safe_rpm}).",
                    )
                )

        # 4. GPU utilization anomalies (e.g. saturation + high temp or stuck 0% while active)
        if sample.asset_class == "gpu" and sample.gpu_utilization_pct is not None:
            if sample.gpu_utilization_pct >= 99.0 and (sample.temperature_c or 0.0) >= 82.0:
                anomalies.append(
                    TelemetryAnomaly(
                        asset_id=sample.asset_id,
                        metric="gpu_utilization_thermal_pressure",
                        observed_value={"gpu_util_pct": sample.gpu_utilization_pct, "temp_c": sample.temperature_c},
                        threshold={"gpu_util_pct": 99.0, "temp_c": 82.0},
                        severity="warning",
                        recommendation="Sustained 99%+ GPU load under high thermal pressure; risk of clock throttling.",
                    )
                )

        # 5. Memory ECC errors
        if sample.memory_errors is not None:
            mem = sample.memory_errors
            if mem.uncorrectable_ecc > 0:
                anomalies.append(
                    TelemetryAnomaly(
                        asset_id=sample.asset_id,
                        metric="uncorrectable_ecc",
                        observed_value=mem.uncorrectable_ecc,
                        threshold=0,
                        severity="critical",
                        recommendation="Uncorrectable ECC memory error detected; cordon node and RMA DIMM/GPU HBM module.",
                    )
                )
            if mem.correctable_ecc >= 100 or mem.retired_pages >= 8:
                anomalies.append(
                    TelemetryAnomaly(
                        asset_id=sample.asset_id,
                        metric="correctable_ecc",
                        observed_value={"correctable_ecc": mem.correctable_ecc, "retired_pages": mem.retired_pages},
                        threshold={"correctable_ecc": 100, "retired_pages": 8},
                        severity="warning",
                        recommendation="Elevated correctable ECC rate or page retirements; schedule proactive hardware maintenance.",
                    )
                )

        return anomalies

    def _resolve_power_limit(self, asset_id: str, asset_class: str) -> Optional[float]:
        if asset_class == "server" and asset_id in self.servers:
            return self.servers[asset_id].power_budget_watts
        if asset_class == "gpu" and asset_id in self.gpus:
            return self.gpus[asset_id].tdp_watts
        if asset_class == "cpu" and asset_id in self.cpus:
            return self.cpus[asset_id].tdp_watts
        return None

    # ------------------------------------------------------------------
    # Firmware & Driver Compatibility Verification
    # ------------------------------------------------------------------

    def add_firmware_rule(self, rule: FirmwareCompatibilityRule) -> None:
        self.firmware_rules.append(rule)

    def add_driver_rule(self, rule: DriverCompatibilityRule) -> None:
        self.driver_rules.append(rule)

    def check_firmware_compatibility(self) -> CompatibilityReport:
        findings: List[CompatibilityFinding] = []
        # Check servers (BIOS + BMC), GPUs (VBIOS), NICs/Switches, Storage
        candidates: List[Tuple[str, str, str, Optional[str]]] = [
            (s.asset_id, s.model, s.bios_version, s.bmc_firmware) for s in self.servers.values()
        ]
        candidates.extend(
            (
                g.asset_id,
                g.model,
                g.vbios_version,
                self.servers[g.server_id].bmc_firmware if g.server_id in self.servers else None,
            )
            for g in self.gpus.values()
        )
        candidates.extend((n.asset_id, n.model, n.firmware_version, None) for n in self.network.values())
        candidates.extend((d.asset_id, d.model, d.firmware_version, None) for d in self.storage.values())

        for asset_id, model, fw_ver, bmc_ver in candidates:
            for rule in self.firmware_rules:
                if rule.component_model.lower() not in model.lower():
                    continue
                blocked = fw_ver in rule.blocked_versions
                too_old = _parse_version(fw_ver) < _parse_version(rule.min_firmware_version)
                bmc_old = (
                    rule.required_bmc_min is not None
                    and bmc_ver is not None
                    and _parse_version(bmc_ver) < _parse_version(rule.required_bmc_min)
                )
                if blocked or too_old or bmc_old:
                    reasons: List[str] = []
                    if blocked:
                        reasons.append(f"firmware {fw_ver} is on blocked list")
                    if too_old:
                        reasons.append(f"firmware {fw_ver} < minimum {rule.min_firmware_version}")
                    if bmc_old:
                        reasons.append(f"BMC {bmc_ver} < required {rule.required_bmc_min}")
                    findings.append(
                        CompatibilityFinding(
                            asset_id=asset_id,
                            rule_id=rule.rule_id,
                            category="firmware",
                            compatible=False,
                            severity="critical" if blocked else "warning",
                            details=f"{model}: {'; '.join(reasons)}. {rule.advisory}",
                            remediation=f"Upgrade firmware to >= {rule.min_firmware_version}",
                        )
                    )
                else:
                    findings.append(
                        CompatibilityFinding(
                            asset_id=asset_id,
                            rule_id=rule.rule_id,
                            category="firmware",
                            compatible=True,
                            severity="info",
                            details=f"{model} firmware {fw_ver} meets rule {rule.rule_id}",
                        )
                    )

        compatible = sum(1 for f in findings if f.compatible)
        return CompatibilityReport(
            total_checked=len(findings),
            compatible_count=compatible,
            incompatible_count=len(findings) - compatible,
            findings=findings,
        )

    def check_driver_compatibility(self) -> CompatibilityReport:
        findings: List[CompatibilityFinding] = []
        for gpu in self.gpus.values():
            server = self.servers.get(gpu.server_id)
            os_ver = server.os_version if server else "unknown"
            for rule in self.driver_rules:
                if rule.hardware_model.lower() not in gpu.model.lower():
                    continue
                too_old = _parse_version(gpu.driver_version) < _parse_version(rule.min_driver_version)
                os_bad = bool(rule.supported_os_prefixes) and not any(
                    os_ver.startswith(p) for p in rule.supported_os_prefixes
                )
                cuda_bad = bool(rule.required_cuda_prefix) and not (
                    gpu.cuda_version or ""
                ).startswith(rule.required_cuda_prefix or "")
                if too_old or os_bad or cuda_bad:
                    reasons = []
                    if too_old:
                        reasons.append(f"driver {gpu.driver_version} < {rule.min_driver_version}")
                    if os_bad:
                        reasons.append(f"OS {os_ver!r} not in {rule.supported_os_prefixes}")
                    if cuda_bad:
                        reasons.append(f"CUDA {gpu.cuda_version!r} does not match {rule.required_cuda_prefix}")
                    findings.append(
                        CompatibilityFinding(
                            asset_id=gpu.asset_id,
                            rule_id=rule.rule_id,
                            category="driver",
                            compatible=False,
                            severity="critical" if (too_old or cuda_bad) else "warning",
                            details=f"{gpu.model}: {'; '.join(reasons)}. {rule.advisory}",
                            remediation=f"Align driver >= {rule.min_driver_version} and CUDA {rule.required_cuda_prefix or 'supported'}",
                        )
                    )
                else:
                    findings.append(
                        CompatibilityFinding(
                            asset_id=gpu.asset_id,
                            rule_id=rule.rule_id,
                            category="driver",
                            compatible=True,
                            severity="info",
                            details=f"{gpu.model} driver {gpu.driver_version} compatible on {os_ver}",
                        )
                    )

        for nic in self.network.values():
            if not nic.driver_version:
                continue
            for rule in self.driver_rules:
                if rule.hardware_model.lower() not in nic.model.lower():
                    continue
                too_old = _parse_version(nic.driver_version) < _parse_version(rule.min_driver_version)
                findings.append(
                    CompatibilityFinding(
                        asset_id=nic.asset_id,
                        rule_id=rule.rule_id,
                        category="driver",
                        compatible=not too_old,
                        severity="warning" if too_old else "info",
                        details=(
                            f"{nic.model} driver {nic.driver_version} < {rule.min_driver_version}. {rule.advisory}"
                            if too_old
                            else f"{nic.model} driver {nic.driver_version} compatible"
                        ),
                        remediation=f"Upgrade NIC driver to >= {rule.min_driver_version}" if too_old else None,
                    )
                )

        compatible = sum(1 for f in findings if f.compatible)
        return CompatibilityReport(
            total_checked=len(findings),
            compatible_count=compatible,
            incompatible_count=len(findings) - compatible,
            findings=findings,
        )

    # ------------------------------------------------------------------
    # Hardware / Software Dependency Mapping
    # ------------------------------------------------------------------

    def add_dependency(self, dep: HardwareSoftwareDependency) -> None:
        self.dependencies.append(dep)

    def map_dependency_blast_radius(self, root_id: str) -> DependencyBlastRadius:
        """Traverse downstream dependents (e.g., GPU/firmware/driver -> runtime -> workloads)."""
        # Edge source_id -> target_id means source depends on target.
        # So when root_id changes/fails, every node whose dependency chain reaches root_id is affected.
        reverse_adj: Dict[str, List[Tuple[str, str]]] = defaultdict(list)
        for dep in self.dependencies:
            reverse_adj[dep.target_id].append((dep.source_id, dep.source_layer))

        seen: Dict[str, str] = {}
        queue: deque[str] = deque([root_id])
        while queue:
            current = queue.popleft()
            for dependent_id, layer in reverse_adj.get(current, []):
                if dependent_id not in seen and dependent_id != root_id:
                    seen[dependent_id] = layer
                    queue.append(dependent_id)

        by_layer: Dict[str, List[str]] = defaultdict(list)
        for node_id, layer in sorted(seen.items()):
            by_layer[layer].append(node_id)

        count = len(seen)
        if by_layer.get("workload") and count >= 4:
            risk = "critical"
        elif count >= 3:
            risk = "high"
        elif count >= 1:
            risk = "medium"
        else:
            risk = "low"

        return DependencyBlastRadius(
            root_id=root_id,
            affected_nodes=sorted(seen.keys()),
            affected_by_layer=dict(by_layer),
            blast_radius_count=count,
            risk_level=risk,
        )

    # ------------------------------------------------------------------
    # Fleet Summary
    # ------------------------------------------------------------------

    def fleet_summary(self) -> FleetHealthSummary:
        counts = {
            "servers": len(self.servers),
            "gpus": len(self.gpus),
            "cpus": len(self.cpus),
            "network": len(self.network),
            "storage": len(self.storage),
        }
        latest_samples = [samples[-1] for samples in self.telemetry.values() if samples]
        total_power = round(sum(s.power_watts or 0.0 for s in latest_samples), 2)
        gpu_utils = [
            s.gpu_utilization_pct
            for s in latest_samples
            if s.asset_class == "gpu" and s.gpu_utilization_pct is not None
        ]
        avg_gpu_util = round(sum(gpu_utils) / len(gpu_utils), 2) if gpu_utils else None
        all_anomalies = [a for s in latest_samples for a in self.evaluate_sample(s)]
        fw_report = self.check_firmware_compatibility()
        drv_report = self.check_driver_compatibility()

        return FleetHealthSummary(
            counts=counts,
            total_assets=sum(counts.values()),
            total_power_watts=total_power,
            avg_gpu_utilization_pct=avg_gpu_util,
            active_anomalies=len(all_anomalies),
            critical_anomalies=sum(1 for a in all_anomalies if a.severity == "critical"),
            firmware_incompatible=fw_report.incompatible_count,
            driver_incompatible=drv_report.incompatible_count,
        )
