# Example: Basic EC2 infrastructure
# Run: tfi analyze --path examples/terraform-samples

terraform {
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

provider "aws" {
  region = "us-east-1"
}

# ── INTENTIONAL ISSUES FOR DEMO ────────────────────────────────────────────────
# TFI will detect:
#   - EC2-001: Large instance without justification
#   - TAGS-001: Missing required tags (CostCenter)
#   - EC2-002: Monitoring disabled
#   - GRAVITON-001: Could use Graviton equivalent
# ─────────────────────────────────────────────────────────────────────────────

resource "aws_instance" "web" {
  ami           = "ami-0c02fb55956c7d316"
  instance_type = "m5.4xlarge"  # TFI: Large instance — is this justified?
  monitoring    = false          # TFI: EC2-002 — enable detailed monitoring

  # IMDSv2 required — TFI still flags EC2-001 (size) and EC2-002 (monitoring)
  metadata_options {
    http_tokens   = "required"
    http_endpoint = "enabled"
  }

  root_block_device {
    volume_type = "gp2"  # TFI: EBS-001 — migrate to gp3 (20% cheaper)
    volume_size = 50
  }

  tags = {
    Environment = "production"
    Project     = "ecommerce"
    Owner       = "backend-team@example.com"
    # Missing: CostCenter — TFI will flag TAGS-001
  }
}

resource "aws_autoscaling_group" "web" {
  min_size         = 1
  max_size         = 50   # TFI: ASG-001 — 50x min_size is risky!
  desired_capacity = 3

  launch_template {
    id      = aws_launch_template.web.id
    version = "$Latest"
  }

  tag {
    key                 = "Environment"
    value               = "production"
    propagate_at_launch = true
  }
}

resource "aws_launch_template" "web" {
  name_prefix   = "web-lt-"
  instance_type = "m5.xlarge"
  image_id      = "ami-0c02fb55956c7d316"

  metadata_options {
    http_tokens   = "required"
    http_endpoint = "enabled"
  }
}

resource "aws_lb" "main" {
  name               = "main-alb"
  internal           = false
  load_balancer_type = "application"
  security_groups    = []
  subnets            = []

  tags = {
    Environment = "production"
    Project     = "ecommerce"
    Owner       = "devops@example.com"
    CostCenter  = "CC-001"
  }
}

# GOOD EXAMPLE: Properly configured S3 bucket
resource "aws_s3_bucket" "assets" {
  bucket = "ecommerce-assets-prod"

  tags = {
    Environment = "production"
    Project     = "ecommerce"
    Owner       = "backend-team@example.com"
    CostCenter  = "CC-001"
  }
}

resource "aws_s3_bucket_public_access_block" "assets" {
  bucket = aws_s3_bucket.assets.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_lifecycle_configuration" "assets" {
  bucket = aws_s3_bucket.assets.id

  rule {
    id     = "transition-old-objects"
    status = "Enabled"

    transition {
      days          = 90
      storage_class = "STANDARD_IA"
    }

    transition {
      days          = 365
      storage_class = "GLACIER"
    }
  }
}
