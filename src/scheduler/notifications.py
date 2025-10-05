"""
Email notification system for sending alerts about changes.
"""

import smtplib
import json
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.base import MIMEBase
from email import encoders
from typing import Dict, Any, Optional, List
from datetime import datetime

from src.utilities.config import settings
from src.utilities.logging import LoggerMixin


class EmailNotifier(LoggerMixin):
    """Handles email notifications for changes and alerts."""

    def __init__(self):
        self.smtp_host = settings.smtp_host
        self.smtp_port = settings.smtp_port
        self.smtp_user = settings.smtp_user
        self.smtp_password = settings.smtp_password
        self.notification_email = settings.notification_email
        self.enabled = all(
            [self.smtp_host, self.smtp_user, self.smtp_password, self.notification_email]
        )

    def _create_connection(self) -> Optional[smtplib.SMTP]:
        """Create SMTP connection."""
        if not self.enabled:
            self.log_warning("Email notifications not configured")
            return None

        try:
            server = smtplib.SMTP(self.smtp_host, self.smtp_port)
            server.starttls()
            server.login(self.smtp_user, self.smtp_password)
            return server
        except Exception as e:
            self.log_error("Failed to connect to SMTP server", error=str(e))
            return None

    def _format_change_summary(self, stats: Dict[str, Any]) -> str:
        """Format change statistics into a readable summary."""
        summary = []
        summary.append("📊 Change Detection Summary")
        summary.append("=" * 40)
        summary.append("")

        if "new_books" in stats:
            summary.append(f"📚 New books found: {stats['new_books']}")

        if "updated_books" in stats:
            summary.append(f"📝 Books updated: {stats['updated_books']}")

        if "removed_books" in stats:
            summary.append(f"🗑️ Books removed: {stats['removed_books']}")

        if "total_changes" in stats:
            summary.append(f"🔄 Total changes: {stats['total_changes']}")

        summary.append("")

        if "changes_by_type" in stats and stats["changes_by_type"]:
            summary.append("📋 Changes by type:")
            for change_type, count in stats["changes_by_type"].items():
                summary.append(f"  • {change_type}: {count}")
            summary.append("")

        if "database_stats" in stats:
            db_stats = stats["database_stats"]
            summary.append("💾 Database operations:")
            summary.append(f"  • Created: {db_stats.get('created', 0)}")
            summary.append(f"  • Updated: {db_stats.get('updated', 0)}")
            summary.append(f"  • Errors: {db_stats.get('errors', 0)}")
            summary.append("")

        summary.append(
            f"⏰ Report generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')} UTC"
        )

        return "\n".join(summary)

    def _format_daily_report(self, report: Dict[str, Any]) -> str:
        """Format daily report into readable format."""
        content = []
        content.append("📊 Daily Change Report")
        content.append("=" * 40)
        content.append("")

        content.append(f"📅 Period: Last {report.get('period_days', 1)} day(s)")
        content.append(f"🔄 Total changes: {report.get('total_changes', 0)}")
        content.append(f"📚 Books affected: {report.get('books_affected', 0)}")
        content.append("")

        if "changes_by_type" in report and report["changes_by_type"]:
            content.append("📋 Changes by type:")
            for change_type, count in report["changes_by_type"].items():
                content.append(f"  • {change_type}: {count}")
            content.append("")

        if "recent_changes" in report and report["recent_changes"]:
            content.append("🕒 Recent changes (last 10):")
            for change in report["recent_changes"][:10]:
                timestamp = change.get("timestamp", "")[:19]  # Remove microseconds
                content.append(f"  • {timestamp}: {change.get('description', 'N/A')}")
            content.append("")

        content.append(f"⏰ Report generated: {report.get('report_generated', 'N/A')}")

        return "\n".join(content)

    async def send_change_notification(self, stats: Dict[str, Any]) -> bool:
        """Send email notification about detected changes."""
        if not self.enabled:
            self.log_info("Email notifications disabled")
            return False

        try:
            # Check if there are significant changes to report
            total_changes = stats.get("total_changes", 0)
            if total_changes == 0:
                self.log_info("No changes to report, skipping email")
                return True

            # Create email
            msg = MIMEMultipart()
            msg["From"] = self.smtp_user
            msg["To"] = self.notification_email
            msg["Subject"] = f"FilersKeepers: {total_changes} changes detected"

            # Create email body
            body = self._format_change_summary(stats)
            msg.attach(MIMEText(body, "plain"))

            # Attach detailed JSON report
            json_report = json.dumps(stats, indent=2, default=str)
            attachment = MIMEBase("application", "json")
            attachment.set_payload(json_report.encode())
            encoders.encode_base64(attachment)
            attachment.add_header(
                "Content-Disposition",
                f'attachment; filename="change_report_{datetime.utcnow().strftime("%Y%m%d_%H%M%S")}.json"',
            )
            msg.attach(attachment)

            # Send email
            server = self._create_connection()
            if server:
                server.send_message(msg)
                server.quit()
                self.log_info(
                    "Change notification email sent",
                    recipient=self.notification_email,
                    changes=total_changes,
                )
                return True

            return False

        except Exception as e:
            self.log_error("Failed to send change notification", error=str(e))
            return False

    async def send_daily_report(self, report: Dict[str, Any]) -> bool:
        """Send daily report email."""
        if not self.enabled:
            self.log_info("Email notifications disabled")
            return False

        try:
            # Create email
            msg = MIMEMultipart()
            msg["From"] = self.smtp_user
            msg["To"] = self.notification_email

            total_changes = report.get("total_changes", 0)
            msg["Subject"] = f"FilersKeepers Daily Report: {total_changes} changes"

            # Create email body
            body = self._format_daily_report(report)
            msg.attach(MIMEText(body, "plain"))

            # Attach detailed JSON report
            json_report = json.dumps(report, indent=2, default=str)
            attachment = MIMEBase("application", "json")
            attachment.set_payload(json_report.encode())
            encoders.encode_base64(attachment)
            attachment.add_header(
                "Content-Disposition",
                f'attachment; filename="daily_report_{datetime.utcnow().strftime("%Y%m%d")}.json"',
            )
            msg.attach(attachment)

            # Send email
            server = self._create_connection()
            if server:
                server.send_message(msg)
                server.quit()
                self.log_info(
                    "Daily report email sent",
                    recipient=self.notification_email,
                    changes=total_changes,
                )
                return True

            return False

        except Exception as e:
            self.log_error("Failed to send daily report", error=str(e))
            return False

    async def send_error_alert(self, error_message: str, context: Dict[str, Any] = None) -> bool:
        """Send error alert email."""
        if not self.enabled:
            self.log_info("Email notifications disabled")
            return False

        try:
            # Create email
            msg = MIMEText(
                f"""
🚨 FilersKeepers Error Alert

An error occurred in the FilersKeepers system:

Error: {error_message}

Context: {json.dumps(context or {}, indent=2, default=str)}

Time: {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')} UTC

Please check the system logs for more details.
            """.strip()
            )

            msg["From"] = self.smtp_user
            msg["To"] = self.notification_email
            msg["Subject"] = "🚨 FilersKeepers Error Alert"

            # Send email
            server = self._create_connection()
            if server:
                server.send_message(msg)
                server.quit()
                self.log_info("Error alert email sent", recipient=self.notification_email)
                return True

            return False

        except Exception as e:
            self.log_error("Failed to send error alert", error=str(e))
            return False
