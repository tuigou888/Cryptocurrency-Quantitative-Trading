"""Core utility classes and functions."""

from __future__ import annotations

from collections import deque
from typing import Any, Generic, Iterator, List, TypeVar, Sequence

T = TypeVar("T")


class BoundedList(Sequence[T]):
    """A list-like collection with a maximum length.

    When the limit is reached, the oldest items are discarded (FIFO).
    Supports indexing, iteration, len(), and slicing.
    """

    def __init__(self, maxlen: int = 10000) -> None:
        if maxlen <= 0:
            raise ValueError("maxlen must be positive")
        self._data: deque[T] = deque(maxlen=maxlen)
        self.maxlen = maxlen

    def append(self, item: T) -> None:
        self._data.append(item)

    def extend(self, items: List[T]) -> None:
        self._data.extend(items)

    def clear(self) -> None:
        self._data.clear()

    def __len__(self) -> int:
        return len(self._data)

    def __getitem__(self, index: int | slice) -> T | List[T]:
        return self._data[index]

    def __iter__(self) -> Iterator[T]:
        return iter(self._data)

    def __repr__(self) -> str:
        return f"BoundedList(maxlen={self.maxlen}, len={len(self._data)})"

    def __bool__(self) -> bool:
        return bool(self._data)

    def __eq__(self, other: object) -> bool:
        if isinstance(other, BoundedList):
            return list(self._data) == list(other._data)
        if isinstance(other, list):
            return list(self._data) == other
        return NotImplemented

    def to_list(self) -> List[T]:
        """Return a regular list copy of the contents."""
        return list(self._data)
