"""Read values from the files of a world. Each function returns the value or raises ValueError with the reason."""
import contextlib
import contextvars
import math
import time

from .core import MAX_TEXT

MAX_PROBLEMS, MAX_MESSAGE = 20, 10_000  # that one message names, and its characters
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


class Problems:
    """What is wrong with parts that do not depend on each other, so that somebody hears of all mistakes at once and not only of the first."""

    def __init__(self):
        self.found = []

    @contextlib.contextmanager
    def within(self, name=""):
        """Note the ValueError of this part, and go on after it. The end of the time still ends everything."""
        try:
            yield
        except ValueError as error:
            self.note(f"{name}{error}")

    def note(self, problem):
        if problem not in self.found:
            self.found.append(problem)
        if len(self.found) >= MAX_PROBLEMS:  # enough to work on, and a hostile world must not fill the memory with them
            self.stop()

    def stop(self):
        """Raise what was found, before something is read that needs these parts."""
        if self.found:
            text = "; ".join(self.found) + ("; and perhaps more" if len(self.found) >= MAX_PROBLEMS else "")
            raise ValueError(text if len(text) <= MAX_MESSAGE else f"{text[:MAX_MESSAGE]} [...]")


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
