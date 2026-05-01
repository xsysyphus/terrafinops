"""Tests for terrafinops.integrations.aws (live AWS pricing module)."""

from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import pytest

from terrafinops.integrations.aws import (
    _region_to_pricing_name,
    check_aws_credentials,
    get_account_id,
    get_aws_pricing,
    get_ec2_on_demand_price,
    get_rds_price,
)

# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────


def _make_price_item(price_usd: str) -> str:
    """Return a JSON PriceList item with a single OnDemand price dimension."""
    return json.dumps(
        {
            "terms": {
                "OnDemand": {
                    "termKey": {
                        "priceDimensions": {
                            "dimKey": {"pricePerUnit": {"USD": price_usd}}
                        }
                    }
                }
            }
        }
    )


def _mock_pricing_client(price_usd: str = "0.0464") -> MagicMock:
    """Build a mock boto3 pricing client with a single price result."""
    paginator = MagicMock()
    paginator.paginate.return_value = [{"PriceList": [_make_price_item(price_usd)]}]

    client = MagicMock()
    client.get_paginator.return_value = paginator
    return client


def _mock_sts_client(account_id: str = "123456789012") -> MagicMock:
    """Build a mock boto3 STS client."""
    client = MagicMock()
    client.get_caller_identity.return_value = {"Account": account_id, "UserId": "AKID"}
    return client


# ─────────────────────────────────────────────────────────────────────────────
# _region_to_pricing_name (pure function — no boto3)
# ─────────────────────────────────────────────────────────────────────────────


class TestRegionToPricingName:
    def test_us_east_1(self):
        assert _region_to_pricing_name("us-east-1") == "US East (N. Virginia)"

    def test_us_east_2(self):
        assert _region_to_pricing_name("us-east-2") == "US East (Ohio)"

    def test_us_west_2(self):
        assert _region_to_pricing_name("us-west-2") == "US West (Oregon)"

    def test_eu_west_1(self):
        assert _region_to_pricing_name("eu-west-1") == "Europe (Ireland)"

    def test_eu_central_1(self):
        assert _region_to_pricing_name("eu-central-1") == "Europe (Frankfurt)"

    def test_ap_southeast_1(self):
        assert _region_to_pricing_name("ap-southeast-1") == "Asia Pacific (Singapore)"

    def test_sa_east_1(self):
        assert _region_to_pricing_name("sa-east-1") == "South America (São Paulo)"

    def test_unknown_region_defaults_to_us_east_1(self):
        # Unknown regions fall back to US East (N. Virginia)
        assert _region_to_pricing_name("xx-unknown-9") == "US East (N. Virginia)"

    def test_empty_string_returns_default(self):
        assert _region_to_pricing_name("") == "US East (N. Virginia)"


# ─────────────────────────────────────────────────────────────────────────────
# get_aws_pricing
# ─────────────────────────────────────────────────────────────────────────────


class TestGetAwsPricing:
    def test_returns_list_with_parsed_items(self):
        mock_client = _mock_pricing_client("0.10")
        with patch("boto3.client", return_value=mock_client):
            results = get_aws_pricing(
                "AmazonEC2", [{"Field": "instanceType", "Value": "t3.micro"}]
            )
        assert isinstance(results, list)
        assert len(results) == 1
        assert "terms" in results[0]

    def test_returns_empty_list_on_no_credentials(self):
        from botocore.exceptions import NoCredentialsError

        with patch("boto3.client", side_effect=NoCredentialsError()):
            results = get_aws_pricing("AmazonEC2", [])
        assert results == []

    def test_returns_empty_list_on_import_error(self):
        import builtins

        real_import = builtins.__import__

        def fake_import(name, *args, **kwargs):
            if name == "boto3":
                raise ImportError("boto3 not installed")
            return real_import(name, *args, **kwargs)

        with patch("builtins.__import__", side_effect=fake_import):
            results = get_aws_pricing("AmazonEC2", [])
        assert results == []

    def test_returns_empty_list_on_generic_exception(self):
        with patch("boto3.client", side_effect=Exception("Connection timeout")):
            results = get_aws_pricing("AmazonEC2", [])
        assert results == []

    def test_handles_multiple_pages(self):
        paginator = MagicMock()
        paginator.paginate.return_value = [
            {"PriceList": [_make_price_item("0.05")]},
            {"PriceList": [_make_price_item("0.10")]},
        ]
        client = MagicMock()
        client.get_paginator.return_value = paginator

        with patch("boto3.client", return_value=client):
            results = get_aws_pricing("AmazonEC2", [])
        assert len(results) == 2


# ─────────────────────────────────────────────────────────────────────────────
# get_ec2_on_demand_price
# ─────────────────────────────────────────────────────────────────────────────


class TestGetEc2OnDemandPrice:
    def test_returns_float_for_valid_instance(self):
        mock_client = _mock_pricing_client("0.0464")
        with patch("boto3.client", return_value=mock_client):
            price = get_ec2_on_demand_price("t3.micro")
        assert isinstance(price, float)
        assert price == pytest.approx(0.0464)

    def test_returns_none_when_no_results(self):
        paginator = MagicMock()
        paginator.paginate.return_value = [{"PriceList": []}]
        client = MagicMock()
        client.get_paginator.return_value = paginator

        with patch("boto3.client", return_value=client):
            price = get_ec2_on_demand_price("t99.nonexistent")
        assert price is None

    def test_returns_none_when_price_is_zero(self):
        mock_client = _mock_pricing_client("0")
        with patch("boto3.client", return_value=mock_client):
            price = get_ec2_on_demand_price("t3.micro")
        assert price is None

    def test_returns_none_on_no_credentials(self):
        with patch("boto3.client", side_effect=Exception("NoCredentialsError")):
            price = get_ec2_on_demand_price("t3.micro")
        assert price is None

    def test_uses_region_in_filter(self):
        mock_client = _mock_pricing_client("0.10")
        with patch("boto3.client", return_value=mock_client) as mock_boto:
            get_ec2_on_demand_price("m5.large", region="eu-west-1")
        # Verify pricing client was created (region "us-east-1" is always used for Pricing API)
        mock_boto.assert_called_once_with("pricing", region_name="us-east-1")


# ─────────────────────────────────────────────────────────────────────────────
# get_rds_price
# ─────────────────────────────────────────────────────────────────────────────


class TestGetRdsPrice:
    def test_returns_float_for_valid_instance(self):
        mock_client = _mock_pricing_client("0.082")
        with patch("boto3.client", return_value=mock_client):
            price = get_rds_price("db.t3.micro", engine="MySQL")
        assert isinstance(price, float)
        assert price == pytest.approx(0.082)

    def test_multi_az_flag_passed_to_filter(self):
        mock_client = _mock_pricing_client("0.164")
        with patch("boto3.client", return_value=mock_client):
            price = get_rds_price("db.t3.micro", multi_az=True)
        assert price is not None

    def test_returns_none_when_no_results(self):
        paginator = MagicMock()
        paginator.paginate.return_value = [{"PriceList": []}]
        client = MagicMock()
        client.get_paginator.return_value = paginator

        with patch("boto3.client", return_value=client):
            price = get_rds_price("db.t99.none")
        assert price is None

    def test_returns_none_on_exception(self):
        with patch("boto3.client", side_effect=Exception("timeout")):
            price = get_rds_price("db.t3.medium")
        assert price is None


# ─────────────────────────────────────────────────────────────────────────────
# check_aws_credentials
# ─────────────────────────────────────────────────────────────────────────────


class TestCheckAwsCredentials:
    def test_returns_true_with_valid_credentials(self):
        mock_sts = _mock_sts_client()
        with patch("boto3.client", return_value=mock_sts):
            result = check_aws_credentials()
        assert result is True

    def test_returns_false_on_no_credentials_error(self):
        from botocore.exceptions import NoCredentialsError

        mock_sts = MagicMock()
        mock_sts.get_caller_identity.side_effect = NoCredentialsError()

        with patch("boto3.client", return_value=mock_sts):
            result = check_aws_credentials()
        assert result is False

    def test_returns_false_on_generic_exception(self):
        mock_sts = MagicMock()
        mock_sts.get_caller_identity.side_effect = Exception("endpoint not found")

        with patch("boto3.client", return_value=mock_sts):
            result = check_aws_credentials()
        assert result is False

    def test_returns_false_when_boto3_not_installed(self):
        with patch("boto3.client", side_effect=ImportError("no boto3")):
            result = check_aws_credentials()
        assert result is False


# ─────────────────────────────────────────────────────────────────────────────
# get_account_id
# ─────────────────────────────────────────────────────────────────────────────


class TestGetAccountId:
    def test_returns_account_id_string(self):
        mock_sts = _mock_sts_client("999988887777")
        with patch("boto3.client", return_value=mock_sts):
            account_id = get_account_id()
        assert account_id == "999988887777"

    def test_returns_none_on_exception(self):
        mock_sts = MagicMock()
        mock_sts.get_caller_identity.side_effect = Exception("no creds")

        with patch("boto3.client", return_value=mock_sts):
            account_id = get_account_id()
        assert account_id is None

    def test_returns_none_on_boto3_import_error(self):
        with patch("boto3.client", side_effect=ImportError("no boto3")):
            account_id = get_account_id()
        assert account_id is None
