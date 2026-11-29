"""Thread-safe team editing holds; never block another team's render."""

from contextlib import contextmanager
from pathlib import Path
from threading import RLock
from uuid import uuid4


class TeamHeld(ValueError):
    pass


class ProductionControl:
    def __init__(self):
        self.lock = RLock()
        self.states = {}

    @staticmethod
    def source(path):
        return str(Path(path).resolve())

    def hold(self, source, token=None):
        source = self.source(source)
        with self.lock:
            epoch, _ = self.states.get(source, (0, None))
            token = token or uuid4().hex
            self.states[source] = (epoch + 1, token)
            return token

    def release(self, source, token):
        source = self.source(source)
        with self.lock:
            epoch, held = self.states.get(source, (0, None))
            if token == held:
                self.states[source] = (epoch + 1, None)

    def state(self, source):
        with self.lock:
            return self.states.get(self.source(source), (0, None))

    @contextmanager
    def publication(self, source, epoch, editor=None):
        # A hold cannot begin halfway through the final rename/receipt. Decoding
        # and rendering happen outside this short publication boundary.
        with self.lock:
            current, held = self.state(source)
            if current != epoch or held is not None and held != editor:
                raise TeamHeld('Team is being edited; automatic delivery is held.')
            yield
