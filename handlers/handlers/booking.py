from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes, ConversationHandler

from config import ADMIN_ID, PRICE, SERVICES
from database import create_booking
from handlers.handlers.common import h, safe_edit, user_label

VISIT_TYPE = 1
DATETIME_INPUT = 2


async def booking_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Крок 1 (кнопка «Записатися» або «Змінити час») і крок 2 (вибір типу сеансу)."""
    query = update.callback_query
    await query.answer()

    if query.data.startswith("visit_"):
        visit_key = query.data.removeprefix("visit_")
        if visit_key in SERVICES:
            service = SERVICES[visit_key]
            context.user_data["visit_type"] = visit_key
            await safe_edit(
                query,
                f"Чудово! Ви обрали: <b>{h(service['name'])}</b> ({service['duration']} хв)\n\n"
                f"Напишіть бажану дату та час.\nНаприклад: <i>15 липня о 14:00</i>",
                parse_mode="HTML",
            )
            return DATETIME_INPUT

    context.user_data.pop("visit_type", None)
    context.user_data.pop("proposed_datetime", None)
    keyboard = [
        [InlineKeyboardButton(f"🌿 Перший візит — 90 хв / {PRICE} грн", callback_data="visit_first")],
        [InlineKeyboardButton(f"✨ Повторний візит — 60 хв / {PRICE} грн", callback_data="visit_repeat")],
        [InlineKeyboardButton("🏠 Головне меню", callback_data="main_menu")],
    ]
    await safe_edit(query, "Оберіть тип сеансу:", reply_markup=InlineKeyboardMarkup(keyboard))
    return VISIT_TYPE


async def datetime_input_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    proposed = update.message.text.strip()[:200]
    service = SERVICES.get(context.user_data.get("visit_type"))
    if not service:
        await update.message.reply_text("Почнімо спочатку: натисніть /start")
        return ConversationHandler.END
    context.user_data["proposed_datetime"] = proposed
    keyboard = [
        [InlineKeyboardButton("✅ Підтвердити", callback_data="confirm_booking")],
        [InlineKeyboardButton("✏️ Змінити час", callback_data="book")],
    ]
    await update.message.reply_text(
        f"Перевірте ваш запит:\n\n📋 <b>{h(service['name'])}</b> ({service['duration']} хв)\n"
        f"🗓 {h(proposed)}\n💰 {PRICE} грн\n\nВсе вірно? Якщо ні — просто напишіть інший час.",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )
    return DATETIME_INPUT


async def confirm_booking_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    visit_type = context.user_data.get("visit_type")
    proposed = context.user_data.get("proposed_datetime")
    service = SERVICES.get(visit_type)
    if not service or not proposed:
        return await stale_confirm_handler(update, context)

    user = query.from_user
    booking_id = create_booking(user.id, user.username or "", user.full_name, visit_type, proposed)
    context.user_data.clear()

    admin_keyboard = [[
        InlineKeyboardButton("✅ Підтвердити", callback_data=f"admin_confirm_{booking_id}"),
        InlineKeyboardButton("❌ Відхилити", callback_data=f"admin_decline_{booking_id}"),
    ]]
    await context.bot.send_message(
        chat_id=ADMIN_ID,
        text=(
            f"📩 <b>Новий запит #{booking_id}</b>\n\n👤 {user_label(user)}\n"
            f"📋 {h(service['name'])} ({service['duration']} хв)\n🗓 {h(proposed)}\n💰 {PRICE} грн"
        ),
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(admin_keyboard),
    )
    await safe_edit(
        query,
        "✅ Ваш запит відправлено!\n\nЯ повідомлю вас, щойно майстер підтвердить час 🙏",
    )
    return ConversationHandler.END


async def stale_confirm_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """«Підтвердити» на старому повідомленні (наприклад, після перезапуску бота)."""
    query = update.callback_query
    await query.answer()
    keyboard = [[InlineKeyboardButton("📅 Записатися", callback_data="book")]]
    await safe_edit(
        query,
        "Цей запит застарів. Будь ласка, оформіть запис ще раз 🙏",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )
    return ConversationHandler.END
