# OPA Policy: Tagging Compliance
# Save as: policies/tagging.rego
# Test with: opa eval --input plan.json --data policies/ "data.terrafinops.deny"

package terrafinops

import future.keywords.in

# Required tags for ALL billable resources
required_tags := {"Environment", "Project", "Owner", "CostCenter"}

# Allowed environment values
valid_environments := {"dev", "development", "staging", "production", "prod"}

# DENY: Missing required tags
deny contains msg if {
    resource := input.resources[_]
    is_billable_resource(resource)
    missing := required_tags - {key | resource.config.tags[key]}
    count(missing) > 0
    msg := sprintf(
        "TAGS-001: Resource '%s' (%s) is missing required tags: %v",
        [resource.id, resource.type, missing]
    )
}

# DENY: Invalid environment tag value
deny contains msg if {
    resource := input.resources[_]
    env := resource.config.tags.Environment
    not env in valid_environments
    msg := sprintf(
        "TAGS-002: Resource '%s' has invalid Environment tag '%s'. Allowed: %v",
        [resource.id, env, valid_environments]
    )
}

# DENY: RDS publicly accessible
deny contains msg if {
    resource := input.resources[_]
    resource.type == "aws_db_instance"
    resource.config.publicly_accessible == true
    msg := sprintf("SEC-001: RDS instance '%s' must not be publicly accessible", [resource.id])
}

# DENY: Production RDS without deletion protection
deny contains msg if {
    resource := input.resources[_]
    resource.type == "aws_db_instance"
    resource.config.tags.Environment in {"prod", "production"}
    resource.config.deletion_protection != true
    msg := sprintf(
        "SEC-002: Production RDS instance '%s' must have deletion_protection = true",
        [resource.id]
    )
}

# WARN: Large EC2 instances (advisory, not blocking)
warn contains msg if {
    resource := input.resources[_]
    resource.type == "aws_instance"
    large_instances := {"m5.8xlarge", "m5.12xlarge", "r5.8xlarge", "c5.18xlarge"}
    resource.config.instance_type in large_instances
    msg := sprintf(
        "COST-001: EC2 instance '%s' uses %s — verify rightsizing",
        [resource.id, resource.config.instance_type]
    )
}

# Helper: Determine if resource is billable (not free/metadata resources)
is_billable_resource(resource) if {
    free_types := {"aws_vpc", "aws_subnet", "aws_route_table", "aws_internet_gateway",
                   "aws_security_group", "aws_iam_role", "aws_iam_policy"}
    not resource.type in free_types
    startswith(resource.type, "aws_")
}
