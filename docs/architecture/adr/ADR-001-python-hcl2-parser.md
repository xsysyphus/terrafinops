# ADR-001: Use python-hcl2 for Terraform HCL Parsing

**Status:** Accepted
**Date:** 2026-02-17
**Deciders:** TerraFinOps team

---

## Context

TerraFinOps Intelligence requires parsing Terraform HCL files (.tf) to extract resource definitions, variables, and metadata. We need a reliable Python library that handles modern HCL2 syntax.

## Decision Drivers

- Must support HCL2 syntax (Terraform 0.12+)
- Should be actively maintained
- Must handle complex expressions (variables, locals, functions)
- Low latency — parsing must complete in <1s per file

## Options Considered

| Option | Pros | Cons |
|--------|------|------|
| **python-hcl2** (chosen) | Pure Python, HCL2 support, active maintenance | Limited template expression support |
| hcl | HCL1 only | Outdated, not supported for modern TF |
| terraform-json | Only parses JSON plan output | Doesn't read .tf files |
| Custom regex parser | Full control | High maintenance, error-prone |
| Call `terraform init` + `terraform validate` | Official support | Requires Terraform binary, slow |

## Decision

Use **python-hcl2** as the primary HCL parser, supplemented by `terraform show -json` plan parsing for CI/CD workflows.

## Consequences

**Positive:**
- Pure Python dependency, easy to install
- No Terraform binary required for static analysis
- Fast parsing (<100ms per file)

**Negative:**
- Complex dynamic expressions (e.g., `for_each`, `count`) may not fully resolve
- `${var.xxx}` references appear as literal strings (requires variable resolution layer)

## Mitigation

We document the limitation and recommend `terraform plan -out=tfplan && terraform show -json tfplan` for production CI/CD pipelines where expression resolution is critical.
