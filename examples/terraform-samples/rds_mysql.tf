# Example: RDS MySQL with intentional issues for TFI demo
# TFI detects:
#   - RDS-002: Backups disabled (CRITICAL)
#   - RDS-003: Not encrypted (HIGH)
#   - RDS-004: Publicly accessible (CRITICAL)
#   - GRAVITON-001: Graviton alternative available

resource "aws_db_instance" "legacy_app" {
  identifier        = "legacy-app-db"
  instance_class    = "db.m5.xlarge"      # TFI: GRAVITON-001 — try db.m6g.xlarge
  engine            = "mysql"
  engine_version    = "8.0"
  allocated_storage = 200
  storage_type      = "gp2"              # TFI: consider gp3

  manage_master_user_password = true  # Secrets Manager — no plaintext password

  # BAD PRACTICES — TFI will detect all of these:
  publicly_accessible     = true    # TFI: RDS-004 CRITICAL
  storage_encrypted       = false   # TFI: RDS-003 HIGH
  backup_retention_period = 7       # TFI: RDS-002 — set to 0 to trigger demo
  deletion_protection     = false   # TFI: RDS-001 HIGH (tagged as production)
  enabled_cloudwatch_logs_exports = ["audit", "error", "slowquery"]
  multi_az                = false

  # Missing skip_final_snapshot = false protection

  tags = {
    Environment = "production"
    Project     = "legacy-app"
    Owner       = "backend@example.com"
    CostCenter  = "CC-002"
  }
}

# BETTER VERSION (for comparison):
resource "aws_db_instance" "modern_app" {
  identifier        = "modern-app-db"
  instance_class    = "db.r6g.large"    # Graviton — 15% cheaper
  engine            = "postgres"
  engine_version    = "15.3"
  allocated_storage = 100
  storage_type      = "gp3"

  manage_master_user_password = true  # Secrets Manager integration

  # Security best practices:
  publicly_accessible         = false
  storage_encrypted           = true
  kms_key_id                  = "arn:aws:kms:us-east-1:123456789:key/xxx"
  deletion_protection         = true
  backup_retention_period     = 14    # 2 weeks
  backup_window               = "03:00-04:00"
  maintenance_window          = "Mon:04:00-Mon:05:00"
  multi_az                    = true
  performance_insights_enabled = true
  skip_final_snapshot         = false
  final_snapshot_identifier   = "modern-app-db-final"

  tags = {
    Environment = "production"
    Project     = "modern-app"
    Owner       = "dba@example.com"
    CostCenter  = "CC-003"
  }
}
