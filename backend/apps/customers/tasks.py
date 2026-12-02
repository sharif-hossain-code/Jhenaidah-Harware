from celery import shared_task

from . import services


@shared_task(name="customers.send_overdue_reminders")
def send_overdue_reminders() -> int:
    return services.send_overdue_reminders()
