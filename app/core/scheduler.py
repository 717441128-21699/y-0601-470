from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from datetime import datetime, timedelta
from sqlalchemy.orm import Session
import logging

from app.core.config import settings
from app.core.database import SessionLocal

logger = logging.getLogger(__name__)


class SchedulerManager:
    def __init__(self):
        self.scheduler = BackgroundScheduler(timezone="Asia/Shanghai")
        self._is_running = False

    def start(self):
        if not self._is_running:
            self._register_jobs()
            self.scheduler.start()
            self._is_running = True
            logger.info("调度器已启动")

    def stop(self):
        if self._is_running:
            self.scheduler.shutdown()
            self._is_running = False
            logger.info("调度器已停止")

    def _register_jobs(self):
        self.scheduler.add_job(
            self._generate_daily_report_job,
            CronTrigger(hour=2, minute=0, second=0),
            id="daily_report_generation",
            name="每日运营报表生成",
            replace_existing=True,
        )

        self.scheduler.add_job(
            self._check_rotation_suggestions_job,
            CronTrigger(hour=3, minute=0, second=0),
            id="rotation_suggestions_check",
            name="轮换计划建议检查",
            replace_existing=True,
        )

        self.scheduler.add_job(
            self._check_approval_timeout_job,
            IntervalTrigger(hours=1),
            id="approval_timeout_check",
            name="审批超时催办检查",
            replace_existing=True,
        )

        self.scheduler.add_job(
            self._check_stock_safety_job,
            IntervalTrigger(hours=4),
            id="stock_safety_check",
            name="库存安全线检查",
            replace_existing=True,
        )

        self.scheduler.add_job(
            self._check_workorder_timeout_job,
            IntervalTrigger(minutes=30),
            id="workorder_timeout_check",
            name="工单超时检查",
            replace_existing=True,
        )

        self.scheduler.add_job(
            self._check_stubborn_issues_job,
            CronTrigger(hour=4, minute=0, second=0),
            id="stubborn_issues_check",
            name="顽固隐患检查",
            replace_existing=True,
        )

    def _generate_daily_report_job(self):
        logger.info("开始生成每日运营报表...")
        db: Session = SessionLocal()
        try:
            from app.services.report_service import ReportService
            report_service = ReportService(db)
            yesterday = datetime.now() - timedelta(days=1)
            report_service.generate_daily_report(yesterday.date())
            logger.info("每日运营报表生成完成")
        except Exception as e:
            logger.error(f"生成每日报表失败: {e}")
        finally:
            db.close()

    def _check_rotation_suggestions_job(self):
        logger.info("开始检查轮换计划建议...")
        db: Session = SessionLocal()
        try:
            from app.services.rotation_service import RotationService
            rotation_service = RotationService(db)
            rotation_service.generate_rotation_suggestions()
            logger.info("轮换计划建议检查完成")
        except Exception as e:
            logger.error(f"轮换计划建议检查失败: {e}")
        finally:
            db.close()

    def _check_approval_timeout_job(self):
        logger.info("开始检查审批超时...")
        db: Session = SessionLocal()
        try:
            from app.services.rotation_service import RotationService
            rotation_service = RotationService(db)
            rotation_service.check_approval_timeout(settings.APPROVAL_TIMEOUT_HOURS)
            logger.info("审批超时检查完成")
        except Exception as e:
            logger.error(f"审批超时检查失败: {e}")
        finally:
            db.close()

    def _check_stock_safety_job(self):
        logger.info("开始检查库存安全线...")
        db: Session = SessionLocal()
        try:
            from app.services.inventory_service import InventoryService
            inventory_service = InventoryService(db)
            inventory_service.check_safety_stock()
            logger.info("库存安全线检查完成")
        except Exception as e:
            logger.error(f"库存安全线检查失败: {e}")
        finally:
            db.close()

    def _check_workorder_timeout_job(self):
        logger.info("开始检查工单超时...")
        db: Session = SessionLocal()
        try:
            from app.services.workorder_service import WorkorderService
            workorder_service = WorkorderService(db)
            workorder_service.check_response_timeout(settings.WORKORDER_RESPONSE_HOURS)
            logger.info("工单超时检查完成")
        except Exception as e:
            logger.error(f"工单超时检查失败: {e}")
        finally:
            db.close()

    def _check_stubborn_issues_job(self):
        logger.info("开始检查顽固隐患...")
        db: Session = SessionLocal()
        try:
            from app.services.workorder_service import WorkorderService
            workorder_service = WorkorderService(db)
            workorder_service.check_stubborn_issues(settings.STUBBORN_ISSUE_DAYS)
            logger.info("顽固隐患检查完成")
        except Exception as e:
            logger.error(f"顽固隐患检查失败: {e}")
        finally:
            db.close()


scheduler_manager = SchedulerManager()
