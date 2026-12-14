"""Перевірка бота без справжнього Telegram і без справжнього ключа Claude.

Тест підміняє мережеві запити бота: усе, що бот «надсилає» в Telegram,
записується в список, а відповіді Telegram імітуються.

Запуск:  python -m unittest discover -s tests -v
"""
import asyncio
import html
import os
import re
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

# Тестові налаштування: ще до імпорту config.
_tmpdir = tempfile.mkdtemp()
os.environ["BOT_TOKEN"] = "123456:TEST-TOKEN"
os.environ["ANTHROPIC_API_KEY"] = "test-key"
os.environ["ADMIN_ID"] = "1000"
os.environ["DATABASE_PATH"] = os.path.join(_tmpdir, "test.db")

import telegram  # noqa: E402
from telegram import Update  # noqa: E402
from telegram.error import BadRequest  # noqa: E402

import database  # noqa: E402
import main as bot_main  # noqa: E402

ADMIN = 1000
CLIENT = 2000
BOT_USER = {"id": 999, "is_bot": True, "first_name": "FaceUp", "username": "faceup_test_bot"}
ALLOWED_HTML = re.compile(r"</?(b|i|u|s|code|pre)>|&(lt|gt|amp|quot|#\d+);")


def check_text(text, parse_mode):
    """Грубо повторює, що Telegram відхиляє зламане форматування."""
    if parse_mode == "HTML":
        rest = ALLOWED_HTML.sub("", text)
        if "<" in rest or "&" in rest:
            raise BadRequest("Can't parse entities: unsupported start tag")
    elif parse_mode in ("Markdown", "MarkdownV1"):
        for ch in "_*`":
            if text.count(ch) % 2:
                raise BadRequest("Can't parse entities: can't find end of the entity")


class FakeTelegram:
    def __init__(self):
        self.sent = []  # (endpoint, data)
        self.mid = 100

    async def post(self, endpoint, data=None, *args, **kwargs):
        data = dict(data or {})
        if endpoint in ("sendMessage", "editMessageText"):
            check_text(str(data.get("text", "")), data.get("parse_mode"))
        self.sent.append((endpoint, data))
        if endpoint == "getMe":
            return BOT_USER
        if endpoint in ("sendMessage", "editMessageText"):
            self.mid += 1
            chat_id = int(data.get("chat_id") or CLIENT)
            return {
                "message_id": self.mid,
                "date": int(time.time()),
                "chat": {"id": chat_id, "type": "private"},
                "from": BOT_USER,
                "text": data.get("text", ""),
            }
        return True

    def texts(self, chat_id=None):
        out = []
        for ep, d in self.sent:
            if ep in ("sendMessage", "editMessageText"):
                if chat_id is None or int(d.get("chat_id") or CLIENT) == chat_id:
                    out.append(d.get("text", ""))
        return out

    def buttons(self):
        """Кнопки з останнього повідомлення, що їх мали."""
        for ep, d in reversed(self.sent):
            markup = d.get("reply_markup")
            if markup:
                if hasattr(markup, "to_dict"):
                    markup = markup.to_dict()
                elif isinstance(markup, str):
                    import json
                    markup = json.loads(markup)
                return [b["callback_data"] for row in markup["inline_keyboard"] for b in row]
        return []


class BotFlowTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        if os.path.exists(os.environ["DATABASE_PATH"]):
            os.remove(os.environ["DATABASE_PATH"])
        self.tg = FakeTelegram()
        self.patch = mock.patch.object(telegram.Bot, "_do_post", self.tg.post)
        self.patch.start()
        database.init_db()
        self.app = bot_main.build_application()
        await self.app.initialize()
        self.n = 0

    async def asyncTearDown(self):
        await self.app.shutdown()
        self.patch.stop()

    def _user(self, uid, username="client_name"):
        return {"id": uid, "is_bot": False, "first_name": "Олена_тест", "last_name": "К*",
                "username": username}

    async def send_text(self, uid, text):
        self.n += 1
        payload = {
            "update_id": self.n,
            "message": {
                "message_id": self.n,
                "date": int(time.time()),
                "chat": {"id": uid, "type": "private"},
                "from": self._user(uid),
                "text": text,
            },
        }
        if text.startswith("/"):
            cmd = text.split()[0]
            payload["message"]["entities"] = [{"type": "bot_command", "offset": 0, "length": len(cmd)}]
        await self.app.process_update(Update.de_json(payload, self.app.bot))

    async def press(self, uid, data):
        self.n += 1
        payload = {
            "update_id": self.n,
            "callback_query": {
                "id": str(self.n),
                "from": self._user(uid),
                "chat_instance": "ci",
                "data": data,
                "message": {
                    "message_id": 50,
                    "date": int(time.time()),
                    "chat": {"id": uid, "type": "private"},
                    "from": BOT_USER,
                    "text": "…",
                },
            },
        }
        await self.app.process_update(Update.de_json(payload, self.app.bot))

    async def book(self, when="15 липня о 14:00"):
        await self.send_text(CLIENT, "/start")
        self.assertIn("book", self.tg.buttons())
        await self.press(CLIENT, "book")
        await self.press(CLIENT, "visit_first")
        await self.send_text(CLIENT, when)
        self.assertIn("confirm_booking", self.tg.buttons())
        await self.press(CLIENT, "confirm_booking")

    async def test_full_booking_and_admin_confirm(self):
        await self.book("15 липня о 14:00 *ввечері*")
        admin_msgs = self.tg.texts(ADMIN)
        self.assertTrue(admin_msgs, "майстер не отримав запит")
        self.assertIn("client_name", admin_msgs[-1])
        bookings = database.get_user_active_bookings(CLIENT)
        self.assertEqual(len(bookings), 1)
        bid = bookings[0]["id"]
        await self.press(ADMIN, f"admin_confirm_{bid}_{CLIENT}")
        self.assertEqual(database.get_booking_dict(bid)["status"], "confirmed")
        self.assertTrue(any("підтверджено" in t for t in self.tg.texts(CLIENT)))

    async def test_second_booking_possible(self):
        await self.book()
        await self.book("20 липня о 10:00")
        self.assertEqual(len(database.get_user_active_bookings(CLIENT)), 2)

    async def test_change_time_button(self):
        await self.send_text(CLIENT, "/start")
        await self.press(CLIENT, "book")
        await self.press(CLIENT, "visit_repeat")
        await self.send_text(CLIENT, "завтра")
        before = len(self.tg.sent)
        await self.press(CLIENT, "book")  # «Змінити час»
        self.assertIn("visit_first", self.tg.buttons())
        self.assertGreater(len(self.tg.sent), before + 1, "кнопка «Змінити час» нічого не робить")

    async def test_decline(self):
        await self.book()
        bid = database.get_user_active_bookings(CLIENT)[0]["id"]
        await self.press(ADMIN, f"admin_decline_{bid}_{CLIENT}")
        self.assertEqual(database.get_booking_dict(bid)["status"], "declined")

    async def test_my_bookings_and_cancel(self):
        await self.book()
        await self.press(CLIENT, "my_bookings")
        bid = database.get_user_active_bookings(CLIENT)[0]["id"]
        self.assertIn(f"cancel_booking_{bid}", self.tg.buttons())
        await self.press(CLIENT, f"cancel_booking_{bid}")
        self.assertEqual(database.get_booking_dict(bid)["status"], "cancelled")
        self.assertTrue(any("скасував" in t for t in self.tg.texts(ADMIN)))

    async def test_cannot_cancel_someone_elses_booking(self):
        await self.book()
        bid = database.get_user_active_bookings(CLIENT)[0]["id"]
        await self.press(3000, f"cancel_booking_{bid}")
        self.assertEqual(database.get_booking_dict(bid)["status"], "pending")

    async def test_only_admin_can_confirm(self):
        await self.book()
        bid = database.get_user_active_bookings(CLIENT)[0]["id"]
        await self.press(CLIENT, f"admin_confirm_{bid}_{CLIENT}")
        self.assertEqual(database.get_booking_dict(bid)["status"], "pending")

    async def test_menu_buttons_work(self):
        await self.send_text(CLIENT, "/start")
        self.assertIn("faq", self.tg.buttons(), "у меню немає кнопки з питаннями")
        await self.press(CLIENT, "faq")
        self.assertIn("main_menu", self.tg.buttons())
        await self.press(CLIENT, "main_menu")
        self.assertIn("book", self.tg.buttons(), "кнопка «Головне меню» не працює")
        await self.press(CLIENT, "my_bookings")
        await self.book()
        await self.press(CLIENT, "my_bookings")
        await self.press(CLIENT, "start")
        self.assertIn("book", self.tg.buttons(), "кнопка «Головне меню» в записах не працює")

    async def test_faq_answer(self):
        import handlers.handlers.faq as faq

        class Block:
            type = "text"
            text = "Це **м'який** масаж <обличчя> & шиї."

        class Thinking:
            type = "thinking"
            thinking = ""

        class Resp:
            content = [Thinking(), Block()]
            stop_reason = "end_turn"

        calls = []

        async def fake_create(*a, **kw):
            calls.append(kw)
            return Resp()

        with mock.patch.object(faq, "_create_message", fake_create):
            await self.send_text(CLIENT, "/start")
            await self.press(CLIENT, "faq")
            await self.press(CLIENT, "faq_what")
        self.assertTrue(calls, "Claude не викликався")
        self.assertTrue(any("м'який" in t for t in self.tg.texts(CLIENT)))

    async def test_stale_confirm_after_restart(self):
        # Клієнт натискає «Підтвердити» на старому повідомленні після перезапуску бота.
        await self.press(CLIENT, "confirm_booking")
        self.assertEqual(database.get_user_active_bookings(CLIENT), [])


if __name__ == "__main__":
    unittest.main()
