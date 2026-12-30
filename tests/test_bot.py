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
import schedule  # noqa: E402
from datetime import datetime, timedelta  # noqa: E402

FIXED_NOW = datetime(2027, 1, 4, 9, 0, tzinfo=schedule.TZ)  # понеділок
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
        self.clock = FIXED_NOW
        self.clock_patch = mock.patch.object(schedule, "now", lambda: self.clock)
        self.clock_patch.start()
        database.init_db()
        self.app = bot_main.build_application()
        await self.app.initialize()
        self.n = 0

    async def asyncTearDown(self):
        await self.app.shutdown()
        self.patch.stop()
        self.clock_patch.stop()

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

    async def book(self, uid=CLIENT, day_index=0, slot_index=0, visit="visit_first"):
        await self.send_text(uid, "/start")
        self.assertIn("book", self.tg.buttons())
        await self.press(uid, "book")
        await self.press(uid, visit)
        days = [b for b in self.tg.buttons() if b.startswith("day_")]
        self.assertTrue(days, "немає днів з вільним часом")
        await self.press(uid, days[day_index])
        slots = [b for b in self.tg.buttons() if b.startswith("slot_")]
        self.assertTrue(slots, "немає вільних годин")
        await self.press(uid, slots[slot_index])
        self.assertIn("confirm_booking", self.tg.buttons())
        await self.press(uid, "confirm_booking")
        return slots[slot_index]

    async def test_full_booking_and_admin_confirm(self):
        await self.book()
        admin_msgs = self.tg.texts(ADMIN)
        self.assertTrue(admin_msgs, "майстер не отримав запит")
        self.assertIn("client_name", admin_msgs[-1])
        bookings = database.get_user_active_bookings(CLIENT)
        self.assertEqual(len(bookings), 1)
        bid = bookings[0]["id"]
        await self.press(ADMIN, f"admin_confirm_{bid}")
        self.assertEqual(database.get_booking_dict(bid)["status"], "confirmed")
        self.assertTrue(any("підтверджено" in t for t in self.tg.texts(CLIENT)))

    async def test_second_booking_possible(self):
        await self.book()
        await self.book(slot_index=1)
        self.assertEqual(len(database.get_user_active_bookings(CLIENT)), 2)

    async def test_change_time_button(self):
        await self.send_text(CLIENT, "/start")
        await self.press(CLIENT, "book")
        await self.press(CLIENT, "visit_repeat")
        days = [b for b in self.tg.buttons() if b.startswith("day_")]
        await self.press(CLIENT, days[0])
        slots = [b for b in self.tg.buttons() if b.startswith("slot_")]
        await self.press(CLIENT, slots[0])
        await self.press(CLIENT, "back_days")  # «Змінити час»
        self.assertTrue(any(b.startswith("day_") for b in self.tg.buttons()), "кнопка «Змінити час» не працює")

    async def test_decline(self):
        await self.book()
        bid = database.get_user_active_bookings(CLIENT)[0]["id"]
        await self.press(ADMIN, f"admin_decline_{bid}")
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
        await self.press(CLIENT, f"admin_confirm_{bid}")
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

    async def test_plain_text_shows_menu(self):
        with self.assertLogs(bot_main.logger, level="INFO") as logs:
            await self.send_text(CLIENT, "Запиши мене на масаж")
        self.assertIn("book", self.tg.buttons(), "на звичайний текст бот не показав меню")
        self.assertTrue(any("Отримано оновлення" in line for line in logs.output), "вхідне оновлення не записано в журнал")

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

    async def test_slots_follow_schedule(self):
        await self.send_text(CLIENT, "/start")
        await self.press(CLIENT, "book")
        await self.press(CLIENT, "visit_first")
        days = [b for b in self.tg.buttons() if b.startswith("day_")]
        # Пн 4 січня (сьогодні) ... неділя 10 січня не робоча.
        self.assertIn("day_2027-01-04", days)
        self.assertNotIn("day_2027-01-10", days)
        await self.press(CLIENT, "day_2027-01-04")
        slots = [b for b in self.tg.buttons() if b.startswith("slot_")]
        # Зараз 9:00, запис щонайменше за 3 год -> з 12:00; 90 хв має закінчитись до 19:00 -> останній 17:00.
        self.assertEqual(slots[0], "slot_2027-01-04T12:00")
        self.assertEqual(slots[-1], "slot_2027-01-04T17:00")

    async def test_taken_slot_hidden_for_others(self):
        taken = await self.book(CLIENT)
        await self.send_text(3000, "/start")
        await self.press(3000, "book")
        await self.press(3000, "visit_repeat")
        day = "day_" + taken.removeprefix("slot_")[:10]
        await self.press(3000, day)
        slots = [b for b in self.tg.buttons() if b.startswith("slot_")]
        self.assertNotIn(taken, slots)
        # 90-хвилинний сеанс о 12:00 зайняв і 13:00.
        self.assertNotIn(taken[:-5] + "13:00", slots)
        self.assertIn(taken[:-5] + "14:00", slots)

    async def test_declined_slot_becomes_free(self):
        taken = await self.book(CLIENT)
        bid = database.get_user_active_bookings(CLIENT)[0]["id"]
        await self.press(ADMIN, f"admin_decline_{bid}")
        await self.send_text(3000, "/start")
        await self.press(3000, "book")
        await self.press(3000, "visit_first")
        await self.press(3000, "day_" + taken.removeprefix("slot_")[:10])
        self.assertIn(taken, self.tg.buttons())

    async def test_reminder_day_before(self):
        from handlers.handlers.reminders import send_reminders
        await self.book(CLIENT, day_index=2)  # сеанс через 2 дні
        b = database.get_user_active_bookings(CLIENT)[0]
        await self.press(ADMIN, f"admin_confirm_{b['id']}")
        ctx = mock.Mock(bot=self.app.bot)
        await send_reminders(ctx)
        self.assertFalse(any("Нагадування" in t for t in self.tg.texts(CLIENT)), "нагадування зарано")
        start = schedule.parse_iso(b["start_at"])
        self.clock = start - timedelta(hours=23)
        await send_reminders(ctx)
        self.assertEqual(sum("Нагадування" in t for t in self.tg.texts(CLIENT)), 1)
        await send_reminders(ctx)
        self.assertEqual(sum("Нагадування" in t for t in self.tg.texts(CLIENT)), 1, "нагадування двічі")

    async def test_old_database_is_upgraded(self):
        import sqlite3
        path = os.environ["DATABASE_PATH"]
        os.remove(path)
        with sqlite3.connect(path) as conn:
            conn.execute("""CREATE TABLE bookings (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
                username TEXT, full_name TEXT, visit_type TEXT NOT NULL, proposed_datetime TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending', created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")
            conn.execute("INSERT INTO bookings (user_id, visit_type, proposed_datetime) VALUES (?, 'first', '15 липня')", (CLIENT,))
        conn.close()
        database.init_db()
        self.assertEqual(len(database.get_user_active_bookings(CLIENT)), 1)
        await self.book(CLIENT)
        self.assertEqual(len(database.get_user_active_bookings(CLIENT)), 2)

    async def test_stale_confirm_after_restart(self):
        # Клієнт натискає «Підтвердити» на старому повідомленні після перезапуску бота.
        await self.press(CLIENT, "confirm_booking")
        self.assertEqual(database.get_user_active_bookings(CLIENT), [])


if __name__ == "__main__":
    unittest.main()
