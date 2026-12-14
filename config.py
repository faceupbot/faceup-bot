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
DATABASE_PATH = os.getenv("DATABASE_PATH", "faceup.db")
CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-opus-5-5")

PRICE = 1000

SERVICES = {
    "first": {"name": "Перший візит", "duration": 90, "price": PRICE},
    "repeat": {"name": "Повторний візит", "duration": 60, "price": PRICE},
}
