"""Software Engineering Agent for the enterprise platform.

Implements repository analysis, code review, dependency analysis and software diagnostics
as specified in the Broadcom Principal AI Development Engineer role requirements.
"""

from __future__ import annotations

import ast
import json
import os
from typing import Any, Dict, List, Optional, cast
from pathlib import Path

from pydantic import BaseModel, Field, validator


class DependencyInfo(BaseModel):
    """Software dependency information."""

    name: str = Field(..., description="Dependency name")
    version: Optional[str] = Field(None, description="Pinned version")
    requirements: Optional[str] = Field(None, description="Requirement string")
    type: str = Field("direct", description="direct, transitive, or dev")
    category: str = Field("runtime", description="runtime, test, or build")
    license: Optional[str] = Field(None, description="Package license")
    vulnerabilities: List[str] = Field(
        default_factory=list, description="Known vulnerability IDs")

    @validator("type")
    def validate_type(cls, v):
        allowed = ["direct", "transitive", "dev"]
        if v not in allowed:
            raise ValueError(f"type must be one of {allowed}")
        return v

    @validator("category")
    def validate_category(cls, v):
        allowed = ["runtime", "test", "build"]
        if v not in allowed:
            raise ValueError(f"category must be one of {allowed}")
        return v


class SoftwareModule(BaseModel):
    """Represents a software module or component."""

    module_id: str = Field(..., description="Unique module identifier")
    name: str = Field(..., description="Module name")
    path: str = Field(..., description="File or package path")
    language: str = Field(..., description="Programming language")
    version: Optional[str] = Field(None, description="Module version")
    dependencies: List[DependencyInfo] = Field(
        default_factory=list, description="Module dependencies")
    lines_of_code: Optional[int] = Field(None, description="Estimated LOC")
    last_modified: Optional[str] = Field(
        None, description="ISO 8601 last modified timestamp")
    complexity_score: Optional[float] = Field(
        None, description="Cyclomatic complexity score")
    test_coverage: Optional[float] = Field(
        None, description="Test coverage percentage")

    @validator("language")
    def validate_language(cls, v):
        allowed = ["python", "javascript", "typescript", "java", "go", "rust", "c", "cpp"]
        if v not in allowed:
            raise ValueError(f"language must be one of {allowed}")
        return v


class CodeIssue(BaseModel):
    """Represents a code quality or security issue."""

    issue_id: str = Field(..., description="Unique issue identifier")
    severity: str = Field("info", description="info, warning, error, critical")
    category: str = Field(..., description="e.g., security, style, performance, correctness")
    message: str = Field(..., description="Human-readable description")
    line_number: Optional[int] = Field(None, description="Source line number")
    file_path: Optional[str] = Field(None, description="Source file path")
    suggestion: Optional[str] = Field(None, description="Remediation suggestion")
    auto_fixable: bool = Field(False, description="Whether auto-fix is available")

    @validator("severity")
    def validate_severity(cls, v):
        allowed = ["info", "warning", "error", "critical"]
        if v not in allowed:
            raise ValueError(f"severity must be one of {allowed}")
        return v

    @validator("category")
    def validate_category(cls, v):
        allowed = ["security", "style", "performance", "correctness", "formatting"]
        if v not in allowed:
            raise ValueError(f"category must be one of {allowed}")
        return v


class RepositoryAnalysis(BaseModel):
    """Complete repository analysis result."""

    repository_path: str
    total_files: int
    total_lines_of_code: int
    languages: Dict[str, int]
    dependencies: List[DependencyInfo]
    modules: List[SoftwareModule]
    issues: List[CodeIssue]
    overall_health: str = Field("unknown", description="healthy, warning, critical")
    last_analyzed: str = Field(..., description="ISO 8601 timestamp")

    @validator("overall_health")
    def validate_health(cls, v):
        allowed = ["healthy", "warning", "critical"]
        if v not in allowed:
            raise ValueError(f"overall_health must be one of {allowed}")
        return v


class SoftwareEngineeringAgent:
    """Software Engineering Agent responsible for:

    - Repository analysis and dependency mapping
    - Code review and issue detection
    - Dependency analysis and vulnerability scanning
    - CI/CD failure diagnostics
    - Software diagnostics and remediation recommendations
    """

    def __init__(self, name: str = "software-engineering-agent"):
        self.name = name
        self.analyzed_repositories: Dict[str, RepositoryAnalysis] = {}

    async def execute(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """Execute software engineering tasks based on context.

        Supported operations:
        - analyze_repository: Analyze a software repository
        - code_review: Review code for issues
        - diagnose_cicd: Diagnose CI/CD pipeline failures
        - dependency_audit: Audit dependencies for vulnerabilities
        - health_check: Check repository health
        """

        operation = context.get("operation", "health_check")
        repo_path = context.get("repository_path")

        if not repo_path:
            raise ValueError("repository_path required for software operations")

        if operation == "analyze_repository":
            return await self._analyze_repository(context)
        elif operation == "code_review":
            return await self._code_review(context)
        elif operation == "diagnose_cicd":
            return await self._diagnose_cicd(context)
        elif operation == "dependency_audit":
            return await self._dependency_audit(context)
        elif operation == "health_check":
            return await self._health_check(context)
        else:
            raise ValueError(f"Unknown operation: {operation}")

    async def _analyze_repository(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """Analyze a software repository."""
        repo_path = context.get("repository_path", "")

        if not os.path.isdir(repo_path):
            # Return analysis for non-existent path
            analysis = RepositoryAnalysis(
                repository_path=repo_path,
                total_files=0,
                total_lines_of_code=0,
                languages={},
                dependencies=[],
                modules=[],
                issues=[],
                overall_health="warning",
                last_analyzed=self._get_timestamp(),
            )
            self.analyzed_repositories[repo_path] = analysis
            return {
                "status": "completed",
                "analysis": analysis.dict(),
                "message": f"Repository analysis for {repo_path} (path not found, generated placeholder)",
            }

        # Perform actual analysis
        analysis = await self._perform_repository_analysis(repo_path)
        self.analyzed_repositories[repo_path] = analysis

        return {
            "status": "completed",
            "analysis": analysis.dict(),
            "message": f"Repository analysis complete for {repo_path}",
        }

    async def _perform_repository_analysis(self, repo_path: str) -> RepositoryAnalysis:
        """Perform the actual repository analysis."""
        total_files = 0
        languages: Dict[str, int] = {}
        all_dependencies: List[DependencyInfo] = []
        all_modules: List[SoftwareModule] = []
        all_issues: List[CodeIssue] = []
        total_lines = 0

        # Walk the repository
        for root, dirs, files in os.walk(repo_path):
            # Skip common directories
            dirs[:] = [d for d in dirs if d not in {".git", ".venv", "node_modules", "__pycache__"}]

            for filename in files:
                filepath = os.path.join(root, filename)
                total_files += 1

                # Determine language by extension
                ext = os.path.splitext(filename)[1].lower()
                language = self._get_language_from_extension(ext)
                languages[language] = languages.get(language, 0) + 1

                # Try to parse file for dependencies and issues
                try:
                    lines_of_code = 0
                    file_issues: List[CodeIssue] = []
                    file_deps: List[DependencyInfo] = []

                    with open(filepath, "r", encoding="utf-8", errors="ignore") as f:
                        content = f.read()
                        lines_of_code = len(content.splitlines())
                        total_lines += lines_of_code

                        # Parse Python files for imports
                        if language == "python":
                            file_deps.extend(self._parse_python_imports(content, filepath))
                            file_issues.extend(self._python_code_review(content, filepath))

                        # Parse package.json for JavaScript/TypeScript
                        elif language in ("javascript", "typescript") and filename in ("package.json",):
                            file_deps.extend(self._parse_package_json(content, filepath))

                        # General issue detection
                        file_issues.extend(self._general_issue_detection(content, filepath))

                    # Create module info
                    module = SoftwareModule(
                        module_id=f"mod-{total_files}",
                        name=filename,
                        path=filepath,
                        language=language,
                        lines_of_code=lines_of_code,
                        dependencies=file_deps,
                        last_modified=self._get_timestamp(),
                    )
                    all_modules.append(module)

                    all_issues.extend(file_issues)

                except Exception:
                    # Skip files that can't be read
                    pass

        # Deduplicate dependencies
        seen = set()
        unique_deps = []
        for dep in all_deps:
            key = dep.name.lower()
            if key not in seen:
                seen.add(key)
                unique_deps.append(dep)

        # Calculate overall health
        critical_issues = sum(1 for i in all_issues if i.severity == "critical")
        warning_issues = sum(1 for i in all_issues if i.severity == "warning")

        if critical_issues > 0:
            overall_health = "critical"
        elif warning_issues > 5:
            overall_health = "warning"
        else:
            overall_health = "healthy"

        return RepositoryAnalysis(
            repository_path=repo_path,
            total_files=total_files,
            total_lines_of_code=total_lines,
            languages=languages,
            dependencies=unique_deps,
            modules=all_modules,
            issues=all_issues,
            overall_health=overall_health,
            last_analyzed=self._get_timestamp(),
        )

    @staticmethod
    def _get_language_from_extension(ext: str) -> str:
        mapping = {
            ".py": "python",
            ".js": "javascript",
            ".ts": "typescript",
            ".jsx": "javascript",
            ".tsx": "typescript",
            ".java": "java",
            ".go": "go",
            ".rs": "rust",
            ".c": "c",
            ".cpp": "cpp",
            ".h": "c",
            ".hpp": "cpp",
        }
        return mapping.get(ext, "unknown")

    @staticmethod
    def _parse_python_imports(content: str, filepath: str) -> List[DependencyInfo]:
        """Parse Python imports to extract dependencies."""
        deps: List[DependencyInfo] = []

        try:
            tree = ast.parse(content)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        dep_name = alias.name.split(".")[0]
                        deps.append(DependencyInfo(
                            name=dep_name,
                            type="direct",
                            category="runtime",
                        ))
                elif isinstance(node, ast.ImportFrom):
                    if node.module:
                        dep_name = node.module.split(".")[0]
                        deps.append(DependencyInfo(
                            name=dep_name,
                            type="direct",
                            category="runtime",
                        ))
        except SyntaxError:
            pass

        return deps

    @staticmethod
    def _parse_package_json(content: str, filepath: str) -> List[DependencyInfo]:
        """Parse package.json to extract dependencies."""
        deps: List[DependencyInfo] = []

        try:
            import json as json_mod
            data = json_mod.loads(content)

            for section in ["dependencies", "devDependencies"]:
                if section in data:
                    for name, version in data[section].items():
                        deps.append(DependencyInfo(
                            name=name,
                            version=version,
                            type="direct",
                            category=section.replace("Dependencies", "").lower(),
                        ))
        except (json_mod.JSONDecodeError, ValueError):
            pass

        return deps

    @staticmethod
    def _python_code_review(content: str, filepath: str) -> List[CodeIssue]:
        """Perform basic Python code review."""
        issues: List[CodeIssue] = []

        try:
            tree = ast.parse(content)

            for node in ast.walk(tree):
                # Check for broad exception handling
                if isinstance(node, ast.Try):
                    handlers = [h.type for h in node.handlers if h.type]
                    if handlers and any(t in (ast.Exception, Exception) for t in handlers):
                        issues.append(CodeIssue(
                            issue_id=f"broad-exception-{node.lineno}",
                            severity="warning",
                            category="correctness",
                            message="Broad exception handling detected",
                            line_number=node.lineno,
                            file_path=filepath,
                            suggestion="Catch specific exceptions instead of bare Exception",
                            auto_fixable=False,
                        ))

                # Check for potential SQL injection patterns (simplified)
                if isinstance(node, ast.Str):
                    pass  # Would need sqlparse for proper detection

        except SyntaxError:
            pass

        return issues

    @staticmethod
    def _general_issue_detection(content: str, filepath: str) -> List[CodeIssue]:
        """General issue detection across languages."""
        issues: List[CodeIssue] = []
        lines = content.splitlines()

        for i, line in enumerate(lines, 1):
            # Check for hardcoded credentials (simple patterns)
            if re.search(r'(password|secret|key)\s*=\s*["\'][^"\']+["\']', line, re.I):
                issues.append(CodeIssue(
                    issue_id=f"hardcoded-cred-{i}",
                    severity="critical",
                    category="security",
                    message="Potential hardcoded credential detected",
                    line_number=i,
                    file_path=filepath,
                    suggestion="Use environment variables or secret management",
                    auto_fixable=True,
                ))

            # Check for TODO/FIXME comments
            if re.search(r'TODO|FIXME', line, re.I):
                issues.append(CodeIssue(
                    issue_id=f"todo-{i}",
                    severity="info",
                    category="correctness",
                    message="TODO/FIXME comment found",
                    line_number=i,
                    file_path=filepath,
                    suggestion="Address TODO/FIXME items",
                    auto_fixable=False,
                ))

        return issues

    async def _code_review(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """Perform code review on specific code."""
        code = context.get("code", "")
        language = context.get("language", "python")

        issues: List[CodeIssue] = []

        if language == "python":
            try:
                tree = ast.parse(code)
                for node in ast.walk(tree):
                    # Check for use of eval()
                    if isinstance(node, ast.Call):
                        if isinstance(node.func, ast.Name) and node.func.id == "eval":
                            issues.append(CodeIssue(
                                issue_id=f"eval-use-{node.lineno}",
                                severity="critical",
                                category="security",
                                message="Use of eval() detected - security risk",
                                line_number=node.lineno,
                                suggestion="Avoid eval(); use json.loads() or ast.literal_eval() instead",
                                auto_fixable=True,
                            ))
            except SyntaxError:
                pass
        else:
            # General pattern checking
            lines = code.splitlines()
            for i, line in enumerate(lines, 1):
                if re.search(r'(password|secret|api_key)\s*=', line, re.I):
                    issues.append(CodeIssue(
                        issue_id=f"credential-{i}",
                        severity="critical",
                        category="security",
                        message="Potential hardcoded credential",
                        line_number=i,
                        suggestion="Use environment variables",
                        auto_fixable=True,
                    ))

        return {
            "status": "completed",
            "language": language,
            "issues": [i.dict() for i in issues],
            "total_issues": len(issues),
        }

    async def _diagnose_cicd(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """Diagnose CI/CD pipeline failures."""
        pipeline_log = context.get("pipeline_log", "")
        failure_type = context.get("failure_type", "unknown")

        issues: List[CodeIssue] = []
        recommendations: List[str] = []

        if not pipeline_log:
            return {
                "status": "completed",
                "failure_type": failure_type,
                "issues": [],
                "recommendations": ["Provide pipeline log for analysis"],
            }

        lines = pipeline_log.splitlines()

        # Common CI/CD failure patterns
        for i, line in enumerate(lines, 1):
            # Test failures
            if re.search(r'(test|spec).*fail|FAILED', line, re.I):
                issues.append(CodeIssue(
                    issue_id=f"test-fail-{i}",
                    severity="error",
                    category="correctness",
                    message=f"Test failure detected: {line[:100]}",
                    line_number=i,
                    suggestion="Review test expectations and update if needed",
                    auto_fixable=False,
                ))

            # Import errors
            if re.search(r'ImportError|ModuleNotFoundError', line, re.I):
                issues.append(CodeIssue(
                    issue_id=f"import-error-{i}",
                    severity="error",
                    category="correctness",
                    message=f"Import error: {line[:100]}",
                    line_number=i,
                    suggestion="Install missing dependencies or fix import paths",
                    auto_fixable=False,
                ))

            # Build errors
            if re.search(r'(compile|build).*error|ERROR', line, re.I):
                issues.append(CodeIssue(
                    issue_id=f"build-error-{i}",
                    severity="error",
                    category="correctness",
                    message=f"Build error: {line[:100]}",
                    line_number=i,
                    suggestion="Check compilation errors and fix issues",
                    auto_fixable=False,
                ))

            # Timeout
            if re.search(r'timeout|TIMEOUT', line, re.I):
                issues.append(CodeIssue(
                    issue_id=f"timeout-{i}",
                    severity="warning",
                    category="performance",
                    message=f"Pipeline timeout: {line[:100]}",
                    line_number=i,
                    suggestion="Consider increasing timeout or optimizing pipeline steps",
                    auto_fixable=False,
                ))

        # Generate recommendations based on issues
        critical_issues = [i for i in issues if i.severity == "critical"]
        error_issues = [i for i in issues if i.severity == "error"]

        if critical_issues:
            recommendations.append("Address critical security and correctness issues first")
        if error_issues:
            recommendations.append("Fix all error-level issues before re-running pipeline")

        # Specific recommendations based on failure type
        if failure_type == "test_failure":
            recommendations.append("Review recent test changes and identify regressions")
            recommendations.append("Run tests in isolation to identify flaky tests")
        elif failure_type == "build_error":
            recommendations.append("Check build environment consistency")
            recommendations.append("Verify all dependencies are available")
        elif failure_type == "import_error":
            recommendations.append("Install missing packages: pip install -r requirements.txt")
            recommendations.append("Verify Python path and virtual environment")

        return {
            "status": "completed",
            "failure_type": failure_type,
            "pipeline_log_summary": pipeline_log[:500] if pipeline_log else "",
            "issues": [i.dict() for i in issues],
            "total_issues": len(issues),
            "recommendations": recommendations,
        }

    async def _dependency_audit(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """Audit dependencies for vulnerabilities."""
        repository_path = context.get("repository_path", "")

        if not repository_path or repository_path not in self.analyzed_repositories:
            return {
                "status": "completed",
                "message": "No analyzed repository found",
                "vulnerabilities": [],
            }

        analysis = self.analyzed_repositories[repository_path]
        vulnerabilities: List[Dict[str, Any]] = []

        for dep in analysis.dependencies:
            # Simple heuristic: flag common vulnerable patterns
            if dep.version:
                # Check for known old versions
                version_str = dep.version.lower()
                if any(pattern in version_str for pattern in ["0.", "old", "deprecated"]):
                    vulnerabilities.append({
                        "dependency": dep.name,
                        "version": dep.version,
                        "risk": "potentially_outdated",
                        "suggestion": f"Consider updating {dep.name} to latest version",
                    })

        return {
            "status": "completed",
            "vulnerabilities": vulnerabilities,
            "total_dependencies": len(analysis.dependencies),
            "audited": True,
        }

    async def _health_check(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """Check repository health."""
        repo_path = context.get("repository_path", "")

        if not repo_path or repo_path not in self.analyzed_repositories:
            # Quick health check
            if os.path.isdir(repo_path):
                file_count = sum(1 for _ in Path(repo_path).rglob('*') if _.is_file())
                return {
                    "status": "completed",
                    "repository_path": repo_path,
                    "file_count": file_count,
                    "health_status": "healthy" if file_count > 0 else "empty",
                    "message": f"Repository {repo_path} exists with {file_count} files",
                }
            return {
                "status": "completed",
                "repository_path": repo_path,
                "health_status": "error",
                "message": f"Repository {repo_path} not found",
            }

        analysis = self.analyzed_repositories[repo_path]
        return {
            "status": "completed",
            "repository_path": repo_path,
            "health_status": analysis.overall_health,
            "total_files": analysis.total_files,
            "total_issues": len(analysis.issues),
            "critical_issues": sum(1 for i in analysis.issues if i.severity == "critical"),
            "message": f"Repository health: {analysis.overall_health}",
        }

    @staticmethod
    def _get_timestamp() -> str:
        from datetime import datetime, timezone
        return datetime.now(timezone.utc).isoformat()