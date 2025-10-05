"""
Main scheduler application for running periodic tasks.
"""

import asyncio
import signal
import sys
from pathlib import Path
from typing import Optional
from datetime import datetime, time, timezone

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

# Add src to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

from utilities.config import settings
from utilities.logging import setup_logging, get_logger
from utilities.database import init_database, close_database
from scheduler.change_detector import ChangeMonitor
from scheduler.notifications import EmailNotifier


class SchedulerApp:
    """Main scheduler application."""

    def __init__(self):
        self.logger = get_logger(__name__)
        self.scheduler: Optional[AsyncIOScheduler] = None
        self.change_monitor = ChangeMonitor()
        self.notifier = EmailNotifier()
        self.shutdown_event = asyncio.Event()

    async def setup(self) -> None:
        """Setup the scheduler application."""
        self.logger.info("Setting up scheduler application")

        # Initialize database
        await init_database()

        # Setup scheduler
        self.scheduler = AsyncIOScheduler(timezone=settings.scheduler_timezone)

        # Add jobs
        await self._setup_jobs()

        # Setup signal handlers
        if sys.platform != "win32":
            loop = asyncio.get_running_loop()
            for sig in (signal.SIGTERM, signal.SIGINT):
                loop.add_signal_handler(sig, self.signal_handler)

    def signal_handler(self) -> None:
        """Handle shutdown signals."""
        self.logger.info("Shutdown signal received")
        self.shutdown_event.set()

    async def _setup_jobs(self) -> None:
        """Setup scheduled jobs."""
        # Daily change detection job
        daily_trigger = CronTrigger(
            hour=settings.daily_crawl_hour,
            minute=settings.daily_crawl_minute,
            timezone=settings.scheduler_timezone,
        )

        self.scheduler.add_job(
            self.run_daily_change_detection,
            trigger=daily_trigger,
            id="daily_change_detection",
            name="Daily Change Detection",
            max_instances=1,
            replace_existing=True,
        )

        # Daily report job (30 minutes after change detection)
        report_hour = settings.daily_crawl_hour
        report_minute = settings.daily_crawl_minute + 30
        if report_minute >= 60:
            report_hour = (report_hour + 1) % 24
            report_minute = report_minute - 60

        report_trigger = CronTrigger(
            hour=report_hour, minute=report_minute, timezone=settings.scheduler_timezone
        )

        self.scheduler.add_job(
            self.send_daily_report,
            trigger=report_trigger,
            id="daily_report",
            name="Daily Report",
            max_instances=1,
            replace_existing=True,
        )

        # Health check job (every hour)
        health_trigger = IntervalTrigger(hours=1)

        self.scheduler.add_job(
            self.health_check,
            trigger=health_trigger,
            id="health_check",
            name="Health Check",
            max_instances=1,
            replace_existing=True,
        )

        self.logger.info("Scheduled jobs configured")

    async def run_daily_change_detection(self) -> None:
        """Run daily change detection."""
        job_start = datetime.now(timezone.utc)
        self.logger.info("Starting daily change detection job")

        try:
            # Run change detection
            stats = await self.change_monitor.run_change_detection()

            # Send notification if there are changes
            if stats.get("total_changes", 0) > 0:
                await self.notifier.send_change_notification(stats)

            duration = (datetime.now(timezone.utc) - job_start).total_seconds()
            self.logger.info("Daily change detection completed", duration_seconds=duration, **stats)

        except Exception as e:
            duration = (datetime.now(timezone.utc) - job_start).total_seconds()
            self.logger.error(
                "Daily change detection failed", duration_seconds=duration, error=str(e)
            )

            # Send error alert
            await self.notifier.send_error_alert(
                f"Daily change detection failed: {e}",
                {"job": "daily_change_detection", "duration_seconds": duration},
            )

    async def send_daily_report(self) -> None:
        """Generate and send daily report."""
        job_start = datetime.now(timezone.utc)
        self.logger.info("Starting daily report job")

        try:
            # Generate report
            report = await self.change_monitor.detector.generate_change_report(days=1)

            # Send report
            await self.notifier.send_daily_report(report)

            duration = (datetime.now(timezone.utc) - job_start).total_seconds()
            self.logger.info(
                "Daily report sent",
                duration_seconds=duration,
                total_changes=report.get("total_changes", 0),
            )

        except Exception as e:
            duration = (datetime.now(timezone.utc) - job_start).total_seconds()
            self.logger.error("Daily report failed", duration_seconds=duration, error=str(e))

            # Send error alert
            await self.notifier.send_error_alert(
                f"Daily report failed: {e}", {"job": "daily_report", "duration_seconds": duration}
            )

    async def health_check(self) -> None:
        """Perform system health check."""
        self.logger.debug("Running health check")

        try:
            # Check database connectivity
            from utilities.database import db_manager

            db_healthy = await db_manager.health_check()

            if not db_healthy:
                self.logger.error("Database health check failed")
                await self.notifier.send_error_alert(
                    "Database connectivity issue detected",
                    {"component": "database", "healthy": False},
                )
            else:
                self.logger.debug("Health check passed")

        except Exception as e:
            self.logger.error("Health check failed", error=str(e))
            await self.notifier.send_error_alert(
                f"Health check failed: {e}", {"component": "health_check"}
            )

    async def run_manual_detection(self) -> dict:
        """Run change detection manually (for testing/debugging)."""
        self.logger.info("Running manual change detection")
        try:
            return await self.change_monitor.run_change_detection()
        except Exception as e:
            self.logger.error("Manual change detection failed", error=str(e))
            raise

    async def run(self) -> None:
        """Run the main scheduler application."""
        try:
            await self.setup()

            # Start scheduler
            self.scheduler.start()
            self.logger.info("Scheduler started successfully")

            # Print scheduled jobs
            jobs = self.scheduler.get_jobs()
            for job in jobs:
                self.logger.info(
                    "Scheduled job", job_id=job.id, name=job.name, next_run=str(job.next_run_time)
                )

            # Run initial change detection if this is the first run
            if settings.debug:
                self.logger.info("Running initial change detection in debug mode")
                try:
                    await self.run_manual_detection()
                except Exception as e:
                    self.logger.error("Initial change detection failed", error=str(e))

            # Wait for shutdown
            await self.shutdown_event.wait()

        except KeyboardInterrupt:
            self.logger.info("Scheduler interrupted by user")
        except Exception as e:
            self.logger.error("Scheduler failed", error=str(e))
            sys.exit(1)
        finally:
            # Shutdown scheduler
            if self.scheduler:
                self.scheduler.shutdown(wait=True)
                self.logger.info("Scheduler shut down")

            # Close database
            await close_database()


async def main():
    """Main entry point."""
    # Setup logging
    setup_logging()
    logger = get_logger(__name__)

    logger.info("Starting FilersKeepers Scheduler", version="1.0.0")

    # Create and run app
    app = SchedulerApp()
    await app.run()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nScheduler interrupted by user")
        sys.exit(0)
    except Exception as e:
        print(f"Failed to start scheduler: {e}")
        sys.exit(1)
