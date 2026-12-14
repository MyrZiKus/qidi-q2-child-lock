"""PINs never enter argv, IPC, environment or log messages."""

import getpass
import logging
import os
import socket
import sys
import warnings

from . import config

COMMANDS = (
    "lock",
    "unlock",
    "status",
    "enable",
    "disable",
    "set-pin",
    "set-timeout",
    "daemon",
    "check-profile",
    "probe",
    "poc",
    "display-test",
    "local-test",
)


def pin_prompt():
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        pin = getpass.getpass("New PIN (4 digits): ")
        if pin != getpass.getpass("Repeat PIN: "):
            raise ValueError("Mismatch")
        return pin


def control(cmd):
    from .runtime import SOCKET

    with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as sock:
        sock.settimeout(2)
        sock.connect(SOCKET)
        sock.sendall(cmd.encode("ascii"))
        reply = sock.recv(32)
        if reply not in (b"open", b"locked", b"draining", b"refused"):
            raise OSError("Bad response")
        return reply.decode("ascii")


def execute(args):
    cmd = args[0]
    if cmd == "check-profile":
        from .runtime import platform_check

        # ExecCondition skips a boot with an unfinished profile before opening
        # the input device. The daemon repeats validation under its own lock.
        config.profile(config.read(config.PROFILE), platform_check(), "daemon")
        config.validate(config.read(config.CONFIG))
        return 0
    if cmd in ("poc", "display-test", "local-test", "daemon", "probe"):
        from .runtime import TrialCancelled, TrialTimeout, run

        try:
            run(cmd)
        except TrialCancelled:
            logging.warning("Trial cancelled")
            return 130
        except TrialTimeout:
            logging.warning("Trial timed out before normal release")
            return 124
        return 0
    if cmd in ("lock", "unlock", "status"):
        if cmd == "status":
            cfg = config.validate(config.read(config.CONFIG))
            print(
                "auto=%s timeout=%ds configured=%s"
                % (cfg["auto"], cfg["timeout"], bool(cfg["digest"]))
            )
        result = control(cmd)
        print(result)
        return int(result == "refused")
    cfg = (
        config.validate(config.read(config.CONFIG))
        if config.CONFIG.exists()
        else config.DEFAULT.copy()
    )
    if cmd == "set-pin":
        cfg = config.change_pin(cfg, pin_prompt())
    elif cmd == "set-timeout":
        cfg["timeout"] = int(args[1])
    else:
        cfg["auto"] = cmd == "enable"
    config.write(cfg)
    print("Saved")
    return 0


def main():
    if sys.argv[1:] in (["--help"], ["-h"]):
        print("Usage: qidi-child-lock {" + "|".join(COMMANDS) + "} [seconds for set-timeout]")
        return 0
    args = sys.argv[1:]
    if not args or args[0] not in COMMANDS or len(args) != (2 if args[0] == "set-timeout" else 1):
        print("Invalid arguments. See --help.", file=sys.stderr)
        return 2
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        if os.geteuid() != 0:
            raise PermissionError()
        os.umask(0o077)
        import resource

        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        return execute(args)
    except (Exception, KeyboardInterrupt) as error:
        logging.error(
            "Operation failed (%s). Check service, permissions, profile and idle status.",
            type(error).__name__,
        )
        return 1


if __name__ == "__main__":
    sys.exit(main())
