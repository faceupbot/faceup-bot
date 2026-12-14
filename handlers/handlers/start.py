from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes, ConversationHandler

from handlers.handlers.common import safe_edit

TEXT = (
    "Вітаю! 👋\n\n"
    "Я бот-помічник майстра масажу обличчя Face Up.\n\n"
    "Тут ви можете:\n"
    "• записатися на сеанс\n"
    "• переглянути або скасувати свій запис\n"
    "• дізнатися більше про метод\n\n"
    "Що вас цікавить?"
)


def main_menu_markup():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📅 Записатися", callback_data="book")],
        [InlineKeyboardButton("📋 Мої записи", callback_data="my_bookings")],
        [InlineKeyboardButton("❓ Питання про метод", callback_data="faq")],
    ])


async def start_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    if update.message:
        await update.message.reply_text(TEXT, reply_markup=main_menu_markup())
    else:
        await update.callback_query.answer()
        await safe_edit(update.callback_query, TEXT, reply_markup=main_menu_markup())
    return ConversationHandler.END
