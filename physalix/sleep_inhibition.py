"""Inhibition temporaire de la veille système pendant une acquisition."""

from __future__ import annotations

import ctypes
import sys
import threading


ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001


class SleepInhibitor:
    """Appeler SetThreadExecutionState de façon légère et idempotente."""

    def __init__(self, api=None):
        if api is None and sys.platform == "win32":
            api = ctypes.windll.kernel32.SetThreadExecutionState
        self._api = api
        self._owner_thread: int | None = None
        self.active = False
        self.error = ""

    def acquire(self) -> bool:
        if self.active:
            return self._owner_thread == threading.get_ident()
        self.error = ""
        if self._api is None:
            return False
        try:
            result = self._api(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)
        except (AttributeError, OSError) as error:
            self.error = str(error)
            return False
        if not result:
            self.error = "SetThreadExecutionState a échoué."
            return False
        self._owner_thread = threading.get_ident()
        self.active = True
        return True

    def release(self) -> bool:
        if not self.active:
            return True
        if self._owner_thread != threading.get_ident():
            self.error = "La protection doit être libérée par son thread propriétaire."
            return False
        try:
            result = self._api(ES_CONTINUOUS)
        except (AttributeError, OSError) as error:
            self.error = str(error)
            return False
        if not result:
            self.error = "SetThreadExecutionState n'a pas pu libérer la protection."
            return False
        self.active = False
        self._owner_thread = None
        self.error = ""
        return True
