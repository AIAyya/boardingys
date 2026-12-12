import os
import secrets
import subprocess
import sys
import tempfile
from pathlib import Path


def initialize_secret():
    if os.environ.get("SECRET_KEY"):
        return

    secret_path = Path(os.environ["SECRET_KEY_FILE"])
    if secret_path.exists():
        return

    secret_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="ascii", dir=secret_path.parent) as generated:
        generated.write(secrets.token_urlsafe(64) + "\n")
        generated.flush()
        try:
            secret_path.hardlink_to(generated.name)
        except FileExistsError:
            pass


if __name__ == "__main__":
    os.umask(0o077)
    Path(os.environ["DB_PATH"]).parent.mkdir(parents=True, exist_ok=True)
    initialize_secret()
    subprocess.run([sys.executable, "manage.py", "migrate", "--noinput"], check=True)
    command = sys.argv[1:]
    os.execvp(command[0], command)
