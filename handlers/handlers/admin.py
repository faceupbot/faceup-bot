from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

from datetime import timedelta

import schedule
from config import ADMIN_ID, PRICE, REMINDER_HOURS, SERVICES
from database import get_booking_dict, mark_reminded, update_booking_status
from handlers.handlers.common import h, safe_edit


def _booking_id(data: str) -> int | None:
    # Формат: admin_confirm_<id> або admin_decline_<id> (старі кнопки мали ще _<client_id>).
    parts = data.split("_")
    try:
        return int(parts[2])
    except (IndexError, ValueError):
        return None


async def _load(update: Update):
    query = update.callback_query
    if query.from_user.id != ADMIN_ID:
        await query.answer("Ця дія доступна лише майстру.", show_alert=True)
        return query, None
    await query.answer()
    booking = get_booking_dict(_booking_id(query.data))
    if not booking:
        await safe_edit(query, "⚠️ Запис не знайдено.")
        return query, None
    if booking["status"] != "pending":
        await safe_edit(query, f"ℹ️ Запис #{booking['id']} вже має статус: {booking['status']}.")
        return query, None
    return query, booking


async def admin_confirm_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query, booking = await _load(update)
    if not booking:
        return
    update_booking_status(booking["id"], "confirmed")
    if booking.get("start_at"):
        # Якщо до сеансу менше доби, окреме нагадування не потрібне: підтвердження приходить зараз.
        if schedule.parse_iso(booking["start_at"]) - schedule.now() <= timedelta(hours=REMINDER_HOURS):
            mark_reminded(booking["id"])
    service = SERVICES.get(booking["visit_type"], {})
    await context.bot.send_message(
        chat_id=booking["user_id"],
        text=(
            f"✅ <b>Ваш запис підтверджено!</b>\n\n"
            f"📋 {h(service.get('name', ''))} ({service.get('duration', '')} хв)\n"
            f"🗓 {h(booking['proposed_datetime'])}\n"
            f"💰 {PRICE} грн\n\nЧекаємо на вас! 🌿"
        ),
        parse_mode="HTML",
    )
    await safe_edit(query, f"✅ Запис #{booking['id']} ({h(booking['proposed_datetime'])}) підтверджено. Клієнта сповіщено.",
                    parse_mode="HTML")


async def admin_decline_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query, booking = await _load(update)
    if not booking:
        return
    update_booking_status(booking["id"], "declined")
    await context.bot.send_message(
        chat_id=booking["user_id"],
        text=(
            "😔 На жаль, запропонований час зайнятий.\n\n"
            "Будь ласка, оберіть інший зручний час."
        ),
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("📅 Записатися", callback_data="book")]]),
    )
    await safe_edit(query, f"❌ Запис #{booking['id']} відхилено. Клієнта сповіщено.")
