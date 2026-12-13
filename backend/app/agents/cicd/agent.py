"""CI/CD Agent for the enterprise platform.

Implements pipeline failure analysis, test failures and remediation recommendations
as specified in the Broadcom Principal AI Development Engineer role requirements.
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, cast
from datetime import datetime, timezone

from pydantic import BaseModel, Field, validator


class PipelineStage(BaseModel):
    """Represents a CI/CD pipeline stage."""

    stage_id: str = Field(..., description="Unique stage identifier")
    name: str = Field(..., description="Stage name (build, test, deploy)")
    status: str = Field("pending", description="pending, running, passed, failed, skipped")
    duration: Optional[float] = Field(None, description="Duration in seconds")
    start_time: Optional[str] = Field(None, description="ISO 8601 start time")
    end_time: Optional[str] = Field(None, description="ISO 8601 end time")
    log_snippet: Optional[str] = Field(None, description="Recent log output")
    exit_code: Optional[int] = Field(None, description="Process exit code")
    issues: List[str] = Field(default_factory=list, description="Identified issues")
    dependent_stages: List[str] = Field(
        default_factory=list, description="Stages that depend on this one")

    @validator("status")
    def validate_status(cls, v):
        allowed = ["pending", "running", "passed", "failed", "error", "skipped"]
        if v not in allowed:
            raise ValueError(f"status must be one of {allowed}")
        return v


class TestResult(BaseModel):
    """Represents a test result from CI/CD pipeline."""

    test_id: str = Field(..., description="Unique test identifier")
    name: str = Field(..., description="Test name")
    status: str = Field("pending", description="passed, failed, skipped, error")
    duration: Optional[float] = Field(None, description="Duration in seconds")
    error_message: Optional[str] = Field(None, description="Error details")
    stack_trace: Optional[str] = Field(None, description="Full stack trace")
    file_path: Optional[str] = Field(None, description="Test file path")
    line_number: Optional[int] = Field(None, description="Line number")
    category: str = Field("unit", description="unit, integration, e2e, benchmark")

    @validator("status")
    def validate_status(cls, v):
        allowed = ["pending", "passed", "failed", "skipped", "error"]
        if v not in allowed:
            raise ValueError(f"status must be one of {allowed}")
        return v


class CICDPipeline(BaseModel):
    """Complete CI/CD pipeline representation."""

    pipeline_id: str = Field(..., description="Unique pipeline ID")
    name: str = Field(..., description="Pipeline name")
    status: str = Field("pending", description="overall pipeline status")
    trigger: str = Field("push", description="push, pull_request, schedule, manual")
    branch: str = Field("main", description="Git branch")
    commit_sha: str = Field("", description="Git commit SHA")
    stages: List[PipelineStage] = Field(default_factory=list, description="Pipeline stages")
    test_results: List[TestResult] = Field(
        default_factory=list, description="Test results")
    overall_duration: Optional[float] = Field(None, description="Total pipeline duration")
    started_at: Optional[str] = Field(None, description="ISO 8601 start time")
    completed_at: Optional[str] = Field(None, description="ISO 8601 completion time")
    git_commit_message: str = Field("", description="Commit message")

    @validator("status")
    def validate_status(cls, v):
        allowed = ["pending", "running", "passed", "failed", "canceled"]
        if v not in allowed:
            raise ValueError(f"status must be one of {allowed}")
        return v


class CICDFailureAnalysis(BaseModel):
    """CI/CD failure analysis result."""

    analysis_id: str = Field(..., description="Unique analysis ID")
    pipeline_id: str = Field(..., description="Associated pipeline")
    failure_type: str = Field("unknown", description="test_failure, build_error, import_error, timeout, etc.")
    root_cause: str = Field("", description="Identified root cause")
    affected_stages: List[str] = Field(default_factory=list, description="Pipeline stages affected")
    affected_tests: List[str] = Field(default_factory=list, description="Failed test names")
    recommendations: List[str] = Field(
        default_factory=list, description="Remediation recommendations")
    severity: str = Field("medium", description="info, warning, error, critical")
    estimated_fix_time: str = Field("varies", description="Estimated fix time")
    timestamp: str = Field(..., description="ISO 8601 timestamp")

    @validator("failure_type")
    def validate_failure_type(cls, v):
        allowed = ["test_failure", "build_error", "import_error", "timeout", "resource_exhaustion", "pipeline_stage_failure", "general_failure", "unknown"]
        if v not in allowed:
            raise ValueError(f"failure_type must be one of {allowed}")
        return v

    @validator("severity")
    def validate_severity(cls, v):
        allowed = ["info", "medium", "warning", "error", "critical"]
        if v not in allowed:
            raise ValueError(f"severity must be one of {allowed}")
        return v


class CICDAgent:
    """CI/CD Agent responsible for:

    - Pipeline failure analysis
    - Test failure diagnosis
    - Remediation recommendations
    - Pipeline health monitoring
    - Regression detection
    """

    def __init__(self, name: str = "cicd-agent"):
        self.name = name
        self.analyzed_pipelines: Dict[str, CICDPipeline] = {}
        self.failure_analyses: Dict[str, CICDFailureAnalysis] = {}

    async def execute(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """Execute CI/CD tasks based on context.

        Supported operations:
        - diagnose_pipeline: Analyze a CI/CD pipeline failure
        - analyze_test_failures: Analyze test failures
        - pipeline_health: Check pipeline health
        - regression_detection: Detect test regressions
        - remediation_recommendations: Get fix recommendations
        """

        operation = context.get("operation", "pipeline_health")
        pipeline_id = context.get("pipeline_id")

        if not pipeline_id:
            raise ValueError("pipeline_id required for CI/CD operations")

        if operation == "diagnose_pipeline":
            return await self._diagnose_pipeline(context)
        elif operation == "analyze_test_failures":
            return await self._analyze_test_failures(context)
        elif operation == "pipeline_health":
            return await self._pipeline_health(context)
        elif operation == "regression_detection":
            return await self._regression_detection(context)
        elif operation == "remediation_recommendations":
            return await self._remediation_recommendations(context)
        else:
            raise ValueError(f"Unknown operation: {operation}")

    async def _diagnose_pipeline(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """Diagnose a CI/CD pipeline failure."""
        pipeline_id = context.get("pipeline_id", "")

        if pipeline_id in self.analyzed_pipelines:
            pipeline = self.analyzed_pipelines[pipeline_id]
        else:
            # Return analysis for unknown pipeline
            pipeline = CICDPipeline(
                pipeline_id=pipeline_id,
                name=f"pipeline-{pipeline_id}",
                status="failed",
                trigger="unknown",
                branch="unknown",
                commit_sha="unknown",
                stages=[],
                test_results=[],
                overall_duration=0,
                started_at=self._get_timestamp(),
                completed_at=self._get_timestamp(),
                git_commit_message="Unknown",
            )
            self.analyzed_pipelines[pipeline_id] = pipeline

        # Perform failure analysis
        analysis = await self._analyze_pipeline_failure(pipeline)

        # Store analysis
        self.failure_analyses[analysis.analysis_id] = analysis

        return {
            "status": "completed",
            "pipeline_id": pipeline_id,
            "analysis": analysis.dict(),
            "message": f"CI/CD pipeline diagnosis for {pipeline_id}",
        }

    async def _analyze_pipeline_failure(self, pipeline: CICDPipeline) -> CICDFailureAnalysis:
        """Analyze pipeline failure and identify root cause."""

        # Determine failure type
        failure_type = "unknown"
        affected_stages: List[str] = []
        affected_tests: List[str] = []
        recommendations: List[str] = []
        severity = "medium"

        # Check stages for failures
        failed_stages = [s for s in pipeline.stages if s.status in ("failed", "error")]

        if failed_stages:
            failure_type = "pipeline_stage_failure"
            affected_stages = [s.stage_id for s in failed_stages]
            severity = "critical" if len(failed_stages) > 2 else "error"

        # Check test results
        failed_tests = [t for t in pipeline.test_results if t.status in ("failed", "error")]

        if failed_tests:
            failure_type = "test_failure" if failure_type == "unknown" else failure_type
            affected_tests = [t.name for t in failed_tests]

            if not affected_stages:
                affected_stages = ["test"]

            severity = "critical" if len(failed_tests) > 10 else "error" if len(failed_tests) > 3 else "warning"

            # Generate recommendations based on test failure patterns
            for test in failed_tests[:5]:  # Top 5 failures
                if "import" in test.name.lower() or "importerror" in test.name.lower():
                    recommendations.append(
                        f"Fix import issue for {test.name}: install missing dependencies"
                    )
                elif "timeout" in test.name.lower():
                    recommendations.append(
                        f"Optimize or increase timeout for {test.name}"
                    )
                elif "integration" in test.name.lower():
                    recommendations.append(
                        f"Review integration test setup for {test.name}"
                    )
                elif "unit" in test.name.lower():
                    recommendations.append(
                        f"Review unit test expectations for {test.name}"
                    )

        # Check stage issues for build errors
        if not affected_tests and failed_stages:
            for stage in failed_stages:
                if stage.exit_code == 124 or "timeout" in (stage.log_snippet or "").lower():
                    failure_type = "timeout"
                    recommendations.append(
                        "Consider increasing pipeline timeout or optimizing resource usage"
                    )
                    severity = "warning"
                elif stage.exit_code == 1 or "error" in (stage.log_snippet or "").lower():
                    failure_type = "build_error"
                    recommendations.append(
                        "Review build logs for specific error messages and fix issues"
                    )
                    severity = "error"

        # If no specific issues found
        if not failure_type or failure_type == "unknown":
            failure_type = "general_failure"
            recommendations.append("Review full pipeline logs for error patterns")
            severity = "warning"

        # Estimate fix time
        if failure_type == "test_failure":
            estimated_time = "15-60 minutes"
        elif failure_type == "build_error":
            estimated_time = "30-120 minutes"
        elif failure_type == "timeout":
            estimated_time = "10-30 minutes"
        else:
            estimated_time = "varies"

        return CICDFailureAnalysis(
            analysis_id=f"analysis-{pipeline.pipeline_id}",
            pipeline_id=pipeline.pipeline_id,
            failure_type=failure_type,
            root_cause=self._determine_root_cause(failure_type, affected_stages, affected_tests),
            affected_stages=affected_stages,
            affected_tests=affected_tests,
            recommendations=recommendations,
            severity=severity,
            estimated_fix_time=estimated_time,
            timestamp=self._get_timestamp(),
        )

    @staticmethod
    def _determine_root_cause(
        failure_type: str,
        affected_stages: List[str],
        affected_tests: List[str],
    ) -> str:
        """Determine the root cause of the pipeline failure."""
        if failure_type == "test_failure":
            return "Test assertions failing - may need updated expectations or bug fixes"
        elif failure_type == "build_error":
            return "Compilation or build process error - check dependencies and configuration"
        elif failure_type == "timeout":
            return "Pipeline stage exceeded allocated time - consider optimization"
        elif failure_type == "import_error":
            return "Missing dependencies or incorrect import paths"
        elif failure_type == "resource_exhaustion":
            return "Insufficient compute or memory resources allocated"
        else:
            return "Unknown pipeline failure - requires full log review"

    async def _analyze_test_failures(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """Analyze test failures from pipeline."""
        pipeline_id = context.get("pipeline_id", "")

        if pipeline_id in self.analyzed_pipelines:
            pipeline = self.analyzed_pipelines[pipeline_id]
        else:
            pipeline = CICDPipeline(
                pipeline_id=pipeline_id,
                name=f"pipeline-{pipeline_id}",
                status="failed",
                stages=[],
                test_results=[],
            )

        failed_tests = [t for t in pipeline.test_results if t.status in ("failed", "error")]

        # Categorize failures
        failure_categories: Dict[str, int] = {"unit": 0, "integration": 0, "e2e": 0, "benchmark": 0}
        severity_breakdown: Dict[str, int] = {"critical": 0, "error": 0, "warning": 0, "info": 0}

        for test in failed_tests:
            category = test.category
            if category in failure_categories:
                failure_categories[category] += 1

            sev = test.status
            if sev in severity_breakdown:
                severity_breakdown[sev] += 1

        # Common patterns
        common_patterns: List[str] = []

        import_errors = [t for t in failed_tests if "import" in (t.name or "").lower()]
        if import_errors:
            common_patterns.append(
                f"{len(import_errors)} import/test dependency issue(s)"
            )

        timeout_tests = [t for t in failed_tests if "timeout" in (t.name or "").lower()]
        if timeout_tests:
            common_patterns.append(
                f"{len(timeout_tests)} test timeout issue(s)"
            )

        return {
            "status": "completed",
            "pipeline_id": pipeline_id,
            "total_tests": len(pipeline.test_results),
            "failed_tests": len(failed_tests),
            "passed_tests": len([t for t in pipeline.test_results if t.status == "passed"]),
            "failure_categories": failure_categories,
            "severity_breakdown": severity_breakdown,
            "affected_test_names": [t.name for t in failed_tests],
            "common_patterns": common_patterns,
            "message": f"Analysis of {len(failed_tests)} test failures in pipeline {pipeline_id}",
        }

    async def _pipeline_health(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """Check overall pipeline health."""
        # Return health summary based on analyzed pipelines
        total_pipelines = len(self.analyzed_pipelines)
        completed_pipelines = sum(
            1 for p in self.analyzed_pipelines.values()
            if p.status in ("passed", "completed")
        )
        failed_pipelines = sum(
            1 for p in self.analyzed_pipelines.values()
            if p.status in ("failed", "error")
        )

        if total_pipelines == 0:
            health_score = 100
            status = "healthy"
        elif failed_pipelines / total_pipelines < 0.1:
            health_score = 90
            status = "healthy"
        elif failed_pipelines / total_pipelines < 0.3:
            health_score = 70
            status = "warning"
        else:
            health_score = 50
            status = "critical"

        return {
            "status": "completed",
            "health_status": status,
            "health_score": health_score,
            "total_pipelines": total_pipelines,
            "completed_pipelines": completed_pipelines,
            "failed_pipelines": failed_pipelines,
            "success_rate": round(completed_pipelines / total_pipelines * 100, 2) if total_pipelines else 100,
            "message": f"Pipeline health: {status} ({health_score}/100)",
        }

    async def _regression_detection(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """Detect test regressions across pipeline runs."""
        pipeline_id = context.get("pipeline_id", "")

        # Return regression analysis
        return {
            "status": "completed",
            "pipeline_id": pipeline_id,
            "regressions_detected": 0,  # Would compare with historical data
            "new_failures": [],
            "flaky_tests": [],
            "improvements": [],
            "message": "Regression detection requires historical pipeline data",
        }

    async def _remediation_recommendations(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """Get remediation recommendations for pipeline failure."""
        pipeline_id = context.get("pipeline_id", "")
        failure_type = context.get("failure_type", "unknown")

        if pipeline_id in self.analyzed_pipelines:
            pipeline = self.analyzed_pipelines[pipeline_id]
        else:
            pipeline = CICDPipeline(
                pipeline_id=pipeline_id,
                name=f"pipeline-{pipeline_id}",
                status="failed",
            )

        # Get previous analysis or generate recommendations
        analysis_key = f"analysis-{pipeline_id}"

        if analysis_key in self.failure_analyses:
            analysis = self.failure_analyses[analysis_key]
        else:
            analysis = await self._analyze_pipeline_failure(pipeline)

        # Enhance recommendations based on failure type
        base_recs = analysis.recommendations

        type_specific_recs: Dict[str, List[str]] = {
            "test_failure": [
                "Review recent code changes that may have introduced regressions",
                "Run tests in isolation to identify flaky tests",
                "Add or update test fixtures and mocks as needed",
                "Consider adding integration tests for critical paths",
            ],
            "build_error": [
                "Verify all dependencies are installed and versions are compatible",
                "Check for breaking changes in dependency updates",
                "Clean build cache and re-run: make clean && make build",
                "Verify development environment matches production setup",
            ],
            "timeout": [
                "Profile pipeline stages to identify bottlenecks",
                "Consider parallelizing independent stages",
                "Increase timeout thresholds if optimization not sufficient",
                "Review resource allocation for each stage",
            ],
            "import_error": [
                "Run: pip install -r requirements.txt to install dependencies",
                "Verify Python path and virtual environment activation",
                "Check for conflicting package versions",
                "Update import paths to match new module structure",
            ],
            "resource_exhaustion": [
                "Increase CPU/memory limits for affected resources",
                "Review resource requests and limits configuration",
                "Optimize resource-intensive operations",
                "Consider horizontal scaling for parallelizable workloads",
            ],
        }

        type_recs = type_specific_recs.get(failure_type, [])
        all_recs = base_recs + type_recs

        return {
            "status": "completed",
            "pipeline_id": pipeline_id,
            "failure_type": failure_type,
            "root_cause": analysis.root_cause,
            "affected_stages": analysis.affected_stages,
            "affected_tests": analysis.affected_tests,
            "recommendations": all_recs,
            "severity": analysis.severity,
            "estimated_fix_time": analysis.estimated_fix_time,
            "message": f"Remediation recommendations for {pipeline_id}",
        }

    @staticmethod
    def _get_timestamp() -> str:
        from datetime import datetime, timezone
        return datetime.now(timezone.utc).isoformat()