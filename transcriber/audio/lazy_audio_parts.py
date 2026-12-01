import threading
from collections import OrderedDict


class LazyAudioParts:

    def __init__(self, splitter, max_cache=2):
        self.splitter = splitter
        self.max_cache = max(0, int(max_cache))
        self.cache = OrderedDict()
        self._lock = threading.RLock()

    def __len__(self):
        return len(self.splitter._chunks)

    def __getitem__(self, i):

        if isinstance(i, slice):
            return [self[j] for j in range(*i.indices(len(self)))]

        if i < 0 or i >= len(self):
            raise IndexError("Index out of range")

        with self._lock:
            if i in self.cache:
                self.cache.move_to_end(i)
                return self.cache[i]

        part = self.splitter._chunks[i]
        audio = self.splitter._cut_segment(part["start"], part["end"])

        if self.max_cache:
            with self._lock:
                self.cache[i] = audio
                self.cache.move_to_end(i)

                while len(self.cache) > self.max_cache:
                    self.cache.popitem(last=False)

        return audio

    def __iter__(self):
        for i in range(len(self)):
            yield self[i]

    def release(self, i):
        with self._lock:
            self.cache.pop(i, None)

    def clear(self):
        with self._lock:
            self.cache.clear()