import os

# Секрети й налаштування беруться зі змінних середовища (або з файлу .env поруч).
# Дивіться .env.example і README.md.


def _load_dotenv(path=os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")):
    """Простий читач .env: рядки виду НАЗВА=значення. Наявні змінні не перезаписує."""
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
# Telegram ID майстра, якому приходять запити на запис.
ADMIN_ID = int(os.getenv("ADMIN_ID", "507453159"))
# На Railway база лежить на підключеному диску (Volume), щоб записи не зникали.
_volume = os.getenv("RAILWAY_VOLUME_MOUNT_PATH")
DATABASE_PATH = os.getenv("DATABASE_PATH") or (os.path.join(_volume, "faceup.db") if _volume else "faceup.db")
CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-opus-5-5")

PRICE = 1000

SERVICES = {
    "first": {"name": "Перший візит", "duration": 90, "price": PRICE},
    "repeat": {"name": "Повторний візит", "duration": 60, "price": PRICE},
}

# --- Розклад запису ---
# Часовий пояс, у якому показується й рахується час.
TIMEZONE = os.getenv("TIMEZONE", "Europe/Kyiv")
# Робочі дні: 1 = понеділок ... 7 = неділя, через кому.
WORK_DAYS = [int(d) for d in os.getenv("WORK_DAYS", "1,2,3,4,5,6").split(",") if d.strip()]
# Робочий час: початок і кінець дня.
WORK_START = os.getenv("WORK_START", "10:00")
WORK_END = os.getenv("WORK_END", "19:00")
# Крок, з яким пропонуються години (у хвилинах).
SLOT_STEP_MINUTES = int(os.getenv("SLOT_STEP_MINUTES", "60"))
# Перерва між сеансами (у хвилинах).
BREAK_MINUTES = int(os.getenv("BREAK_MINUTES", "0"))
# На скільки днів уперед можна записатися.
DAYS_AHEAD = int(os.getenv("DAYS_AHEAD", "14"))
# За скільки годин до сеансу найпізніше можна записатися.
MIN_LEAD_HOURS = int(os.getenv("MIN_LEAD_HOURS", "3"))
# За скільки годин до сеансу надсилати нагадування.
REMINDER_HOURS = int(os.getenv("REMINDER_HOURS", "24"))
