"""Phase 6 tests: semiconductor hardware automation domain (inventory, telemetry, firmware/driver compatibility, dependency mapping)."""

from __future__ import annotations

import asyncio

from backend.app.agents.hardware.agent import HardwareEngineeringAgent
from backend.app.domain.hardware import (
    HardwareAutomationEngine,
    MemoryErrorReading,
    TelemetrySample,
    build_synthetic_fleet,
)

run = asyncio.run


def test_empty_engine_never_fabricates_telemetry_or_assets():
    engine = HardwareAutomationEngine()
    summary = engine.fleet_summary()
    assert summary.total_assets == 0
    assert summary.total_power_watts == 0.0
    assert summary.avg_gpu_utilization_pct is None
    assert summary.active_anomalies == 0


def test_synthetic_fleet_inventory_across_all_six_hardware_classes():
    engine = build_synthetic_fleet()
    inv = engine.query_inventory()
    assert len(inv["servers"]) == 2
    assert len(inv["gpus"]) == 2
    assert len(inv["cpus"]) == 1
    assert len(inv["network"]) == 2  # 1 NIC + 1 Switch
    assert len(inv["storage"]) == 1

    nics = engine.query_inventory(asset_class="nic")["network"]
    switches = engine.query_inventory(asset_class="switch")["network"]
    assert len(nics) == 1 and nics[0]["model"] == "ConnectX-7"
    assert len(switches) == 1 and switches[0]["model"] == "Quantum-2 QM9700"


def test_telemetry_anomaly_detection_thermal_power_fan_gpu_and_ecc():
    engine = build_synthetic_fleet()
    summary = engine.fleet_summary()
    assert summary.total_power_watts == 1285.0
    assert summary.avg_gpu_utilization_pct == 91.75
    assert summary.critical_anomalies >= 3  # temp 89C, power 745W, fan 0 RPM, uncorrectable ECC

    # Evaluate a fresh critical ECC sample
    anomalies = engine.record_telemetry(
        TelemetrySample(
            timestamp="2026-12-13T10:05:00Z",
            asset_id="gpu-01-0",
            asset_class="gpu",
            temperature_c=70.0,
            power_watts=500.0,
            memory_errors=MemoryErrorReading(correctable_ecc=150, uncorrectable_ecc=2, retired_pages=10),
        )
    )
    metrics = {a.metric for a in anomalies}
    assert "uncorrectable_ecc" in metrics
    assert "correctable_ecc" in metrics


def test_firmware_driver_compatibility_and_dependency_blast_radius():
    agent = HardwareEngineeringAgent(seed_synthetic=True)

    fw = run(agent.execute({"operation": "check_firmware"}))["report"]
    assert fw["incompatible_count"] == 2  # srv-ai-02 BIOS + gpu-02-0 VBIOS

    drv = run(agent.execute({"operation": "check_drivers"}))["report"]
    assert drv["incompatible_count"] == 1  # gpu-02-0 driver 535 + CUDA 12.2

    blast = run(agent.execute({"operation": "dependency_blast_radius", "root_id": "gpu-01-0"}))["blast_radius"]
    assert blast["blast_radius_count"] == 5
    assert blast["risk_level"] == "critical"
    assert set(blast["affected_by_layer"]["workload"]) == {"wk:eda-sta-solver", "wk:llm-vllm-serving"}
