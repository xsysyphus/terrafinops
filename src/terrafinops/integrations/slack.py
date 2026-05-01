"""Slack notification integration for TerraFinOps Intelligence.

Sends analysis summaries and alerts to Slack via incoming webhooks.
Uses Slack Block Kit for rich formatting.
"""

from __future__ import annotations

import json
import urllib.request
from typing import Any
from urllib.error import HTTPError, URLError

import structlog

logger = structlog.get_logger(__name__)

_EMOJI_RISK = {
    "low": ":white_check_mark:",
    "medium": ":warning:",
    "high": ":x:",
    "critical": ":rotating_light:",
}
_SEVERITY_COLORS = {
    "info": "#36a64f",
    "warning": "#ffa500",
    "critical": "#dc143c",
}


class SlackNotifier:
    """Sends TFI analysis results to Slack via webhook."""

    def __init__(self, webhook_url: str) -> None:
        self._webhook_url = webhook_url
        self.username = "TerraFinOps Intelligence"
        self.icon_emoji = ":money_with_wings:"

    # ------------------------------------------------------------------ #
    # Public API                                                           #
    # ------------------------------------------------------------------ #

    def send_analysis_summary(
        self,
        estimate: Any,
        risk_report: Any,
        recommendations: Any,
    ) -> bool:
        """Send a full analysis summary in Slack Block Kit format.

        Args:
            estimate: CostEstimate with total_monthly_usd.
            risk_report: RiskReport with total_score, findings.
            recommendations: RecommendationReport with total savings.

        Returns:
            True if message sent successfully, False otherwise.
        """
        monthly_cost = getattr(estimate, "total_monthly_usd", 0.0)
        risk_score = getattr(risk_report, "total_score", 0)
        findings = getattr(risk_report, "findings", [])
        savings = getattr(recommendations, "total_estimated_monthly_savings_usd", 0.0)

        risk_emoji = self._risk_emoji(risk_score)

        blocks = [
            {
                "type": "header",
                "text": {
                    "type": "plain_text",
                    "text": "TerraFinOps Intelligence — Analysis Report",
                },
            },
            {
                "type": "section",
                "fields": [
                    {
                        "type": "mrkdwn",
                        "text": f"*Monthly Cost*\n${monthly_cost:,.2f}",
                    },
                    {
                        "type": "mrkdwn",
                        "text": f"*Risk Score*\n{risk_emoji} {risk_score}/100",
                    },
                    {
                        "type": "mrkdwn",
                        "text": f"*Risk Findings*\n{len(findings)}",
                    },
                    {
                        "type": "mrkdwn",
                        "text": f"*Savings Opportunity*\n${savings:,.2f}/month",
                    },
                ],
            },
        ]

        # Top findings
        if findings:
            finding_lines = []
            for f in findings[:5]:
                level = str(getattr(f, "level", "")).upper()
                title = getattr(f, "title", "Unknown issue")
                finding_lines.append(f"• `{level}` {title}")

            blocks.append(
                {
                    "type": "section",
                    "text": {
                        "type": "mrkdwn",
                        "text": "*Top Risk Findings:*\n" + "\n".join(finding_lines),
                    },
                }
            )

        blocks.append({"type": "divider"})

        payload = {
            "username": self.username,
            "icon_emoji": self.icon_emoji,
            "blocks": blocks,
        }
        return self._send(payload)

    def send_alert(
        self,
        title: str,
        message: str,
        severity: str = "warning",
    ) -> bool:
        """Send a simple alert message to Slack.

        Args:
            title: Alert title.
            message: Alert body text.
            severity: "info" | "warning" | "critical".

        Returns:
            True if sent successfully.
        """
        color = _SEVERITY_COLORS.get(severity.lower(), _SEVERITY_COLORS["warning"])
        payload = {
            "username": self.username,
            "icon_emoji": self.icon_emoji,
            "attachments": [
                {
                    "color": color,
                    "title": title,
                    "text": message,
                    "footer": "TerraFinOps Intelligence",
                }
            ],
        }
        return self._send(payload)

    # ------------------------------------------------------------------ #
    # Private helpers                                                     #
    # ------------------------------------------------------------------ #

    def _send(self, payload: dict[str, Any]) -> bool:
        """POST payload to the webhook URL. Returns True on success."""
        body = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            self._webhook_url,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:  # nosec B310  # noqa: S310  # nosemgrep: python.lang.security.audit.dynamic-urllib-use-detected
                success = resp.status == 200
                if success:
                    logger.info("slack_message_sent")
                else:
                    logger.warning("slack_message_failed", status=resp.status)
                return success
        except HTTPError as e:
            logger.warning("slack_http_error", status=e.code, reason=e.reason)
            return False
        except URLError as e:
            logger.warning("slack_url_error", reason=str(e.reason))
            return False
        except Exception as e:
            logger.warning("slack_send_error", error=str(e))
            return False

    def _risk_emoji(self, score: int) -> str:
        if score >= 70:
            return _EMOJI_RISK["critical"]
        elif score >= 50:
            return _EMOJI_RISK["high"]
        elif score >= 30:
            return _EMOJI_RISK["medium"]
        return _EMOJI_RISK["low"]
