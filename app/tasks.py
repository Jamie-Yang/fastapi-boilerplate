from app.core.resources import Resources
from app.core.scheduler import TaskScheduler


def register_tasks(scheduler: TaskScheduler, resources: Resources) -> None:
    """在这里显式注册各业务模块的异步任务，按需绑定共享资源。"""
    # 任务应在 finally 中清理资源，并让 CancelledError 继续向外传播。
    # 例如 scheduler.add_job("orders.sync", sync_orders, interval_seconds=300, timeout_seconds=60)
    # 或者 scheduler.add_job("orders.report", daily_report, cron="0 9 * * mon-fri")
