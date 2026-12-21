"""Download album art, shrink it to matrix size, keep the last N=50 in memory.
Nothing is written to disk, so there's no SD card wear and nothing to clean up."""
from collections import OrderedDict
from io import BytesIO

import requests
from PIL import Image


class ArtCache:
    def __init__(self, size=(16, 16), max_items=50):
        self.size = size
        self.max_items = max_items
        self._cache = OrderedDict()

    def get(self, url):
        if not url:
            return None
        if url in self._cache:
            self._cache.move_to_end(url)  # mark as recently used
            return self._cache[url]
        try:
            r = requests.get(url, timeout=10)
            r.raise_for_status()
            img = Image.open(BytesIO(r.content)).convert("RGB")
            img = img.resize(self.size, Image.Resampling.LANCZOS)
        except Exception as e:
            print(f"[art] couldn't load album art: {e}")
            return None
        self._cache[url] = img
        while len(self._cache) > self.max_items:
            self._cache.popitem(last=False)  # drop the oldest
        return img