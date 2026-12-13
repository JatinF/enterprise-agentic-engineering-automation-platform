"""Deterministic synthetic semiconductor AI cluster fleet for local validation & demos."""

from __future__ import annotations

from .engine import HardwareAutomationEngine
from .models import (
    CPUInventory,
    DriverCompatibilityRule,
    FanHealthReading,
    FirmwareCompatibilityRule,
    GPUInventory,
    HardwareSoftwareDependency,
    MemoryErrorReading,
    NICSwitchInventory,
    ServerInventory,
    StorageInventory,
    TelemetrySample,
)


def build_synthetic_fleet() -> HardwareAutomationEngine:
    """Create a reproducible multi-rack AI cluster with known healthy & degraded conditions."""
    engine = HardwareAutomationEngine()

    # Servers
    engine.register_server(
        ServerInventory(
            asset_id="srv-ai-01",
            hostname="hgx-node-01.fab.internal",
            rack="R01",
            u_position=10,
            manufacturer="NVIDIA",
            model="DGX-H100",
            serial_number="SN-DGX-0001",
            bios_version="2.4.1",
            bmc_firmware="1.18.0",
            os_version="Ubuntu 22.04.4 LTS",
            kernel_version="6.5.0-28-generic",
            power_budget_watts=10200.0,
        )
    )
    engine.register_server(
        ServerInventory(
            asset_id="srv-ai-02",
            hostname="hgx-node-02.fab.internal",
            rack="R01",
            u_position=18,
            manufacturer="NVIDIA",
            model="DGX-H100",
            serial_number="SN-DGX-0002",
            bios_version="2.1.0",  # intentionally older than rule minimum
            bmc_firmware="1.15.0",
            os_version="Ubuntu 22.04.4 LTS",
            kernel_version="6.5.0-28-generic",
            power_budget_watts=10200.0,
            status="degraded",
        )
    )

    # GPUs
    engine.register_gpu(
        GPUInventory(
            asset_id="gpu-01-0",
            server_id="srv-ai-01",
            slot_index=0,
            manufacturer="NVIDIA",
            model="H100-SXM5-80GB",
            architecture="Hopper",
            vram_gb=80,
            vbios_version="96.00.89.00.01",
            driver_version="550.90.07",
            cuda_version="12.4",
            tdp_watts=700.0,
        )
    )
    engine.register_gpu(
        GPUInventory(
            asset_id="gpu-02-0",
            server_id="srv-ai-02",
            slot_index=0,
            manufacturer="NVIDIA",
            model="H100-SXM5-80GB",
            architecture="Hopper",
            vram_gb=80,
            vbios_version="96.00.61.00.01",  # older VBIOS
            driver_version="535.129.03",  # older driver
            cuda_version="12.2",
            tdp_watts=700.0,
            status="degraded",
        )
    )

    # CPUs
    engine.register_cpu(
        CPUInventory(
            asset_id="cpu-01-0",
            server_id="srv-ai-01",
            socket_index=0,
            manufacturer="Intel",
            model="Xeon Platinum 8480C",
            cores=56,
            threads=112,
            base_clock_ghz=2.0,
            microcode_version="0x2b000590",
            tdp_watts=350.0,
        )
    )

    # NIC & InfiniBand Switch
    engine.register_network_device(
        NICSwitchInventory(
            asset_id="nic-01-0",
            role="nic",
            server_id="srv-ai-01",
            rack="R01",
            manufacturer="NVIDIA",
            model="ConnectX-7",
            fabric="infiniband",
            link_speed_gbps=400,
            port_count=1,
            firmware_version="28.41.1000",
            driver_version="24.04-0.6.6",
        )
    )
    engine.register_network_device(
        NICSwitchInventory(
            asset_id="sw-ib-r01",
            role="switch",
            rack="R01",
            manufacturer="NVIDIA",
            model="Quantum-2 QM9700",
            fabric="infiniband",
            link_speed_gbps=400,
            port_count=64,
            firmware_version="31.2012.4036",
        )
    )

    # Storage
    engine.register_storage(
        StorageInventory(
            asset_id="nvme-01-0",
            server_id="srv-ai-01",
            media_type="nvme",
            manufacturer="Micron",
            model="7450 MAX 3.84TB",
            capacity_tb=3.84,
            firmware_version="E2MU200",
            wear_level_pct=6.5,
        )
    )

    # Compatibility Rules
    engine.add_firmware_rule(
        FirmwareCompatibilityRule(
            rule_id="FW-DGX-001",
            component_model="DGX-H100",
            min_firmware_version="2.4.0",
            required_bmc_min="1.17.0",
            advisory="DGX-H100 requires BIOS >= 2.4.0 and BMC >= 1.17.0 for PCIe Gen5 stability.",
        )
    )
    engine.add_firmware_rule(
        FirmwareCompatibilityRule(
            rule_id="FW-H100-002",
            component_model="H100-SXM5",
            min_firmware_version="96.00.80.00.00",
            advisory="Hopper SXM5 VBIOS >= 96.00.80 fixes HBM3 thermal telemetry drift.",
        )
    )
    engine.add_driver_rule(
        DriverCompatibilityRule(
            rule_id="DRV-H100-001",
            hardware_model="H100-SXM5",
            min_driver_version="550.54.15",
            supported_os_prefixes=["Ubuntu 22.04", "RHEL 9"],
            required_cuda_prefix="12.4",
            advisory="H100 production AI workloads require R550+ driver and CUDA 12.4.",
        )
    )

    # Hardware -> Firmware -> Driver -> Runtime -> Workload dependency graph
    deps = [
        HardwareSoftwareDependency(source_id="fw:vbios-96.00.89", source_layer="firmware", target_id="gpu-01-0", target_layer="hardware"),
        HardwareSoftwareDependency(source_id="drv:nvidia-550.90", source_layer="driver", target_id="fw:vbios-96.00.89", target_layer="firmware"),
        HardwareSoftwareDependency(source_id="rt:cuda-12.4", source_layer="runtime", target_id="drv:nvidia-550.90", target_layer="driver"),
        HardwareSoftwareDependency(source_id="wk:eda-sta-solver", source_layer="workload", target_id="rt:cuda-12.4", target_layer="runtime"),
        HardwareSoftwareDependency(source_id="wk:llm-vllm-serving", source_layer="workload", target_id="rt:cuda-12.4", target_layer="runtime"),
    ]
    for dep in deps:
        engine.add_dependency(dep)

    # Synthetic Telemetry Samples (explicitly tagged synthetic=True)
    engine.record_telemetry(
        TelemetrySample(
            timestamp="2026-12-13T10:00:00Z",
            asset_id="gpu-01-0",
            asset_class="gpu",
            temperature_c=68.5,
            power_watts=540.0,
            gpu_utilization_pct=84.0,
            fans=[FanHealthReading(fan_id="fan-1", rpm=4800.0)],
            memory_errors=MemoryErrorReading(correctable_ecc=2, uncorrectable_ecc=0, retired_pages=0),
            synthetic=True,
        )
    )
    engine.record_telemetry(
        TelemetrySample(
            timestamp="2026-12-13T10:00:00Z",
            asset_id="gpu-02-0",
            asset_class="gpu",
            temperature_c=89.0,  # critical
            power_watts=745.0,  # exceeds 700W * 1.05
            gpu_utilization_pct=99.5,
            fans=[FanHealthReading(fan_id="fan-2", rpm=0.0)],  # stalled
            memory_errors=MemoryErrorReading(correctable_ecc=120, uncorrectable_ecc=1, retired_pages=9),
            synthetic=True,
        )
    )

    return engine
