import logging
import warnings

from telegram import Update
from telegram.warnings import PTBUserWarning
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ConversationHandler,
    MessageHandler,
    TypeHandler,
    filters,
)

from config import ADMIN_ID, BOT_TOKEN
from database import init_db
from handlers.handlers.admin import admin_confirm_handler, admin_decline_handler
from handlers.handlers.booking import (
    CHOOSE_DAY,
    CHOOSE_TIME,
    CONFIRM,
    VISIT_TYPE,
    booking_handler,
    confirm_booking_handler,
    day_handler,
    stale_confirm_handler,
    time_handler,
    visit_type_handler,
)
from handlers.handlers.reminders import send_reminders
from handlers.handlers.faq import faq_answer_handler, faq_handler
from handlers.handlers.my_bookings import cancel_booking_handler, my_bookings_handler
from handlers.handlers.start import start_handler

logging.basicConfig(format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)  # щоб токен не потрапляв у журнал
logger = logging.getLogger(__name__)
# Попередження про per_message очікуване: меню з кнопками веде одну розмову на користувача.
warnings.filterwarnings("ignore", message=".*per_message=False.*", category=PTBUserWarning)


async def log_update(update: Update, context):
    """Пише в журнал кожне вхідне оновлення (без тексту), щоб було видно, що бот їх отримує."""
    kind = next((k for k in ("message", "callback_query", "my_chat_member") if getattr(update, k, None)), "other")
    user = update.effective_user
    logger.info("Отримано оновлення %s: %s від Telegram ID %s", update.update_id, kind, user.id if user else "-")


async def error_handler(update: object, context):
    logger.error("Помилка під час обробки оновлення", exc_info=context.error)


def build_application() -> Application:
    app = Application.builder().token(BOT_TOKEN).build()

    menu_handlers = [
        CommandHandler("start", start_handler),
        CallbackQueryHandler(start_handler, pattern="^(start|main_menu)$"),
        CallbackQueryHandler(my_bookings_handler, pattern="^my_bookings$"),
        CallbackQueryHandler(faq_handler, pattern="^faq$"),
    ]

    booking_conv = ConversationHandler(
        entry_points=[CallbackQueryHandler(booking_handler, pattern="^book$")],
        states={
            VISIT_TYPE: [CallbackQueryHandler(visit_type_handler, pattern="^visit_")],
            CHOOSE_DAY: [CallbackQueryHandler(day_handler, pattern="^(day_|back_days$)")],
            CHOOSE_TIME: [
                CallbackQueryHandler(time_handler, pattern="^slot_"),
                CallbackQueryHandler(day_handler, pattern="^back_days$"),
            ],
            CONFIRM: [
                CallbackQueryHandler(confirm_booking_handler, pattern="^confirm_booking$"),
                CallbackQueryHandler(day_handler, pattern="^back_days$"),
            ],
        },
        # Будь-яка кнопка меню чи /start завершує запис, щоб він не «застрягав».
        fallbacks=menu_handlers,
        allow_reentry=True,
    )

    app.add_handler(TypeHandler(Update, log_update), group=-1)
    app.add_handler(booking_conv)
    for handler in menu_handlers:
        app.add_handler(handler)
    app.add_handler(CallbackQueryHandler(stale_confirm_handler, pattern="^confirm_booking$"))
    app.add_handler(CallbackQueryHandler(admin_confirm_handler, pattern="^admin_confirm_"))
    app.add_handler(CallbackQueryHandler(admin_decline_handler, pattern="^admin_decline_"))
    app.add_handler(CallbackQueryHandler(cancel_booking_handler, pattern="^cancel_booking_"))
    app.add_handler(CallbackQueryHandler(faq_answer_handler, pattern="^faq_"))
    app.add_handler(CallbackQueryHandler(stale_confirm_handler, pattern="^(day_|slot_|back_days$|visit_)"))
    # Будь-який звичайний текст («Запиши мене на масаж») показує головне меню.
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, start_handler))
    app.add_error_handler(error_handler)
    if app.job_queue:
        app.job_queue.run_repeating(send_reminders, interval=600, first=30, name="reminders")
    return app


def main():
    if not BOT_TOKEN:
        raise SystemExit("Не задано BOT_TOKEN. Дивіться README.md, розділ «Налаштування».")
    init_db()
    logger.info("Бот запущено. Запити на запис надходитимуть на Telegram ID %s", ADMIN_ID)
    build_application().run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
