"""Desktop entry point for Windows, Linux and macOS. Uses the system OpenSSH client."""

import argparse
import hashlib
import json
import re
import secrets
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = (
    Path(sys._MEIPASS).resolve()
    if getattr(sys, "frozen", False)
    else Path(__file__).resolve().parents[1]
)


def read_version(root):
    path = root / "VERSION"
    if path.is_symlink() or path.resolve() != root.resolve() / "VERSION":
        raise ValueError("Unexpected version path")
    version = path.read_text(encoding="ascii").rstrip("\r\n")
    number = r"(?:0|[1-9][0-9]*)"
    if len(version) > 32 or not re.fullmatch(
        rf"{number}\.{number}\.{number}(?:(?:a|b|rc){number})?", version
    ):
        raise ValueError("Invalid release version")
    return version


VERSION = read_version(ROOT)
ARCHIVE_NAME = f"qidi-q2-child-lock-{VERSION}"
WINDOWS_NAME = f"QidiChildLock-{VERSION}-Windows"
MODULES = (ROOT / "config/modules.txt").read_text(encoding="ascii").splitlines()
if (
    len(MODULES) != len(set(MODULES))
    or not {"config", "__init__"}.issubset(MODULES)
    or not all(re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_]{0,62}", name) for name in MODULES)
):
    raise ValueError("Invalid module manifest")
FILES = (
    "config/modules.txt",
    "desktop/recovery.py",
    "desktop/firmware.py",
    "desktop/qualification.py",
    "desktop/diagnostics.py",
    "desktop/inspection.py",
    "desktop/maintenance.py",
    "scripts/diagnose.sh",
    "scripts/install.sh",
    "scripts/uninstall.sh",
    "scripts/qidi-child-lock",
    "service/qidi-child-lock.service",
    "config/profile.example.json",
    "config/profile.stop.example.json",
    *(f"src/qidi_child_lock/{module}.py" for module in MODULES),
)
ACTIONS = ("preview", "diagnose", "check", "install", "remove", "update", "rollback", "language")
LANGUAGES = ("ru", "en")
SCREEN_ACTIONS = ("preview", "install", "language")

# Keep the console language independent of the screen and the SSH command names.
TEXT = {
    "preview": ("Предпросмотр без подключения", "Offline preview"),
    "diagnose": ("Отчёт диагностики", "Diagnostic report"),
    "check": ("Проверить экран и сенсор", "Check display and touch capabilities"),
    "install": ("Установить без запуска", "Install inactive"),
    "remove": ("Удалить вместе с PIN и копиями", "Remove including PIN and backups"),
    "update": ("Обновить отключённую программу", "Update inactive installation"),
    "rollback": ("Вернуть предыдущую версию", "Roll back to previous files"),
    "language": ("Изменить язык экрана на Q2", "Change the installed Q2 screen language"),
    "title": (
        "QIDI Q2 Child Lock / экспериментальная установка без запуска",
        "QIDI Q2 Child Lock / experimental · inactive install",
    ),
    "action": ("Действие", "Action"),
    "options": ("Параметры", "Options"),
    "help": ("Показать справку", "Show this help"),
    "version": ("Показать версию", "Show the version"),
    "cli": ("Открыть консольное меню в Windows", "Open the console menu on Windows"),
    "host": ("IPv4-адрес или имя принтера", "Printer IPv4 address or host name"),
    "user": ("Пользователь SSH", "SSH user"),
    "port": ("Порт SSH", "SSH port"),
    "console": (
        "Язык меню, справки и отчёта (по умолчанию en)",
        "Menu, help and report language (default en)",
    ),
    "screen": ("Язык экрана Q2", "Q2 screen language"),
    "screen_help": (
        "Язык экрана Q2 для preview и install (по умолчанию ru). Обязателен для language",
        "Q2 screen language for preview and install (default ru). Required for language",
    ),
    "stop_help": (
        "Добавить «Стоп» с удержанием две секунды только при печати (preview или install)",
        "Add a printing-only STOP with a two-second hold (preview or install)",
    ),
    "stop_question": (
        "Добавить «Стоп» только при печати (удержание две секунды)? [д/Н] ",
        "Include STOP only while printing (two-second hold)? [y/N] ",
    ),
    "stop_error": (
        "--with-stop доступен только для preview и install",
        "--with-stop is only for preview or install",
    ),
    "screen_error": (
        "--screen-language доступен только для preview, install и language",
        "--screen-language is only for preview, install or language",
    ),
    "need_screen": (
        "Для language укажите --screen-language ru или en",
        "Specify --screen-language ru or en for language",
    ),
    "invalid_language": ("Выберите ru или en", "Choose ru or en"),
    "invalid_action": ("Недопустимое действие", "Invalid installation action"),
    "invalid_host": (
        "Введите только имя DNS или IPv4-адрес",
        "Enter only a DNS name or IPv4 address",
    ),
    "invalid_user": ("Недопустимое имя пользователя SSH", "Invalid SSH user"),
    "invalid_port": ("Недопустимый порт SSH", "Invalid SSH port"),
    "ssh_missing": ("Установите клиент OpenSSH", "Install the OpenSSH client first"),
    "ssh": (
        "OpenSSH может запросить пароль дважды. sudo может запросить отдельный пароль.",
        "OpenSSH may prompt twice. sudo may also prompt.",
    ),
    "select": ("Выберите номер [1] ", "Select [1] "),
    "idle": (
        "Оставайтесь у остывшего Q2 в состоянии простоя. Исключите удалённый запуск. "
        "Не выполняйте действие во время задания.",
        "Use a cold, idle, supervised Q2. Prevent remote starts. Never run during a job.",
    ),
    "remove_warning": (
        "Будут удалены служба, локальный профиль, данные проверки PIN и резервные копии.",
        "Removes the service, local profile, PIN verifier and backups.",
    ),
    "inactive": (
        "Служба должна быть остановлена, автозапуск выключен.",
        "The service must be stopped and disabled.",
    ),
    "replace_warning": (
        "PIN и тайм-аут сохранятся. Проверки оборудования придётся повторить. "
        "Обновление заменит предыдущую копию, успешный откат удалит её.",
        "Keep current PIN and delay. Reset hardware approvals. "
        "Update replaces the previous backup. Successful rollback consumes it.",
    ),
    "rollback_language": (
        "При откате на версию без выбора языка настройка языка сбросится.",
        "Rolling back to a Russian-only version clears the language preference.",
    ),
    "install_standard": (
        "Установка без запуска. Обычный экран без «Стоп».",
        "Install inactive with the standard screen without STOP.",
    ),
    "install_stop": (
        "Установка без запуска. Во время печати удержание «Стоп» две секунды "
        "отправит запрос экстренной остановки без PIN.",
        "Install inactive. During printing a two-second STOP hold requests "
        "an emergency stop without a PIN.",
    ),
    "confirm": (
        "Введите {phrase} для продолжения на {target} ",
        "Type {phrase} to proceed on {target} ",
    ),
    "cancel": ("Отменено до подключения.", "Cancelled before connection."),
    "interrupted": ("Отменено.", "Cancelled."),
    "remote_error": (
        "Сбой SSH или операции на принтере (код {code}). Проверьте ключ хоста и сообщения выше.",
        "SSH or remote operation failed (exit {code}). Check the host key and the messages above.",
    ),
}


def text(language, key, **values):
    return TEXT[key][LANGUAGES.index(language)].format(**values)


def bundle(root=ROOT):
    data = {}
    for name in FILES:
        path = root / name
        if path.is_symlink() or path.resolve() != root.resolve() / name:
            raise ValueError(f"Unexpected link in package: {name}")
        data[name] = path.read_text(encoding="utf-8")
    return json.dumps(data, sort_keys=True, ensure_ascii=True).encode("ascii")


def destination(host, user, port, language="en"):
    if not re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_-]{0,31}", user):
        raise ValueError(text(language, "invalid_user"))
    if len(host) > 253 or not all(
        re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", label)
        for label in host.split(".")
    ):
        raise ValueError(text(language, "invalid_host"))
    if not 1 <= port <= 65535:
        raise ValueError(text(language, "invalid_port"))
    return f"{user}@{host}"


def deploy(host, user, port, action, with_stop=False, *, screen_language=None, language="en"):
    if language not in LANGUAGES:
        raise ValueError("Invalid console language")
    target = destination(host, user, port, language)
    extra = []
    if screen_language is not None:
        if screen_language not in LANGUAGES or action not in ("install", "language"):
            raise ValueError(text(language, "screen_error"))
        extra.append("screen=" + screen_language)
    elif action == "language":
        raise ValueError(text(language, "need_screen"))
    if language != "en":
        extra.append("lang=" + language)
    if action not in ACTIONS[1:] or (with_stop and action != "install"):
        raise ValueError(text(language, "invalid_action"))
    ssh = shutil.which("ssh")
    if not ssh:
        raise ValueError(text(language, "ssh_missing"))
    options = [
        ssh,
        "-o",
        "StrictHostKeyChecking=yes",
        "-o",
        "ConnectTimeout=10",
        "-o",
        "ClearAllForwardings=yes",
        "-o",
        "ForwardAgent=no",
        "-p",
        str(port),
    ]
    payload = bundle()
    digest = hashlib.sha256(payload).hexdigest()
    runner = (ROOT / "desktop" / "on_q2.py").read_text(encoding="utf-8")
    path = "/tmp/q2-child-lock-" + secrets.token_hex(16)
    variant = "stop" if with_stop else "standard"
    # The unprivileged shell opens the file. The privileged helper verifies
    # every byte before unpacking it in a separate private directory.
    command = shlex.join(["/usr/bin/python3", "-IB", "-c", runner, digest, action, variant, *extra])
    upload = f"umask 077; set -C; cat > {path}"
    run = f"trap 'rm -f -- {path}' EXIT; sudo -- {command} < {path}"
    print(text(language, action), "·", text(language, "ssh"), flush=True)
    subprocess.run([*options, "-T", target, upload], input=payload, check=True)
    subprocess.run([*options, "-t", target, run], check=True)


class RussianHelp(argparse.RawDescriptionHelpFormatter):
    def add_usage(self, usage, actions, groups, prefix=None):
        super().add_usage(usage, actions, groups, "Запуск  ")


def parser_for(language):
    def label(key):
        return text(language, key)

    parser = argparse.ArgumentParser(
        description=label("title"),
        formatter_class=RussianHelp if language == "ru" else argparse.RawDescriptionHelpFormatter,
        add_help=False,
        allow_abbrev=False,
        epilog="\n".join(f"{action}  {label(action)}" for action in ACTIONS),
    )
    group = parser.add_argument_group(label("options"))
    group.add_argument("-h", "--help", action="help", help=label("help"))
    group.add_argument(
        "--version",
        action="version",
        version=f"QIDI Q2 Child Lock {VERSION}",
        help=label("version"),
    )
    group.add_argument("action", nargs="?", choices=ACTIONS, metavar=label("action"))
    group.add_argument("--cli", action="store_true", help=label("cli"))
    group.add_argument("--host", help=label("host"))
    group.add_argument("--user", default="mks", help=label("user"))
    group.add_argument("--port", default=22, type=int, help=label("port"))
    group.add_argument("--with-stop", action="store_true", help=label("stop_help"))
    group.add_argument("--language", choices=LANGUAGES, help=label("console"))
    group.add_argument("--screen-language", choices=LANGUAGES, help=label("screen_help"))
    return parser


def menu(language):
    while True:
        for index, key in enumerate(ACTIONS, 1):
            print(index, text(language, key))
        print("ru / en  Язык меню / Menu language")
        answer = input(text(language, "select")).strip().lower() or "1"
        if answer in LANGUAGES:
            language = answer
        elif answer in {str(i) for i in range(1, len(ACTIONS) + 1)}:
            return language, ACTIONS[int(answer) - 1]
        else:
            raise ValueError(text(language, "invalid_action"))


def run(args, language, interactive):
    def label(key):
        return text(language, key)

    if args.with_stop and args.action not in ("preview", "install"):
        raise ValueError(label("stop_error"))
    if args.screen_language and args.action not in SCREEN_ACTIONS:
        raise ValueError(label("screen_error"))
    if interactive and args.action in SCREEN_ACTIONS and not args.screen_language:
        default = "" if args.action == "language" else "ru"
        prompt = " (ru/en) " if not default else " (ru/en) [ru] "
        args.screen_language = input(label("screen") + prompt).strip().lower() or default
        if args.screen_language not in LANGUAGES:
            raise ValueError(label("invalid_language"))
    if interactive and args.action in ("preview", "install") and not args.with_stop:
        args.with_stop = input(label("stop_question")).strip().lower() in ("y", "д")
    if args.action == "language" and not args.screen_language:
        raise ValueError(label("need_screen"))
    if args.action == "preview":
        command = [sys.executable, str(ROOT / "demo/preview.pyw")]
        if args.with_stop:
            command.append("--with-stop")
        if args.language or interactive:
            command.extend(["--language", language])
        if args.screen_language:
            command.extend(["--screen-language", args.screen_language])
        return subprocess.call(command)
    host = args.host or input(label("host") + " ").strip()
    if interactive:
        args.user = input(f"{label('user')} [{args.user}] ").strip() or args.user
    target = destination(host, args.user, args.port, language)
    if args.action != "diagnose":
        print(label("idle"))
        if args.action == "remove":
            print(label("remove_warning"))
        if args.action in ("update", "rollback", "language"):
            print(label("inactive"))
        if args.action in ("update", "rollback"):
            print(label("replace_warning"))
        if args.action == "rollback":
            print(label("rollback_language"))
        if args.action == "install":
            print(label("install_stop" if args.with_stop else "install_standard"))
        if args.action in ("install", "language"):
            print(label("screen"), (args.screen_language or "ru").upper())
        phrase = args.action.upper()
        if input(text(language, "confirm", phrase=phrase, target=target)).strip() != phrase:
            print(label("cancel"))
            return 2
    options = {}
    if args.screen_language:
        options["screen_language"] = args.screen_language
    if language != "en":
        options["language"] = language
    deploy(host, args.user, args.port, args.action, args.with_stop, **options)
    return 0


def main(argv=None):
    if sys.version_info < (3, 9):
        sys.exit("Install Python 3.9 or later.")
    # Resolve the UI language before argparse handles --help, in either order.
    selector = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    selector.add_argument("--language", choices=LANGUAGES, default="en")
    language = selector.parse_known_args(argv)[0].language
    parser = parser_for(language)
    args = parser.parse_args(argv)
    interactive = args.action is None
    try:
        if interactive:
            language, args.action = menu(language)
        return run(args, language, interactive)
    except ValueError as error:
        parser_for(language).error(str(error))
    except subprocess.CalledProcessError as error:
        sys.exit(text(language, "remote_error", code=error.returncode))
    except OSError as error:
        sys.exit(str(error))
    except (EOFError, KeyboardInterrupt):
        sys.exit(text(language, "interrupted"))


if __name__ == "__main__":
    sys.exit(main())
