"""Say how far a long import is, without knowing who listens."""

from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar

_listener: ContextVar[Callable[[int, int], None] | None] = ContextVar("listener", default=None)


def report(done: int, total: int) -> None:
    """Say that ``done`` of the ``total`` items are ready. Free to call for each item."""
    if listener := _listener.get():
        listener(done, total)


def track[T](items: Iterable[T], total: int, start: int = 0) -> Iterator[T]:
    """``items``, reported one by one as the caller finishes with them."""
    for done, item in enumerate(items, start):
        report(done, total)
        yield item
    report(total, total)


@contextmanager
def listen(listener: Callable[[int, int], None]) -> Iterator[None]:
    """Give to ``listener`` what is reported in this block, in this thread."""
    token = _listener.set(listener)
    try:
        yield
    finally:
        _listener.reset(token)
