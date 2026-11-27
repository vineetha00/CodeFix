"""A tiny least-recently-used cache."""


class RateCache:
    """Keeps at most `capacity` entries and evicts the least recently used one (reads count as use)."""

    def __init__(self, capacity: int):
        if capacity < 1:
            raise ValueError("capacity must be >= 1")
        self.capacity = capacity
        self._data: dict = {}  # dicts keep insertion order: oldest first

    def get(self, key, default=None):
        if key not in self._data:
            return default
        value = self._data.pop(key)
        self._data[key] = value  # re-insert so the key becomes the most recently used
        return value

    def put(self, key, value) -> None:
        if key in self._data:
            self._data.pop(key)
        elif len(self._data) >= self.capacity:
            del self._data[next(iter(self._data))]
        self._data[key] = value

    def keys(self) -> list:
        """Keys from least to most recently used."""
        return list(self._data)

    def __len__(self) -> int:
        return len(self._data)
