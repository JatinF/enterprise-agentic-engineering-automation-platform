# Contributing to enterprise-agentic-engineering-automation-platform

## Development Workflow

1. **Fork and clone** the repository
2. **Create a branch** from `main` for your feature
3. **Follow the implementation priority** phases (see README)
4. **Run the quality gates** before committing:
   - Formatting + Linting + Type Checking
   - Unit Tests + Coverage Validation
   - API and Provider Contract Tests
   - Security and Authorization Tests
   - React Build + Frontend Tests
   - Playwright End-to-End Tests
   - Container Build + Vulnerability Scan
   - Helm + Terraform Validation
   - Kubernetes Deployment Smoke Test

## Code Standards

- **Python**: Follow PEP 8, use type hints, black formatting
- **TypeScript/React**: Use functional components, TypeScript strict mode
- **Documentation**: Update ADRs for architectural decisions
- **Tests**: Maintain ≥85% core business logic coverage

## Pull Request Process

1. Ensure all CI/CD quality gates pass
2. Ensure benchmark results are recorded
3. Update documentation as needed
4. Fill in the PR template

## License

By contributing, you agree that your contributions will be licensed under the Apache 2.0 license.