"""Slow estimates (the turnaround depth, the chance to get home) computed off
the request thread.

A request names a key and a function. If the key's answer is cached, it's
returned at once. Otherwise the job is queued and None comes back, so the
page can show "working" and ask again. One worker thread runs jobs, newest
first; older queued jobs are dropped, because only the current state's
answer matters to the page.
"""

import threading
from collections import OrderedDict


class Estimates:
    def __init__(self, keep: int = 64):
        self.lock = threading.Lock()
        self.cache: OrderedDict = OrderedDict()
        self.keep = keep
        self.pending: dict = {}
        self.running = None  # the key being computed now
        self.busy = False

    def get(self, key, fn):
        """The cached answer for key, or None after queueing fn to compute it."""
        with self.lock:
            if key in self.cache:
                self.cache.move_to_end(key)
                return self.cache[key]
            if key != self.running:
                # Newest request last; a key already queued keeps its first job.
                self.pending[key] = self.pending.pop(key, fn)
            if not self.busy:
                self.busy = True
                threading.Thread(target=self._work, daemon=True).start()
        return None

    def _work(self) -> None:
        while True:
            with self.lock:
                if not self.pending:
                    self.busy = False
                    return
                key = next(reversed(self.pending))
                fn = self.pending.pop(key)
                self.pending.clear()  # stale requests: the page has moved on
                self.running = key
            try:
                value = fn()
            except Exception as e:  # an estimate must never take the server down
                value = {"error": str(e)}
            with self.lock:
                self.running = None
                self.cache[key] = value
                while len(self.cache) > self.keep:
                    self.cache.popitem(last=False)
