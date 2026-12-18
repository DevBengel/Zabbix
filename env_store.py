"""Small .env reader/atomic writer for a local workshop, no pip dependency."""
import atexit
import json
import os
from pathlib import Path
import re
import tempfile

ROOT = Path(__file__).resolve().parent
ENV_FILE = ROOT / ".env"
NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")


def read_env(path=ENV_FILE):
    values = {}
    if not path.exists():
        return values
    if path.is_symlink() or not path.is_file():
        raise ValueError(".env must be a regular file, not a symlink")
    for number, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, sep, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if not sep or not NAME.fullmatch(key) or key in values:
            raise ValueError(f"Invalid or duplicate .env assignment at line {number}")
        if value.startswith('"'):
            try:
                value = json.loads(value)
            except ValueError:
                raise ValueError(f"Invalid .env quoted value at line {number}") from None
        elif value.startswith("'"):
            if len(value) < 2 or not value.endswith("'"):
                raise ValueError(f"Invalid .env quoted value at line {number}")
            value = value[1:-1]
        if not isinstance(value, str) or any(c in value for c in ("\r", "\n", "\x00")):
            raise ValueError(f"Invalid .env value at line {number}")
        values[key] = value
    return values


def setting(key, default=""):
    """Explicit process environment overrides .env for CLI/config values."""
    return os.environ.get(key, read_env().get(key, default))


class EnvStore:
    def __init__(self, path=ENV_FILE):
        self.path = Path(path)
        self.lock_path = self.path.with_name(self.path.name + ".lock")
        self.held = False

    def acquire(self):
        try:
            fd = os.open(self.lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            raise RuntimeError("OAuth .env is locked; stop other OAuth processes. Remove .env.lock only after confirming no process is active.") from None
        try:
            self.held = True
            with os.fdopen(fd, "w") as file:
                file.write(str(os.getpid()))
            atexit.register(self.close)
        except BaseException:
            self.close()
            raise

    def close(self):
        if self.held:
            self.lock_path.unlink(missing_ok=True)
            self.held = False

    def read(self):
        return read_env(self.path)

    def update(self, changes):
        if not self.held:
            raise RuntimeError("Acquire OAuth .env lock first")
        values = self.read()
        values.update({k: str(v) for k, v in changes.items()})
        # Complete snapshot, not append: the token pair and expiry are replaced together.
        data = "# Local workshop credentials; NEVER commit or share.\n"
        data += "".join(f"{key}={json.dumps(value, ensure_ascii=False)}\n" for key, value in values.items())
        tmp = None
        try:
            fd, name = tempfile.mkstemp(prefix=".env.tmp-", dir=self.path.parent)
            tmp = Path(name)
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as file:
                if os.name == "posix":
                    os.fchmod(file.fileno(), 0o600)
                file.write(data)
                file.flush()
                os.fsync(file.fileno())
            os.replace(tmp, self.path)
        except OSError:
            raise RuntimeError("Could not save OAuth token pair to .env; check directory permissions/disk") from None
        finally:
            if tmp is not None:
                tmp.unlink(missing_ok=True)
