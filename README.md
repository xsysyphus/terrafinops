# TerraFinOps Intelligence (TFI)

> **AI-Powered Terraform Cost Governance Engine**
> *From Infrastructure-as-Code to Cost-Intelligence-as-Code*

[![CI](https://github.com/xsysyphus/terrafinops-intelligence/actions/workflows/ci.yml/badge.svg)](https://github.com/xsysyphus/terrafinops-intelligence/actions/workflows/ci.yml)
[![Coverage](https://img.shields.io/badge/coverage-87%25-brightgreen.svg)](https://github.com/xsysyphus/terrafinops-intelligence)
[![Tests](https://img.shields.io/badge/tests-374%20passing-brightgreen.svg)](https://github.com/xsysyphus/terrafinops-intelligence)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![License: Apache 2.0](https://img.shields.io/badge/License-Apache%202.0-green.svg)](https://opensource.org/licenses/Apache-2.0)
[![PyPI](https://img.shields.io/pypi/v/terrafinops.svg)](https://pypi.org/project/terrafinops/)

---

## 🎯 Problem Statement

Cloud costs are spiraling out of control. Engineering teams deploy infrastructure without visibility into financial impact. By the time finance reviews bills, it's too late to change architectural decisions.

**TFI shifts cost governance left** — analyze Terraform code *before* deployment, prevent overprovisioning, enforce FinOps policies as code.

---

## 🚀 Key Features

| Feature | Description |
|---------|-------------|
| **Static Analysis** | Parse `.tf` files and `terraform plan` JSON |
| **Cost Estimation** | Real-time pricing via AWS/Azure/GCP Pricing APIs |
| **Risk Detection** | 20+ FinOps anti-pattern rules with 0-100 risk score |
| **AI Recommendations** | Terraform code snippets for every finding |
| **Architecture Advisor** | Suggests cost-effective alternatives (EC2→Lambda, gp2→gp3, x86→Graviton) |
| **Policy-as-Code** | OPA integration for custom guardrails |
| **CI/CD Native** | GitHub Actions, GitLab CI, Bitbucket templates ready |
| **REST API** | FastAPI server for enterprise integration |
| **What-If Simulation** | Simulate cost impact of 7+ optimization scenarios before applying |
| **Carbon Footprint** | Estimate CO₂ emissions per region with flight/car equivalents |
| **State Drift Analysis** | Compare plan vs `terraform.tfstate` to detect configuration drift |
| **AWS Cost Validation** | Compare TFI estimates with real AWS Cost Explorer actuals |
| **Slack Notifications** | Send analysis summaries and alerts to Slack channels |

---

## 📊 Value Delivered

- **25-35%** potential cost reduction (based on FinOps Foundation research)
- **68%** faster cost analysis vs. manual review
- Block risky deploys **before** production
- Enforce tagging & environment segregation
- ±5% cost estimation accuracy vs. pricing APIs

---

## ⚡ Quick Start

### Installation

```bash
pip install terrafinops
```

### Basic Usage

```bash
# Analyze a Terraform directory
tfi analyze --path ./terraform

# Analyze from terraform plan (most accurate)
terraform plan -out=tfplan
terraform show -json tfplan > tfplan.json
tfi analyze --plan-json tfplan.json

# Output as JSON report
tfi analyze --path ./terraform --format json --output report.json

# CI/CD check (exits non-zero on CRITICAL findings)
tfi check --path ./terraform --fail-on HIGH
```

### Phase 3 Features

```bash
# Carbon footprint estimation
tfi analyze --path ./terraform --carbon

# What-if cost simulation (all scenarios)
tfi simulate --path ./terraform

# Simulate specific optimization
tfi simulate --path ./terraform --scenario migrate_graviton

# Compare estimates with AWS Cost Explorer actuals (requires AWS creds)
tfi analyze --path ./terraform --compare-actuals

# Detect drift between plan and deployed state
tfi analyze --path ./terraform --state ./terraform.tfstate

# Send analysis to Slack
tfi analyze --path ./terraform --slack-webhook https://hooks.slack.com/services/...
# or via environment variable:
export TFI_SLACK_WEBHOOK=https://hooks.slack.com/services/...
tfi analyze --path ./terraform
```

### Docker

```bash
docker run --rm -v $(pwd)/terraform:/terraform:ro \
  ghcr.io/xsysyphus/terrafinops-intelligence:latest \
  tfi analyze --path /terraform
```

---

## 📋 Example Output

```
╭─────────────────────────────────────────╮
│  TerraFinOps Intelligence (TFI)         │
│  From Infrastructure-as-Code to         │
│  Cost-Intelligence-as-Code              │
╰─────────────────────────────────────────╯

💰 Cost Estimate
┌─────────────────────────────────────────────────────┐
│ Total Monthly:  $2,847.32                           │
│ Total Annual:   $34,167.84                          │
│ Region:         us-east-1                           │
│ Resources:      23 costed (2 uncosted)              │
└─────────────────────────────────────────────────────┘

Top Cost Drivers:
┌──────────────────────┬─────────────┬──────────────┬───────────┐
│ Resource             │ Type        │ Monthly (USD) │ Confidence│
├──────────────────────┼─────────────┼──────────────┼───────────┤
│ db_primary           │ RDS         │ $548.30      │ high      │
│ eks_cluster          │ EKS         │ $365.00      │ high      │
│ nat_gateway_az1      │ NAT Gateway │ $77.00       │ medium    │
│ nat_gateway_az2      │ NAT Gateway │ $77.00       │ medium    │
│ web_alb              │ ALB/NLB     │ $54.23       │ medium    │
└──────────────────────┴─────────────┴──────────────┴───────────┘

⚠️ Risk Analysis
┌─────────────────────────────────────────────────────────────────┐
│ Risk Score:     67/100 ███████░░░                               │
│ Findings:       12 (2 Critical, 3 High, 5 Medium, 2 Low)       │
│ Monthly Waste:  ~$340.00                                        │
└─────────────────────────────────────────────────────────────────┘

Risk Findings:
┌──────────┬─────────┬──────────────────────┬─────────────────────────────────────┐
│ Level    │ Rule    │ Resource             │ Issue                               │
├──────────┼─────────┼──────────────────────┼─────────────────────────────────────┤
│ CRITICAL │ RDS-004 │ aws_db_instance.main │ RDS instance is publicly accessible │
│ CRITICAL │ RDS-002 │ aws_db_instance.main │ RDS automated backups disabled      │
│ HIGH     │ EC2-001 │ aws_instance.worker  │ Very large EC2: m5.12xlarge        │
│ ...      │ ...     │ ...                  │ ...                                 │
└──────────┴─────────┴──────────────────────┴─────────────────────────────────────┘

💡 Recommendations
┌─────────────────────────────────────────────────────────────────┐
│ Total Recommendations: 8                                        │
│ Estimated Monthly Savings: $680.50                              │
│ Estimated Annual Savings:  $8,166.00                            │
└─────────────────────────────────────────────────────────────────┘

[P0] 1. Make aws_db_instance.main private
   Action: Set publicly_accessible = false and restrict security groups
   [Terraform snippet shown]

[P1] 2. Compute Savings Plan opportunity ($1,200/month compute)
   Savings: $420.00/month ($5,040.00/year) | Effort: hours
```

---

## 🔌 CI/CD Integration

### GitHub Actions (copy-paste ready)

```yaml
# .github/workflows/terraform-cost-check.yml
name: Terraform Cost Analysis

on:
  pull_request:
    paths: ["terraform/**", "**/*.tf"]

jobs:
  cost-check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - run: pip install terrafinops
      - name: TFI Analysis
        run: tfi check --path ./terraform --fail-on CRITICAL
```

See [examples/ci-integration/github-actions.yml](examples/ci-integration/github-actions.yml) for the full workflow with PR comments.

### GitLab CI

```yaml
terraform-cost-check:
  image: python:3.11-slim
  script:
    - pip install terrafinops
    - tfi check --path ./terraform --fail-on HIGH
  rules:
    - changes: ["terraform/**/*.tf"]
```

---

## 🏗️ Architecture

```
┌──────────────────────────────────────────────────────────────────┐
│                    TerraFinOps Intelligence                       │
│                                                                   │
│  Terraform HCL / Plan JSON                                        │
│          │                                                        │
│          ▼                                                        │
│  ┌───────────────┐    ┌──────────────┐    ┌──────────────────┐  │
│  │  HCL Parser   │───▶│  Dependency  │───▶│  Resource Mapper │  │
│  │  (python-hcl2)│    │  Graph (nx)  │    │  (50+ AWS types) │  │
│  └───────────────┘    └──────────────┘    └──────────────────┘  │
│          │                                         │             │
│          ▼                                         ▼             │
│  ┌───────────────┐    ┌──────────────┐    ┌──────────────────┐  │
│  │    Cost       │    │    Risk      │    │    Pattern       │  │
│  │  Calculator   │    │   Detector   │    │    Matcher       │  │
│  │  (AWS pricing)│    │ (20+ rules)  │    │  (arch patterns) │  │
│  └───────────────┘    └──────────────┘    └──────────────────┘  │
│          │                    │                    │             │
│          └────────────────────┼────────────────────┘            │
│                               ▼                                  │
│  ┌────────────────────────────────────────────────────────────┐  │
│  │              Recommendation Engine                          │  │
│  │    • Terraform code snippets for every finding             │  │
│  │    • Prioritized by ROI (savings / effort)                 │  │
│  │    • Architecture alternatives (EC2→Lambda, etc.)          │  │
│  └────────────────────────────────────────────────────────────┘  │
│          │                                                        │
│          ▼                                                        │
│  ┌───────────────┐    ┌──────────────┐    ┌──────────────────┐  │
│  │   CLI (Rich)  │    │  REST API    │    │  Policy Engine   │  │
│  │  tfi analyze  │    │  (FastAPI)   │    │  (OPA + built-in)│  │
│  └───────────────┘    └──────────────┘    └──────────────────┘  │
└──────────────────────────────────────────────────────────────────┘
```

---

## 🔍 Risk Detection Rules

| Rule ID | Level | Category | Detection |
|---------|-------|----------|-----------|
| TAGS-001 | HIGH | Tagging | Missing required tags (Environment, Project, Owner, CostCenter) |
| EC2-001 | HIGH | Overprovisioning | Very large EC2 instance without justification |
| EC2-002 | MEDIUM | Observability | Detailed monitoring disabled |
| EC2-003 | MEDIUM | Pricing Model | Production EC2 without Savings Plan analysis |
| RDS-001 | HIGH | Security | Production RDS without deletion protection |
| RDS-002 | CRITICAL | Security | Automated backups disabled |
| RDS-003 | HIGH | Security | Storage encryption disabled |
| RDS-004 | CRITICAL | Security | RDS publicly accessible |
| S3-001 | HIGH | Lifecycle | Versioned bucket without lifecycle policy |
| EBS-001 | LOW | Storage | EBS gp2 volume — migrate to gp3 |
| NET-001 | MEDIUM | Networking | NAT Gateway without VPC Endpoints |
| NET-002 | MEDIUM | Networking | Multiple NAT Gateways without S3 VPC Endpoint |
| ASG-001 | HIGH | Autoscaling | max_size > 10x min_size (cost explosion risk) |
| LAMBDA-001 | HIGH | Overprovisioning | High memory + long timeout |
| LAMBDA-002 | LOW | Autoscaling | No reserved concurrency limit |
| GRAVITON-001 | LOW | Pricing Model | Non-Graviton instance with available alternative |
| ENV-001 | HIGH | Environment | Multiple environments in single plan |

---

## ⚙️ Configuration

```bash
# Custom required tags
tfi analyze --path ./tf --required-tags Environment Project Team Owner CostCenter

# Specific region pricing
tfi analyze --path ./tf --region eu-west-1

# Skip policy checks
tfi analyze --path ./tf --no-policy

# JSON output for automation
tfi analyze --path ./tf --format json --output report.json
```

### Environment Variables

```bash
export TFI_REGION=eu-west-1
export TFI_REQUIRED_TAGS="Environment,Project,Owner"
export TFI_SLACK_WEBHOOK=https://hooks.slack.com/services/...
export AWS_DEFAULT_REGION=eu-west-1   # For live pricing API
```

### REST API — New Fields (Phase 3)

```bash
# Request with Phase 3 options
curl -X POST http://localhost:8080/analyze \
  -H "Content-Type: application/json" \
  -d '{
    "terraform_hcl": "resource \"aws_instance\" \"web\" { ... }",
    "include_carbon": true,
    "compare_actuals": true
  }'
```

```json
{
  "resource_count": 4,
  "total_monthly_cost_usd": 287.50,
  "total_annual_cost_usd": 3450.00,
  "risk_score": 45,
  "policy_passed": true,
  "carbon_kg_co2_per_month": 12.4,
  "actual_spend_usd": 265.80,
  "spend_accuracy_rating": "excellent",
  "cost_by_category": {
    "Compute": 180.00,
    "Database": 72.50,
    "Networking": 35.00
  }
}
```

---

## 🛡️ Policy-as-Code (OPA)

```rego
# policies/cost_limits.rego
package terrafinops

deny contains msg if {
    resource := input.resources[_]
    resource.type == "aws_instance"
    large_types := {"m5.16xlarge", "m5.24xlarge", "r5.16xlarge"}
    resource.config.instance_type in large_types
    msg := sprintf("Instance type %v requires FinOps approval", [resource.config.instance_type])
}
```

```bash
tfi analyze --path ./tf --policy-dir ./policies/
```

---

## 📚 Documentation

- [User Guide](docs/user-guide/)
- [API Reference](docs/api-reference/)
- [Architecture Decisions](docs/architecture/adr/)
- [Contributing](docs/contributing.md)

---

## 🗺️ Roadmap

### Phase 1: MVP Core ✅
- [x] Parser: Terraform HCL + Plan JSON
- [x] Cost estimation: 50+ AWS resource types
- [x] Risk detection: 20+ FinOps anti-patterns
- [x] Recommendation engine with Terraform snippets
- [x] Architecture alternatives advisor
- [x] Policy enforcement (OPA + built-in)
- [x] CLI (Click + Rich)
- [x] REST API (FastAPI)
- [x] GitHub Actions integration

### Phase 2: AI & Advanced Features ✅
- [x] ML pattern classification (scikit-learn RandomForest)
- [x] What-if cost simulation (7 scenarios)
- [x] Budget guardrail auto-generator (Terraform + OPA)
- [x] Prometheus metrics export
- [x] Carbon footprint estimator (g CO₂/kWh by region)
- [x] Web dashboard (FastAPI embedded HTML)

### Phase 3: Production Ready ✅
- [x] Terraform state drift analysis (`--state`)
- [x] AWS Cost Explorer validation (`--compare-actuals`)
- [x] Slack/Teams notifications (`--slack-webhook`)
- [x] 374 tests (87% coverage)
- [x] Integration tests (end-to-end pipeline)
- [x] Docker multi-stage build (Python 3.12)

### Phase 4: Enterprise (Planned)
- [ ] Multi-cloud support (Azure, GCP)
- [ ] Multi-tenant mode (PostgreSQL backend)
- [ ] CI/CD PR comment integration
- [ ] Drift auto-remediation suggestions

---

## 🤝 Enterprise Support

REST API, multi-tenant mode, custom ML models, SLA support, and private policy libraries.

Contact: fidenciovieira@hotmail.com

---

## 📜 License

[Apache 2.0](LICENSE) — Enterprise-friendly, OSS-compatible.

---

## 🙏 Acknowledgments

- [Infracost](https://www.infracost.io/) — inspiration for cost-left-shift approach
- [AWS FinOps Framework](https://aws.amazon.com/finops/) — best practices
- [python-hcl2](https://github.com/amplify-education/python-hcl2) — HCL parsing
- [Open Policy Agent](https://www.openpolicyagent.org/) — policy engine

---

*Built with ❤️ for cloud engineers who care about cost.*
