"""Arranque compartido por Compose y Cloud Run."""
import os
import subprocess
import sys

from .config import database, environment, number, signing_key, validate_mail


def main():
    mode = environment()
    signing_key()
    validate_mail()
    database()
    port = number("PORT", "8000" if mode == "local" else "8080", 65535)
    if mode == "local":
        subprocess.run(["alembic", "upgrade", "head"], check=True)
        if os.getenv("LOCAL_DEMO") == "1":
            subprocess.run([sys.executable, "-m", "app.seed"], check=True)
    os.execvp("uvicorn", ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", str(port)])


if __name__ == "__main__":
    main()
