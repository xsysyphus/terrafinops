# Sample Terraform fixture for testing
# Represents a typical web application infrastructure

terraform {
  required_version = ">= 1.5.0"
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

variable "environment" {
  description = "Deployment environment"
  default     = "staging"
}

variable "instance_type" {
  description = "EC2 instance type"
  default     = "t3.medium"
}

locals {
  common_tags = {
    Environment = var.environment
    Project     = "terrafinops-sample"
    Owner       = "devops@example.com"
    ManagedBy   = "terraform"
  }
}

# VPC
resource "aws_vpc" "main" {
  cidr_block = "10.0.0.0/16"

  tags = merge(local.common_tags, {
    Name = "main-vpc"
  })
}

# EC2 Instance
resource "aws_instance" "web" {
  ami           = "ami-0c02fb55956c7d316"
  instance_type = var.instance_type
  monitoring    = true

  root_block_device {
    volume_type = "gp3"
    volume_size = 30
  }

  tags = merge(local.common_tags, {
    Name = "web-server"
  })
}

# ALB
resource "aws_lb" "main" {
  name               = "main-alb"
  internal           = false
  load_balancer_type = "application"

  tags = local.common_tags
}

# RDS
resource "aws_db_instance" "primary" {
  identifier        = "primary-db"
  instance_class    = "db.t3.medium"
  engine            = "postgres"
  engine_version    = "15.3"
  allocated_storage = 50
  storage_type      = "gp3"

  multi_az               = false
  storage_encrypted      = true
  deletion_protection    = false
  backup_retention_period = 7
  publicly_accessible    = false

  tags = local.common_tags
}

# S3 Bucket
resource "aws_s3_bucket" "assets" {
  bucket = "my-assets-${var.environment}"

  tags = local.common_tags
}

# S3 Versioning
resource "aws_s3_bucket_versioning" "assets" {
  bucket = aws_s3_bucket.assets.id

  versioning_configuration {
    status = "Enabled"
  }
}

# Lambda
resource "aws_lambda_function" "processor" {
  function_name = "data-processor-${var.environment}"
  runtime       = "python3.12"
  handler       = "main.handler"
  memory_size   = 256
  timeout       = 30
  filename      = "function.zip"

  environment {
    variables = {
      ENVIRONMENT = var.environment
    }
  }

  tags = local.common_tags
}

# NAT Gateway
resource "aws_nat_gateway" "main" {
  connectivity_type = "public"
  subnet_id         = "subnet-12345678"
  allocation_id     = "eipalloc-12345678"

  tags = local.common_tags
}
