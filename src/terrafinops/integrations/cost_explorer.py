"""AWS Cost Explorer integration.

Queries real AWS Cost Explorer API to compare estimated vs actual spend.
Gracefully handles missing boto3 or no AWS credentials.
"""

from __future__ import annotations

import datetime
from dataclasses import dataclass, field
from typing import Any

import structlog

logger = structlog.get_logger(__name__)


@dataclass
class ActualSpend:
    """Actual AWS spend from Cost Explorer."""

    period_start: str
    period_end: str
    total_cost_usd: float
    by_service: dict[str, float] = field(default_factory=dict)
    by_account: dict[str, float] = field(default_factory=dict)  # account_id → cost
    account_names: dict[str, str] = field(default_factory=dict)  # account_id → name
    # account_id → {service → cost}  (populated by get_spend_by_account_and_service)
    by_account_service: dict[str, dict[str, float]] = field(default_factory=dict)

    @classmethod
    def empty(cls, period_start: str = "", period_end: str = "") -> ActualSpend:
        return cls(
            period_start=period_start,
            period_end=period_end,
            total_cost_usd=0.0,
            by_service={},
            by_account={},
            account_names={},
        )


@dataclass
class SpendComparison:
    """Comparison between TFI estimate and actual AWS spend."""

    estimated_monthly_usd: float
    actual_monthly_usd: float
    delta_usd: float
    delta_pct: float
    accuracy_rating: str  # "excellent" | "good" | "fair" | "poor"

    @property
    def overestimated(self) -> bool:
        """True if TFI estimated more than actual spend."""
        return self.delta_usd > 0

    @classmethod
    def from_values(cls, estimated: float, actual: float) -> SpendComparison:
        delta = estimated - actual
        if actual > 0:
            delta_pct = (delta / actual) * 100
        else:
            delta_pct = 0.0

        abs_pct = abs(delta_pct)
        if abs_pct < 5:
            rating = "excellent"
        elif abs_pct < 15:
            rating = "good"
        elif abs_pct < 30:
            rating = "fair"
        else:
            rating = "poor"

        return cls(
            estimated_monthly_usd=estimated,
            actual_monthly_usd=actual,
            delta_usd=delta,
            delta_pct=delta_pct,
            accuracy_rating=rating,
        )


class CostExplorerClient:
    """Queries AWS Cost Explorer for actual cloud spend."""

    def __init__(
        self,
        region: str = "us-east-1",
        aws_access_key_id: str | None = None,
        aws_secret_access_key: str | None = None,
        aws_session_token: str | None = None,
    ) -> None:
        self._region = region
        self._client: Any = None
        self._available = False
        self._explicit_creds = {
            k: v
            for k, v in {
                "aws_access_key_id": aws_access_key_id,
                "aws_secret_access_key": aws_secret_access_key,
                "aws_session_token": aws_session_token,
            }.items()
            if v
        }

        try:
            import boto3  # noqa: F401

            self._available = True
        except ImportError:
            logger.warning(
                "boto3_not_available",
                message="Install boto3 for Cost Explorer integration",
            )

    def _get_client(self) -> Any:
        """Lazily initialize boto3 Cost Explorer client."""
        if self._client is None:
            import boto3

            self._client = boto3.client(
                "ce",
                region_name="us-east-1",
                **self._explicit_creds,
            )
        return self._client

    def _get_boto3_client(self, service: str) -> Any:
        """Create a boto3 client for any service using the same credentials."""
        import boto3

        return boto3.client(service, region_name=self._region, **self._explicit_creds)

    def _fetch_account_names(self) -> dict[str, str]:
        """Try to fetch account names from AWS Organizations (management account only).

        Returns empty dict if not in management account or no permissions.
        """
        try:
            org = self._get_boto3_client("organizations")
            names: dict[str, str] = {}
            paginator = org.get_paginator("list_accounts")
            for page in paginator.paginate():
                for account in page.get("Accounts", []):
                    names[account["Id"]] = account["Name"]
            return names
        except Exception:
            return {}

    def _last_month_period(self) -> tuple[str, str]:
        today = datetime.date.today()
        first_of_month = today.replace(day=1)
        last_month_end = first_of_month - datetime.timedelta(days=1)
        last_month_start = last_month_end.replace(day=1)
        return last_month_start.isoformat(), last_month_end.isoformat()

    def get_last_month_spend(self) -> ActualSpend:
        """Query AWS Cost Explorer for last month's spend, grouped by service.

        Returns an empty ActualSpend if boto3 is unavailable or credentials
        are not configured.
        """
        if not self._available:
            return ActualSpend.empty()

        period_start, period_end = self._last_month_period()

        try:
            client = self._get_client()
            response = client.get_cost_and_usage(
                TimePeriod={"Start": period_start, "End": period_end},
                Granularity="MONTHLY",
                Metrics=["UnblendedCost"],
                GroupBy=[{"Type": "DIMENSION", "Key": "SERVICE"}],
            )

            total = 0.0
            by_service: dict[str, float] = {}
            for result in response.get("ResultsByTime", []):
                for group in result.get("Groups", []):
                    service = group["Keys"][0]
                    amount = float(group["Metrics"]["UnblendedCost"]["Amount"])
                    by_service[service] = round(amount, 2)
                    total += amount

            logger.info(
                "cost_explorer_query_success",
                period_start=period_start,
                period_end=period_end,
                total_usd=round(total, 2),
                services=len(by_service),
            )

            return ActualSpend(
                period_start=period_start,
                period_end=period_end,
                total_cost_usd=round(total, 2),
                by_service=by_service,
            )

        except Exception as e:
            logger.warning(
                "cost_explorer_query_failed", error=str(e), error_type=type(e).__name__
            )
            return ActualSpend.empty(period_start, period_end)

    def get_spend_by_account(self) -> ActualSpend:
        """Query Cost Explorer grouped by LINKED_ACCOUNT (management account only).

        Returns spend per AWS account for the last month, with account names
        fetched from AWS Organizations when possible.
        """
        if not self._available:
            return ActualSpend.empty()

        period_start, period_end = self._last_month_period()

        try:
            client = self._get_client()
            response = client.get_cost_and_usage(
                TimePeriod={"Start": period_start, "End": period_end},
                Granularity="MONTHLY",
                Metrics=["UnblendedCost"],
                GroupBy=[{"Type": "DIMENSION", "Key": "LINKED_ACCOUNT"}],
            )

            total = 0.0
            by_account: dict[str, float] = {}
            for result in response.get("ResultsByTime", []):
                for group in result.get("Groups", []):
                    account_id = group["Keys"][0]
                    amount = float(group["Metrics"]["UnblendedCost"]["Amount"])
                    by_account[account_id] = round(amount, 2)
                    total += amount

            account_names = self._fetch_account_names()

            logger.info(
                "cost_explorer_by_account_success",
                period_start=period_start,
                period_end=period_end,
                total_usd=round(total, 2),
                accounts=len(by_account),
            )

            return ActualSpend(
                period_start=period_start,
                period_end=period_end,
                total_cost_usd=round(total, 2),
                by_account=by_account,
                account_names=account_names,
            )

        except Exception as e:
            logger.warning(
                "cost_explorer_by_account_failed",
                error=str(e),
                error_type=type(e).__name__,
            )
            return ActualSpend.empty(period_start, period_end)

    def get_spend_by_account_and_service(self) -> ActualSpend:
        """Query Cost Explorer grouped by LINKED_ACCOUNT + SERVICE simultaneously.

        Uses two GroupBy dimensions in a single API call to get per-account
        service cost breakdown. Falls back gracefully when permissions are missing.
        """
        if not self._available:
            return ActualSpend.empty()

        period_start, period_end = self._last_month_period()

        try:
            client = self._get_client()
            response = client.get_cost_and_usage(
                TimePeriod={"Start": period_start, "End": period_end},
                Granularity="MONTHLY",
                Metrics=["UnblendedCost"],
                GroupBy=[
                    {"Type": "DIMENSION", "Key": "LINKED_ACCOUNT"},
                    {"Type": "DIMENSION", "Key": "SERVICE"},
                ],
            )

            total = 0.0
            by_account: dict[str, float] = {}
            by_account_service: dict[str, dict[str, float]] = {}

            for result in response.get("ResultsByTime", []):
                for group in result.get("Groups", []):
                    account_id, service = group["Keys"][0], group["Keys"][1]
                    amount = float(group["Metrics"]["UnblendedCost"]["Amount"])
                    if amount < 0.005:
                        continue  # skip sub-cent noise
                    by_account[account_id] = round(
                        by_account.get(account_id, 0.0) + amount, 2
                    )
                    if account_id not in by_account_service:
                        by_account_service[account_id] = {}
                    svc_map = by_account_service[account_id]
                    svc_map[service] = round(svc_map.get(service, 0.0) + amount, 2)
                    total += amount

            account_names = self._fetch_account_names()

            logger.info(
                "cost_explorer_by_account_service_success",
                period_start=period_start,
                period_end=period_end,
                total_usd=round(total, 2),
                accounts=len(by_account),
            )

            return ActualSpend(
                period_start=period_start,
                period_end=period_end,
                total_cost_usd=round(total, 2),
                by_account=by_account,
                account_names=account_names,
                by_account_service=by_account_service,
            )

        except Exception as e:
            logger.warning(
                "cost_explorer_by_account_service_failed",
                error=str(e),
                error_type=type(e).__name__,
            )
            # Fall back to per-account only (without service breakdown)
            return self.get_spend_by_account()

    def compare_with_estimate(
        self,
        estimate: Any,
        actual: ActualSpend | None = None,
    ) -> SpendComparison:
        """Compare TFI cost estimate with actual AWS spend.

        Args:
            estimate: CostEstimate object with total_monthly_usd attribute.
            actual: Pre-fetched ActualSpend. If None, fetches last month.

        Returns:
            SpendComparison with accuracy rating.
        """
        if actual is None:
            actual = self.get_last_month_spend()

        estimated_usd = getattr(estimate, "total_monthly_usd", 0.0)
        comparison = SpendComparison.from_values(
            estimated=estimated_usd,
            actual=actual.total_cost_usd,
        )

        logger.info(
            "spend_comparison",
            estimated_usd=round(estimated_usd, 2),
            actual_usd=round(actual.total_cost_usd, 2),
            delta_usd=round(comparison.delta_usd, 2),
            delta_pct=round(comparison.delta_pct, 1),
            accuracy=comparison.accuracy_rating,
        )
        return comparison
