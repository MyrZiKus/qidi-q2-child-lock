"""Child-side file lock for the isolated process tests. No printer devices."""

import fcntl
import sys
from pathlib import Path

from qidi_child_lock import owner
from qidi_child_lock.touch import Frames


class FileDevice:
    def __init__(self):
        self.stream = Path(sys.argv[3]).open()
        self.frames = Frames(0, [3, 4], [5, 6])

    def grab(self):
        fcntl.flock(self.stream, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def read(self):
        return []

    def clear(self):
        return True

    def pending(self):
        return False

    def release(self):
        fcntl.flock(self.stream, fcntl.LOCK_UN)

    def close(self):
        self.stream.close()


if __name__ == "__main__":
    owner.Touch = FileDevice
    owner.main()
