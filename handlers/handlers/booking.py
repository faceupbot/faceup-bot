from datetime import date, datetime

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes, ConversationHandler

import schedule
from config import ADMIN_ID, PRICE, SERVICES
from database import create_booking
from handlers.handlers.common import h, safe_edit, user_label

VISIT_TYPE = 1
CHOOSE_DAY = 2
CHOOSE_TIME = 3
CONFIRM = 4

MENU_BUTTON = InlineKeyboardButton("🏠 Головне меню", callback_data="main_menu")


def _rows(buttons, per_row):
    return [buttons[i:i + per_row] for i in range(0, len(buttons), per_row)]


async def booking_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Крок 1: тип сеансу (кнопка «Записатися» або «Змінити час»)."""
    query = update.callback_query
    await query.answer()
    context.user_data.clear()
    keyboard = [
        [InlineKeyboardButton(f"🌿 Перший візит — 90 хв / {PRICE} грн", callback_data="visit_first")],
        [InlineKeyboardButton(f"✨ Повторний візит — 60 хв / {PRICE} грн", callback_data="visit_repeat")],
        [MENU_BUTTON],
    ]
    await safe_edit(query, "Оберіть тип сеансу:", reply_markup=InlineKeyboardMarkup(keyboard))
    return VISIT_TYPE


async def _show_days(query, context, note=""):
    service = SERVICES[context.user_data["visit_type"]]
    days = schedule.days_with_slots(service["duration"])
    if not days:
        await safe_edit(
            query,
            note + "На найближчі дні вільного часу немає 😔\nНапишіть, будь ласка, майстру напряму.",
            reply_markup=InlineKeyboardMarkup([[MENU_BUTTON]]),
        )
        return ConversationHandler.END
    buttons = [InlineKeyboardButton(schedule.day_label(d), callback_data=f"day_{d.isoformat()}") for d in days]
    keyboard = _rows(buttons, 3) + [[InlineKeyboardButton("⬅️ Назад", callback_data="book")]]
    await safe_edit(
        query,
        f"{note}<b>{h(service['name'])}</b> ({service['duration']} хв)\n\nОберіть день:",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )
    return CHOOSE_DAY


async def visit_type_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Крок 2: після вибору типу сеансу показуємо дні з вільними годинами."""
    query = update.callback_query
    await query.answer()
    visit_key = query.data.removeprefix("visit_")
    if visit_key not in SERVICES:
        return VISIT_TYPE
    context.user_data["visit_type"] = visit_key
    return await _show_days(query, context)


async def day_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Крок 3: вільні години обраного дня."""
    query = update.callback_query
    await query.answer()
    service = SERVICES.get(context.user_data.get("visit_type"))
    if not service:
        return await stale_confirm_handler(update, context)
    if query.data == "back_days":
        return await _show_days(query, context)
    try:
        d = date.fromisoformat(query.data.removeprefix("day_"))
    except ValueError:
        return CHOOSE_DAY
    slots = schedule.free_slots(d, service["duration"])
    if not slots:
        return await _show_days(query, context, "Цей день уже зайнятий, оберіть інший.\n\n")
    buttons = [InlineKeyboardButton(s.strftime("%H:%M"), callback_data=f"slot_{s.strftime('%Y-%m-%dT%H:%M')}")
               for s in slots]
    keyboard = _rows(buttons, 4) + [[InlineKeyboardButton("⬅️ Інший день", callback_data="back_days")]]
    await safe_edit(
        query,
        f"<b>{h(service['name'])}</b> ({service['duration']} хв)\n"
        f"🗓 {schedule.WEEKDAYS[d.weekday()]}, {d.day} {schedule.MONTHS[d.month - 1]}\n\nОберіть час:",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )
    return CHOOSE_TIME


async def time_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Крок 4: перевірка запиту перед відправкою."""
    query = update.callback_query
    await query.answer()
    service = SERVICES.get(context.user_data.get("visit_type"))
    if not service:
        return await stale_confirm_handler(update, context)
    try:
        start = datetime.strptime(query.data.removeprefix("slot_"), "%Y-%m-%dT%H:%M").replace(tzinfo=schedule.TZ)
    except ValueError:
        return CHOOSE_TIME
    if not schedule.is_free(start, service["duration"]):
        return await _show_days(query, context, "Цей час щойно зайняли, оберіть інший.\n\n")
    context.user_data["start_at"] = schedule.to_iso(start)
    keyboard = [
        [InlineKeyboardButton("✅ Підтвердити", callback_data="confirm_booking")],
        [InlineKeyboardButton("✏️ Змінити час", callback_data="back_days")],
    ]
    await safe_edit(
        query,
        f"Перевірте ваш запит:\n\n📋 <b>{h(service['name'])}</b> ({service['duration']} хв)\n"
        f"🗓 {schedule.human(start)}\n💰 {PRICE} грн\n\nВсе вірно?",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )
    return CONFIRM


async def confirm_booking_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    visit_type = context.user_data.get("visit_type")
    service = SERVICES.get(visit_type)
    start_iso = context.user_data.get("start_at")
    if not service or not start_iso:
        return await stale_confirm_handler(update, context)
    start = schedule.parse_iso(start_iso)
    if not schedule.is_free(start, service["duration"]):
        return await _show_days(query, context, "Цей час щойно зайняли, оберіть інший.\n\n")

    user = query.from_user
    when = schedule.human(start)
    booking_id = create_booking(user.id, user.username or "", user.full_name, visit_type, when,
                                start_at=start_iso, duration=service["duration"])
    context.user_data.clear()

    admin_keyboard = [[
        InlineKeyboardButton("✅ Підтвердити", callback_data=f"admin_confirm_{booking_id}"),
        InlineKeyboardButton("❌ Відхилити", callback_data=f"admin_decline_{booking_id}"),
    ]]
    await context.bot.send_message(
        chat_id=ADMIN_ID,
        text=(
            f"📩 <b>Новий запит #{booking_id}</b>\n\n👤 {user_label(user)}\n"
            f"📋 {h(service['name'])} ({service['duration']} хв)\n🗓 {h(when)}\n💰 {PRICE} грн"
        ),
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(admin_keyboard),
    )
    await safe_edit(
        query,
        f"✅ Ваш запит на {when} відправлено!\n\nЯ повідомлю вас, щойно майстер підтвердить час 🙏",
    )
    return ConversationHandler.END


async def stale_confirm_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Кнопка на старому повідомленні (наприклад, після перезапуску бота)."""
    query = update.callback_query
    await query.answer()
    keyboard = [[InlineKeyboardButton("📅 Записатися", callback_data="book")]]
    await safe_edit(
        query,
        "Цей запит застарів. Будь ласка, оформіть запис ще раз 🙏",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )
    return ConversationHandler.END
