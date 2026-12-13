"""Semiconductor EDA Agent for the enterprise platform.

Implements synthetic synthesis logs, timing violations, RTL documentation and
verification report analysis.
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, cast

from pydantic import BaseModel, Field, field_validator


class TimingViolation(BaseModel):
    """Represents a timing violation found in static timing analysis."""

    violation_id: str = Field(..., description="Unique violation identifier")
    timing_path: str = Field(..., description="Timing path description")
    violation_type: str = Field(..., description="setup, hold, or others")
    slack: float = Field(..., description="Slack time in picoseconds")
    frequency: Optional[float] = Field(None, description="Target frequency (MHz)")
    source_module: str = Field(..., description="Source HDL module")
    source_line: Optional[int] = Field(None, description="Source line number")
    destination_module: str = Field(..., description="Destination HDL module")
    violation_details: str = Field(..., description="Detailed violation description")
    severity: str = Field("medium", description="low, medium, high, critical")
    timestamp: str = Field(..., description="ISO 8601 timestamp")

    @field_validator("violation_type")
    def validate_violation_type(cls, v):
        allowed = ["setup", "hold", "pulse_width", "metastability"]
        if v not in allowed:
            raise ValueError(f"violation_type must be one of {allowed}")
        return v

    @field_validator("severity")
    def validate_severity(cls, v):
        allowed = ["low", "medium", "high", "critical"]
        if v not in allowed:
            raise ValueError(f"severity must be one of {allowed}")
        return v

    @field_validator("timing_path")
    def validate_timing_path(cls, v):
        if not v:
            raise ValueError("timing_path is required")
        return v


class RTLDocumentation(BaseModel):
    """RTL documentation and specification."""

    doc_id: str = Field(..., description="Unique documentation identifier")
    module_name: str = Field(..., description="HDL module name")
    description: str = Field(..., description="Module description")
    verilog_code: Optional[str] = Field(None, description="Verilog source code")
    systemverilog_code: Optional[str] = Field(None, description="SystemVerilog source code")
    interfaces: List[str] = Field(default_factory=list, description="Interface signals")
    parameters: Dict[str, Any] = Field(default_factory=dict, description="Module parameters")
    authored: str = Field(..., description="Documentation author")
    created_date: str = Field(..., description="ISO 8601 creation date")
    verified: bool = Field(False, description="Whether verified against implementation")

    @field_validator("created_date")
    def validate_created_date(cls, v):
        if not v.startswith("20"):
            raise ValueError("created_date must be ISO 8601 format")
        return v


class EDAReport(BaseModel):
    """EDA synthesis or verification report."""

    report_id: str = Field(..., description="Unique report identifier")
    report_type: str = Field(..., description="synthesis, simulation, verification")
    file_path: str = Field(..., description="Source EDA file path")
    design_name: str = Field(..., description="Design name")
    status: str = Field("completed", description="completed, failed, partial")
    timing_violations: List[TimingViolation] = Field(
        default_factory=list, description="Found timing violations")
    area_metrics: Optional[Dict[str, Any]] = Field(
        None, description="Area metrics (gate count, etc.)")
    power_metrics: Optional[Dict[str, Any]] = Field(
        None, description="Power metrics (dynamic, static power)")
    error_messages: List[str] = Field(
        default_factory=list, description="Error/warning messages")
    warnings: List[str] = Field(
        default_factory=list, description="Warning messages")
    runtime: Optional[float] = Field(None, description="Runtime in seconds")
    timestamp: str = Field(..., description="ISO 8601 timestamp")

    @field_validator("report_type")
    def validate_report_type(cls, v):
        allowed = ["synthesis", "simulation", "verification"]
        if v not in allowed:
            raise ValueError(f"report_type must be one of {allowed}")
        return v

    @field_validator("status")
    def validate_status(cls, v):
        allowed = ["completed", "failed", "partial"]
        if v not in allowed:
            raise ValueError(f"status must be one of {allowed}")
        return v

    @field_validator("timestamp")
    def validate_timestamp(cls, v):
        if not v.startswith("20"):
            raise ValueError("timestamp must be ISO 8601 format")
        return v


class SemiconductorEDAAgent:
    """Semiconductor EDA Agent responsible for:

    - Synthetic synthesis log analysis
    - Timing violation identification and classification
    - RTL documentation retrieval and interpretation
    - Verification report analysis
    - Static timing analysis support
    """

    def __init__(self, name: str = "semiconductor-eda-agent"):
        self.name = name
        self.rtl_documentation: Dict[str, RTLDocumentation] = {}
        self.reports: Dict[str, EDAReport] = {}
        self.timing_violations: Dict[str, TimingViolation] = {}

    async def execute(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """Execute semiconductor EDA tasks based on context.

        Supported operations:
        - analyze_report: Analyze an EDA synthesis/verification report
        - find_violations: Find timing violations in a report
        - retrieve_rtl: Retrieve RTL documentation for a module
        - check_timing: Check timing for a design
        - summary: Generate summary of EDA results
        """

        operation = context.get("operation", "summary")

        if operation == "analyze_report":
            return await self._analyze_report(context)
        elif operation == "find_violations":
            return await self._find_violations(context)
        elif operation == "retrieve_rtl":
            return await self._retrieve_rtl(context)
        elif operation == "check_timing":
            return await self._check_timing(context)
        elif operation == "summary":
            return await self._generate_summary(context)
        else:
            raise ValueError(f"Unknown operation: {operation}")

    async def _analyze_report(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """Analyze an EDA report."""
        report_id = context.get("report_id")

        if not report_id or report_id not in self.reports:
            raise ValueError(f"Report {report_id} not found")

        report = self.reports[report_id]
        return {
            "status": "completed",
            "report_id": report.report_id,
            "report_type": report.report_type,
            "design_name": report.design_name,
            "status": report.status,
            "timing_violation_count": len(report.timing_violations),
            "area_metrics": report.area_metrics,
            "power_metrics": report.power_metrics,
            "error_count": len(report.error_messages),
            "warning_count": len(report.warnings),
            "runtime": report.runtime,
        }

    async def _find_violations(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """Find timing violations, optionally filtered by severity."""
        report_id = context.get("report_id")
        min_severity = context.get("min_severity", "low")

        if not report_id or report_id not in self.reports:
            # Return empty results if report not found
            return {
                "status": "completed",
                "violations": [],
                "total_count": 0,
                "message": "Report not found, returning empty results",
            }

        report = self.reports[report_id]

        # Filter violations by severity
        violations = report.timing_violations
        severity_order = {"low": 0, "medium": 1, "high": 2, "critical": 3}
        min_sev_level = severity_order.get(min_severity, 0)

        filtered = [
            v for v in violations
            if severity_order.get(v.severity, 0) >= min_sev_level
        ]

        return {
            "status": "completed",
            "violations": [v.model_dump() for v in filtered],
            "total_count": len(filtered),
            "report_id": report_id,
            "min_severity_filter": min_severity,
        }

    async def _retrieve_rtl(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """Retrieve RTL documentation."""
        module_name = context.get("module_name")

        if not module_name:
            raise ValueError("module_name required for RTL retrieval")

        if module_name in self.rtl_documentation:
            doc = self.rtl_documentation[module_name]
            return {
                "status": "completed",
                "documentation": doc.model_dump(),
                "message": f"RTL documentation retrieved for {module_name}",
            }
        else:
            # Return basic documentation if not in cache
            doc = RTLDocumentation(
                doc_id=f"doc-{module_name}",
                module_name=module_name,
                description=f"RTL documentation for {module_name}",
                authored="system",
                created_date=self._get_timestamp(),
            )
            self.rtl_documentation[module_name] = doc

            return {
                "status": "completed",
                "documentation": doc.model_dump(),
                "message": f"RTL documentation retrieved for {module_name} (new entry)",
            }

    async def _check_timing(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """Check timing for a design."""
        design_name = context.get("design_name", "")

        # Search through reports for timing violations
        all_violations: List[TimingViolation] = []

        for report in self.reports.values():
            all_violations.extend(report.timing_violations)

        # Filter by design name if specified
        if design_name:
            design_violations = [
                v for v in all_violations
                if design_name.lower() in v.timing_path.lower()
            ]
        else:
            design_violations = all_violations

        # Categorize by severity
        severity_counts: Dict[str, int] = {"low": 0, "medium": 0, "high": 0, "critical": 0}
        for v in design_violations:
            severity_counts[v.severity] = severity_counts.get(v.severity, 0) + 1

        # Calculate overall slack
        slacks = [v.slack for v in design_violations if v.slack is not None]
        avg_slack = sum(slacks) / len(slacks) if slacks else 0

        return {
            "status": "completed",
            "design_name": design_name,
            "total_violations": len(design_violations),
            "severity_breakdown": severity_counts,
            "average_slack_ps": round(avg_slack, 2),
            "violations": [v.model_dump() for v in design_violations[:20]],  # Limit output
            "message": f"Timing check complete for {design_name or 'all designs'}",
        }

    async def _generate_summary(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """Generate a summary of EDA results."""
        design_name = context.get("design_name", "all designs")

        # Collect all violations across reports
        all_violations: List[TimingViolation] = []
        total_runtime = 0
        report_count = 0

        for report in self.reports.values():
            all_violations.extend(report.timing_violations)
            if report.runtime:
                total_runtime += report.runtime
            report_count += 1

        # Severity breakdown
        severity_counts: Dict[str, int] = {"low": 0, "medium": 0, "high": 0, "critical": 0}
        for v in all_violations:
            severity_counts[v.severity] = severity_counts.get(v.severity, 0) + 1

        # Violation types
        violation_types: Dict[str, int] = {"setup": 0, "hold": 0, "pulse_width": 0, "metastability": 0}
        for v in all_violations:
            violation_types[v.violation_type] = violation_types.get(v.violation_type, 0) + 1

        # Worst violations (lowest slack)
        worst_violations = sorted(
            all_violations, key=lambda v: v.slack if v.slack is not None else float('inf')
        )[:5]

        return {
            "status": "completed",
            "design_name": design_name,
            "total_reports": report_count,
            "total_violations": len(all_violations),
            "severity_breakdown": severity_counts,
            "violation_type_breakdown": violation_types,
            "average_slack_ps": round(
                (sum(s) / len(s)) if (s := [v.slack for v in all_violations if v.slack]) else 0.0, 2
            ),
            "worst_violations": [v.model_dump() for v in worst_violations],
            "total_runtime_seconds": round(total_runtime, 2),
            "message": f"Summary for {design_name}: {len(all_violations)} violations across {report_count} reports",
        }

    @staticmethod
    def _get_timestamp() -> str:
        from datetime import datetime, timezone
        return datetime.now(timezone.utc).isoformat()