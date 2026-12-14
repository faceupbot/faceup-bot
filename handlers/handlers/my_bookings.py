from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

from config import ADMIN_ID, SERVICES
from database import get_booking_dict, get_user_active_bookings, update_booking_status
from handlers.handlers.common import h, safe_edit, user_label

STATUS_LABELS = {
    "pending": "⏳ Очікує підтвердження",
    "confirmed": "✅ Підтверджено",
}


async def my_bookings_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    bookings = get_user_active_bookings(query.from_user.id)
    if not bookings:
        keyboard = [
            [InlineKeyboardButton("📅 Записатися", callback_data="book")],
            [InlineKeyboardButton("🏠 Головне меню", callback_data="main_menu")],
        ]
        await safe_edit(query, "У вас немає активних записів.\n\nБажаєте записатися?",
                        reply_markup=InlineKeyboardMarkup(keyboard))
        return
    text = "📋 <b>Ваші записи:</b>\n\n"
    keyboard = []
    for b in bookings:
        service = SERVICES.get(b["visit_type"], {})
        status_label = STATUS_LABELS.get(b["status"], b["status"])
        text += (f"🗓 {h(b['proposed_datetime'])}\n   {h(service.get('name', ''))} "
                 f"({service.get('duration', '')} хв)\n   {status_label}\n\n")
        keyboard.append([InlineKeyboardButton(f"❌ Скасувати ({b['proposed_datetime'][:40]})",
                                              callback_data=f"cancel_booking_{b['id']}")])
    keyboard.append([InlineKeyboardButton("🏠 Головне меню", callback_data="main_menu")])
    await safe_edit(query, text, parse_mode="HTML", reply_markup=InlineKeyboardMarkup(keyboard))


async def cancel_booking_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user = query.from_user
    try:
        booking_id = int(query.data.removeprefix("cancel_booking_"))
    except ValueError:
        return
    booking = get_booking_dict(booking_id)
    if not booking or booking["user_id"] != user.id or booking["status"] not in STATUS_LABELS:
        await safe_edit(query, "Цей запис не знайдено або його вже скасовано.\n\n/start")
        return
    update_booking_status(booking_id, "cancelled")
    await context.bot.send_message(
        chat_id=ADMIN_ID,
        text=(f"⚠️ <b>Клієнт скасував запис #{booking_id}</b>\n\n👤 {user_label(user)}\n"
              f"🗓 {h(booking['proposed_datetime'])}"),
        parse_mode="HTML",
    )
    keyboard = [[InlineKeyboardButton("🏠 Головне меню", callback_data="main_menu")]]
    await safe_edit(query, "✅ Ваш запис скасовано.\n\nЯкщо захочете записатися знову — я тут 🙏",
                    reply_markup=InlineKeyboardMarkup(keyboard))
