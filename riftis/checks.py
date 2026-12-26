"""Read values from the files of a world. Each function returns the value or raises ValueError with the reason."""
import contextlib
import contextvars
import math
import time

from .core import MAX_TEXT

_end = contextvars.ContextVar("end", default=math.inf)


@contextlib.contextmanager
def time_limit(seconds):
    """Everything inside that calls `check_time` often enough ends soon after this time."""
    before = _end.set(time.monotonic() + seconds)
    try:
        yield
    except TimeoutError:
        raise ValueError(f"checking this world took more than {seconds} seconds, so Riftis stopped") from None
    finally:
        _end.reset(before)


def check_time():
    if time.monotonic() > _end.get():
        raise TimeoutError


def no_repeats(pairs):
    """For json.loads, because Python would keep only the last one without a word."""
    found = dict(pairs)
    if len(found) < len(pairs):
        names = [name for name, _ in pairs]
        raise ValueError(f"the JSON has {max(names, key=names.count)[:50]!r} twice in one object, so nobody can know which one counts. Write it once")
    return found


def read_dict(value, where):
    if not isinstance(value, dict):
        raise ValueError(f"{where} must be an object, such as {{}}")
    return value


def check_parts(value, needed, allowed, where):
    check_time()
    if missing := sorted(needed - read_dict(value, where).keys()):
        raise ValueError(f"{where} needs {', '.join(missing)}")
    if unknown := sorted(value.keys() - allowed):
        raise ValueError(f"{where} has parts that Riftis does not know: {', '.join(map(ascii, unknown))[:200]}")


def read_text(value, where, limit=MAX_TEXT, lines=False):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError(f"{where} must be text of 1 to {limit} characters")
    if not (value.replace("\n", "") if lines else value).isprintable():
        raise ValueError(f"{where} has signs that cannot be shown")
    return value


def read_number(value, where, most, least=1):
    if type(value) is not int or not least <= value <= most:
        raise ValueError(f"{where} must be a whole number from {least} to {most}")
    return value
