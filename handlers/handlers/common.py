from html import escape

from telegram.error import BadRequest


def h(text) -> str:
    """Екранує текст для parse_mode=HTML (імена, дати, які ввів клієнт)."""
    return escape(str(text or ""), quote=False)


def user_label(user) -> str:
    label = h(user.full_name)
    if user.username:
        label += f" (@{h(user.username)})"
    return label


async def safe_edit(query, text, **kwargs):
    """Редагує повідомлення; ігнорує помилку «повідомлення не змінилося»."""
    try:
        await query.edit_message_text(text, **kwargs)
    except BadRequest as e:
        if "not modified" not in str(e).lower():
            raise
