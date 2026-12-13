"""The evdev owner has no DRM descriptors and performs no rendering or PIN work."""

import json
import signal
import socket
import subprocess
import sys
import time
from contextlib import closing
from pathlib import Path

from .safety import MAX_AGE
from .touch import ContactActive, Frames, Touch

PACKET = 16384
RPC_TIMEOUT = 0.15


def _send(sock, data):
    raw = json.dumps(data, separators=(",", ":"), allow_nan=False).encode("ascii")
    if len(raw) >= PACKET or sock.send(raw) != len(raw):
        raise OSError("Input message failed")


def _recv(sock):
    raw = sock.recv(PACKET)
    if not raw or len(raw) >= PACKET:
        raise OSError("Input owner disconnected")
    return json.loads(raw)


def _arm(stamp, previous):
    # Both local heartbeats and cold-idle samples expire at their source.
    now = time.monotonic()
    if not 0 <= now - stamp < MAX_AGE or (
        previous is not None and (stamp <= previous or now >= previous + MAX_AGE)
    ):
        raise TimeoutError("Expired input permission")
    signal.setitimer(signal.ITIMER_REAL, MAX_AGE - (now - stamp))


def serve(sock, device):
    # Default disposition terminates this process without waiting for Python
    # to resume from an ioctl. The kernel drops the last evdev reference.
    signal.signal(signal.SIGALRM, signal.SIG_DFL)
    signal.pthread_sigmask(signal.SIG_UNBLOCK, {signal.SIGALRM})
    stamp = None
    try:
        _send(sock, "ready")
        while True:
            cmd, sample = _recv(sock)
            result = None
            if cmd == "grab" and stamp is None:
                _arm(sample, None)
                try:
                    device.grab()
                except ContactActive:
                    signal.setitimer(signal.ITIMER_REAL, 0)
                    result = "busy"
                else:
                    stamp = sample
                    frames = device.frames
                    result = [frames.slot, frames.xy]
            elif cmd == "renew" and stamp is not None:
                _arm(sample, stamp)
                stamp = sample
            elif cmd == "release":
                device.release()
                signal.setitimer(signal.ITIMER_REAL, 0)
                stamp = None
            elif cmd == "read":
                result = device.read()
            elif cmd == "clear":
                result = device.clear()
            elif cmd == "pending":
                result = device.pending()
            elif cmd == "quit":
                return
            else:
                raise ValueError("Invalid input operation")
            _send(sock, result)
    finally:
        device.close()
        signal.setitimer(signal.ITIMER_REAL, 0)


def main():
    try:
        with socket.socket(fileno=0) as sock:
            serve(sock, Touch())
    except Exception:
        # Never include raw device messages or input data in diagnostics.
        sys.exit(1)


class InputOwner:
    """One private sequenced socket. Only the child opens the touch device."""

    def __init__(self):
        self.frames = None
        self.sock, child = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        self.process = None
        try:
            with child:
                self.process = subprocess.Popen(
                    [
                        sys.executable,
                        "-IB",
                        "-c",
                        "import sys; sys.path.insert(0,sys.argv[1]); "
                        "from qidi_child_lock.owner import main; main()",
                        str(Path(__file__).resolve().parents[1]),
                    ],
                    stdin=child,
                    close_fds=True,
                    start_new_session=True,
                )
            self.sock.settimeout(3)
            if _recv(self.sock) != "ready":
                raise OSError("Input owner failed to start")
            self.sock.settimeout(RPC_TIMEOUT)
        except BaseException:
            self.close()
            raise

    def _call(self, cmd, stamp=None):
        try:
            _send(self.sock, [cmd, stamp])
            return _recv(self.sock)
        except BaseException:
            # Never reuse a socket after an ambiguous or timed-out operation.
            self.sock.close()
            if self.process is not None:
                self.process.kill()
            raise

    def grab(self, stamp):
        reply = self._call("grab", stamp)
        if reply == "busy":
            raise ContactActive()
        try:
            slot, points = reply
            self.frames = Frames(slot, *zip(*points))
        except BaseException:
            self._call("release")
            raise

    def renew(self, stamp):
        self._call("renew", stamp)

    def read(self):
        return self._call("read")

    def pending(self):
        return self._call("pending")

    def clear(self):
        f = self.frames
        return not (f.live or f.button or f.partial) and self._call("clear")

    def release(self):
        if self.frames is not None and self.sock.fileno() >= 0:
            self._call("release")
        self.frames = None

    def close(self):
        with closing(self.sock):
            if self.process is None:
                return
            if self.sock.fileno() >= 0:
                try:
                    _send(self.sock, ["quit", None])
                except OSError:
                    pass
            try:
                self.process.wait(timeout=RPC_TIMEOUT)
            except subprocess.TimeoutExpired:
                self.process.kill()
                try:
                    self.process.wait(timeout=RPC_TIMEOUT)
                except subprocess.TimeoutExpired:
                    pass  # An uninterruptible kernel wait cannot be bounded here.
