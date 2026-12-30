import logging

import anthropic
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

from config import ANTHROPIC_API_KEY, CLAUDE_MODEL, PRICE
from handlers.handlers.common import h, safe_edit

logger = logging.getLogger(__name__)

FAQ_QUESTIONS = {
    "what": "Що таке Face Up™?",
    "who": "Кому підходить масаж?",
    "prepare": "Як підготуватися до сеансу?",
    "how_many": "Скільки сеансів потрібно?",
    "result": "Які результати очікувати?",
}

SYSTEM_PROMPT = f"""Ти — помічник майстра масажу обличчя Face Up™.
Відповідай коротко (до 5 речень), тепло і по суті, українською мовою, звичайним текстом без розмітки.
Face Up™ — метод масажу обличчя, що поєднує остеопатію та психосоматику.
Сеанс: 90 хв (перший візит) або 60 хв (повторний). Ціна: {PRICE} грн.
Не давай медичних рекомендацій; якщо питання про здоров'я, порадь звернутися до лікаря або до майстра."""

FALLBACK_ANSWER = "Наразі не можу відповісти. Зверніться до майстра 🙏"

_client = None


def _get_client():
    global _client
    if _client is None:
        _client = anthropic.AsyncAnthropic(api_key=ANTHROPIC_API_KEY)
    return _client


async def _create_message(**kwargs):
    # Якщо модель відмовиться відповідати, сервер сам повторить запит на запасній моделі.
    return await _get_client().beta.messages.create(
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        **kwargs,
    )


async def ask_claude(question: str) -> str:
    if not ANTHROPIC_API_KEY:
        return FALLBACK_ANSWER
    try:
        message = await _create_message(
            model=CLAUDE_MODEL,
            max_tokens=4000,
            output_config={"effort": "low"},
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": question}],
        )
    except anthropic.APIError:
        logger.exception("Помилка запиту до Claude")
        return FALLBACK_ANSWER
    if message.stop_reason == "refusal":
        return FALLBACK_ANSWER
    answer = "".join(b.text for b in message.content if getattr(b, "type", "") == "text").strip()
    return answer or FALLBACK_ANSWER


async def faq_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    keyboard = [
        [InlineKeyboardButton(label, callback_data=f"faq_{key}")]
        for key, label in FAQ_QUESTIONS.items()
    ]
    keyboard.append([InlineKeyboardButton("🏠 Головне меню", callback_data="main_menu")])
    await safe_edit(query, "❓ <b>Питання про метод</b>", reply_markup=InlineKeyboardMarkup(keyboard),
                    parse_mode="HTML")


async def faq_answer_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    key = query.data.removeprefix("faq_")
    question = FAQ_QUESTIONS.get(key)
    if not question:
        await query.answer()
        return
    await query.answer()
    await safe_edit(query, "⏳ Шукаю відповідь...")
    answer = await ask_claude(question)
    keyboard = [
        [InlineKeyboardButton("⬅️ Інші питання", callback_data="faq")],
        [InlineKeyboardButton("📅 Записатися", callback_data="book")],
    ]
    await safe_edit(
        query,
        f"<b>{h(question)}</b>\n\n{h(answer)}",
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode="HTML",
    )
