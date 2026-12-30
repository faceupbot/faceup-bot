import logging
from datetime import timedelta

from telegram.ext import ContextTypes

import schedule
from config import REMINDER_HOURS, SERVICES
from database import get_due_reminders, mark_reminded
from handlers.handlers.common import h

logger = logging.getLogger(__name__)


async def send_reminders(context: ContextTypes.DEFAULT_TYPE):
    """Раз на кілька хвилин: нагадує клієнтам про підтверджені сеанси."""
    current = schedule.now()
    due = get_due_reminders(schedule.to_iso(current + timedelta(hours=REMINDER_HOURS)), schedule.to_iso(current))
    for b in due:
        service = SERVICES.get(b["visit_type"], {})
        start = schedule.parse_iso(b["start_at"])
        try:
            await context.bot.send_message(
                chat_id=b["user_id"],
                text=(f"🔔 <b>Нагадування</b>\n\nЧекаємо на вас {h(schedule.human(start))}\n"
                      f"📋 {h(service.get('name', ''))} ({service.get('duration', '')} хв)\n\n"
                      f"Якщо плани змінились, скасуйте запис у меню «Мої записи» 🙏"),
                parse_mode="HTML",
            )
        except Exception:
            logger.exception("Не вдалося надіслати нагадування для запису #%s", b["id"])
        mark_reminded(b["id"])
