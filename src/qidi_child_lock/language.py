"""Screen preference independent of the PIN schema and hardware qualification."""

from . import config

SUPPORTED = ("ru", "en")


def path():
    return config.ROOT / "language.json"


def preference():
    """Return a bounded diagnostic code. A missing file is the original Russian default."""
    try:
        if path().is_symlink():
            return "fallback"
        data = config.read(path())
    except FileNotFoundError:
        return "ru"
    except (ValueError, OSError, RecursionError):
        return "fallback"
    if (
        not isinstance(data, dict)
        or data.keys() != {"language"}
        or data["language"] not in SUPPORTED
    ):
        return "fallback"
    return data["language"]


def current():
    value = preference()
    return value if value in SUPPORTED else "ru"
