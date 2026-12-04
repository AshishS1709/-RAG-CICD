import logging
import os
from pathlib import Path

logger = logging.getLogger(__name__)


def load_env_file() -> None:
    """Load key=value pairs from the project .env file into os.environ."""
    env_path = Path(__file__).resolve().parent.parent / ".env"
    if not env_path.exists():
        return
    try:
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, val = line.partition("=")
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key and val and not os.getenv(key):
                os.environ[key] = val
    except OSError as exc:
        logger.warning("Could not read .env file: %s", exc)


load_env_file()
