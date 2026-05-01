"""AWS integration — live pricing and resource discovery.

Fetches real-time pricing from AWS Pricing API when credentials are available.
Falls back gracefully to hardcoded pricing tables if not.
"""

from __future__ import annotations

import json
from typing import Any

import structlog

logger = structlog.get_logger(__name__)


def get_aws_pricing(
    service: str,
    filters: list[dict[str, str]],
    region: str = "us-east-1",
) -> list[dict[str, Any]]:
    """Fetch pricing from AWS Pricing API.

    The Pricing API is only available in us-east-1 and ap-south-1.
    Requires: pricing:GetProducts IAM permission.
    """
    try:
        import boto3
        from botocore.exceptions import ClientError, NoCredentialsError

        client = boto3.client("pricing", region_name="us-east-1")

        paginator = client.get_paginator("get_products")
        pages = paginator.paginate(
            ServiceCode=service,
            Filters=[{"Type": "TERM_MATCH", **f} for f in filters],
            FormatVersion="aws_bulk_pricing_format",
        )

        results = []
        for page in pages:
            for price_item in page.get("PriceList", []):
                if isinstance(price_item, str):
                    results.append(json.loads(price_item))
                else:
                    results.append(price_item)

        logger.info("aws_pricing_fetched", service=service, count=len(results))
        return results

    except ImportError:
        logger.warning("boto3_not_installed", message="Install boto3 for live pricing")
        return []
    except Exception as e:
        # Credentials not configured or API error — graceful fallback
        logger.debug("aws_pricing_unavailable", reason=str(e))
        return []


def get_ec2_on_demand_price(
    instance_type: str,
    region: str = "us-east-1",
    os: str = "Linux",
) -> float | None:
    """Fetch live on-demand EC2 price for an instance type."""
    region_name = _region_to_pricing_name(region)

    results = get_aws_pricing(
        service="AmazonEC2",
        filters=[
            {"Field": "instanceType", "Value": instance_type},
            {"Field": "operatingSystem", "Value": os},
            {"Field": "location", "Value": region_name},
            {"Field": "preInstalledSw", "Value": "NA"},
            {"Field": "capacitystatus", "Value": "Used"},
            {"Field": "tenancy", "Value": "Shared"},
        ],
        region=region,
    )

    for item in results:
        terms = item.get("terms", {}).get("OnDemand", {})
        for term in terms.values():
            price_dimensions = term.get("priceDimensions", {})
            for dim in price_dimensions.values():
                price_str = dim.get("pricePerUnit", {}).get("USD", "0")
                price = float(price_str)
                if price > 0:
                    return price
    return None


def get_rds_price(
    instance_class: str,
    engine: str = "MySQL",
    multi_az: bool = False,
    region: str = "us-east-1",
) -> float | None:
    """Fetch live RDS on-demand price."""
    region_name = _region_to_pricing_name(region)
    deployment = "Multi-AZ" if multi_az else "Single-AZ"

    results = get_aws_pricing(
        service="AmazonRDS",
        filters=[
            {"Field": "instanceType", "Value": instance_class},
            {"Field": "databaseEngine", "Value": engine},
            {"Field": "location", "Value": region_name},
            {"Field": "deploymentOption", "Value": deployment},
        ],
        region=region,
    )

    for item in results:
        terms = item.get("terms", {}).get("OnDemand", {})
        for term in terms.values():
            for dim in term.get("priceDimensions", {}).values():
                price = float(dim.get("pricePerUnit", {}).get("USD", "0"))
                if price > 0:
                    return price
    return None


def _region_to_pricing_name(region: str) -> str:
    """Convert AWS region code to pricing API location name."""
    mapping = {
        "us-east-1": "US East (N. Virginia)",
        "us-east-2": "US East (Ohio)",
        "us-west-1": "US West (N. California)",
        "us-west-2": "US West (Oregon)",
        "eu-west-1": "Europe (Ireland)",
        "eu-west-2": "Europe (London)",
        "eu-west-3": "Europe (Paris)",
        "eu-central-1": "Europe (Frankfurt)",
        "eu-north-1": "Europe (Stockholm)",
        "ap-southeast-1": "Asia Pacific (Singapore)",
        "ap-southeast-2": "Asia Pacific (Sydney)",
        "ap-northeast-1": "Asia Pacific (Tokyo)",
        "ap-northeast-2": "Asia Pacific (Seoul)",
        "ap-south-1": "Asia Pacific (Mumbai)",
        "sa-east-1": "South America (São Paulo)",
        "ca-central-1": "Canada (Central)",
    }
    return mapping.get(region, "US East (N. Virginia)")


def check_aws_credentials() -> bool:
    """Check if AWS credentials are configured and valid."""
    try:
        import boto3
        from botocore.exceptions import ClientError, NoCredentialsError

        sts = boto3.client("sts")
        sts.get_caller_identity()
        return True
    except Exception:
        return False


def get_account_id() -> str | None:
    """Get the current AWS account ID."""
    try:
        import boto3
        sts = boto3.client("sts")
        return sts.get_caller_identity()["Account"]
    except Exception:
        return None
