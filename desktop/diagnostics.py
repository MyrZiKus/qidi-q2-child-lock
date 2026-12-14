"""Fixed, non-identifying report shared by the console and Windows clients."""

import ipaddress
import json
import re

PREFIX = "Q2-REPORT "
# Wire data contains only known codes and bounded version strings.
# Never show arbitrary command output, hostnames, file paths or device names.
FIELDS = {
    "pin": ("PIN на Q2", "PIN on Q2"),
    "firmware": ("Прошивка Q2", "Q2 firmware"),
    "expected": ("Версия в профиле", "Profile firmware"),
    "language": ("Язык экрана Q2", "Q2 screen language"),
    "profile": ("Профиль", "Profile"),
    "files": ("Файлы локера", "Program files"),
    "settings": ("Настройки", "Settings"),
    "guard": ("Служба локера", "Lock service"),
    "startup": ("Автозапуск", "Startup"),
    "backup": ("Копия программы", "Program backup"),
    "pending": ("Незавершённая замена", "Pending replacement"),
    "client": ("Клиент QIDI", "QIDI client"),
    "moonraker": ("Служба Moonraker", "Moonraker service"),
    "klipper": ("Служба Klipper", "Klipper service"),
    "touch": ("Сенсор Goodix", "Goodix touch"),
    "display": ("Экран 480 × 272", "Display 480 × 272"),
    "arch": ("Архитектура", "Architecture"),
    "kernel": ("Ядро Linux", "Linux kernel"),
    "python": ("Python", "Python"),
}
VALUES = {
    "configured": ("задан", "set"),
    "unset": ("не задан", "not set"),
    "unknown": ("неизвестно", "unknown"),
    "ru": ("русский", "Russian"),
    "en": ("английский", "English"),
    "legacy_ru": ("русский (старая версия)", "Russian (legacy version)"),
    "fallback": ("неизвестный язык, выбран русский", "invalid setting, using Russian"),
    "absent": ("нет", "absent"),
    "partial": ("неполная установка", "incomplete installation"),
    "unsafe": ("проверка не пройдена", "check failed"),
    "same": ("совпадают с пакетом", "match package"),
    "other": ("отличаются от пакета", "differ from package"),
    "valid": ("проверено", "validated"),
    "found": ("обнаружен", "detected"),
    "mismatch": ("другая прошивка", "firmware mismatch"),
    "unverified": ("без подтверждений", "unverified"),
    "qualifying": ("проверки не завершены", "checks in progress"),
    "matched": ("версия и поля верны", "version and fields valid"),
    "active": ("работает", "active"),
    "inactive": ("остановлена", "inactive"),
    "failed": ("сбой", "failed"),
    "enabled": ("включён", "enabled"),
    "disabled": ("выключен", "disabled"),
    "aarch64": ("ARM64", "ARM64"),
    "unsupported": ("не поддерживается", "unsupported"),
}
UNITS = ("active", "inactive", "failed", "absent")
OPTIONS = {
    "pin": ("configured", "unset"),
    "files": ("absent", "partial", "unsafe", "same", "other"),
    "language": ("absent", "ru", "en", "legacy_ru", "fallback"),
    "profile": ("absent", "unsafe", "mismatch", "unverified", "qualifying", "matched"),
    "startup": ("absent", "enabled", "disabled"),
    "arch": ("aarch64", "unsupported"),
    **dict.fromkeys(("settings", "backup", "pending"), ("absent", "valid", "unsafe")),
    **dict.fromkeys(("guard", "client", "moonraker", "klipper"), UNITS),
    **dict.fromkeys(("touch", "display"), ("found", "absent", "unsupported")),
}
FIRMWARE = r"[0-9][0-9A-Za-z.+:~-]{1,63}"
VERSIONS = {
    "firmware": FIRMWARE,
    "expected": FIRMWARE,
    "kernel": r"[0-9]{1,2}\.[0-9]{1,3}\.[0-9]{1,4}",
    "python": r"3\.[0-9]{1,2}\.[0-9]{1,3}",
}
GUIDANCE = {
    "language": (
        "Настройка языка повреждена. Экран на русском. Выберите язык заново в установщике.",
        "Invalid language setting. The screen uses Russian. Set the screen language again in setup.",
    ),
    "qualifying": (
        "Завершите аппаратные проверки перед включением локера.",
        "Complete the hardware checks before enabling Child Lock.",
    ),
    "damaged": (
        "Копия для восстановления повреждена. Оставьте службу выключенной и проверьте установку.",
        "Recovery copy invalid. Leave the service disabled and inspect the installation.",
    ),
    "pending": (
        "Замена не завершена. Проверьте копию перед восстановлением через «Версии».",
        "Replacement incomplete. Check the pending backup before recovery in Versions.",
    ),
    "mismatch": (
        "Прошивка отличается от профиля. Перед включением повторите аппаратные проверки.",
        "Firmware differs from the profile. Repeat hardware checks before enabling.",
    ),
    "inspect": (
        "Нужна проверка установки. Сверьте файлы и состояние служб перед изменениями.",
        "Inspect the installation. Review files and service states before making changes.",
    ),
    "absent": (
        "Файлы локера не найдены. Проверьте совместимость перед установкой.",
        "No program files found. Check compatibility before installing.",
    ),
    "unknown": (
        "Часть сведений недоступна. Состояние блокировки не подтверждено.",
        "Some details are unavailable. Lock state is unconfirmed.",
    ),
    "info": (
        "Отчёт собран. Он не подтверждает блокировку экрана или совместимость оборудования.",
        "Report collected. Screen lock and hardware compatibility remain unverified.",
    ),
}


def firmware_version(value):
    return isinstance(value, str) and bool(re.fullmatch(FIRMWARE, value))


def allowed(key, value):
    if not isinstance(value, str):
        return False
    if value == "unknown":
        return True
    if key in ("firmware", "expected"):
        if not firmware_version(value):
            return False
        # Older Python 3.9 releases accept padded Q2 versions as IPv4 addresses.
        if re.fullmatch(r"0[0-9](?:\.[0-9]{2}){3}", value):
            return True
        try:
            ipaddress.ip_address(re.split(r"[-+~]", value, maxsplit=1)[0])
        except ValueError:
            return True
        return False
    if key in VERSIONS:
        return bool(re.fullmatch(VERSIONS[key], value))
    return value in OPTIONS[key]


def parse(log):
    lines = [line[len(PREFIX) :] for line in log.splitlines() if line.startswith(PREFIX)]
    if len(lines) != 1 or len(lines[0]) > 2048:
        raise ValueError("Missing or duplicate report")
    report = json.loads(lines[0])
    if (
        not isinstance(report, dict)
        or report.keys() != FIELDS.keys()
        or not all(allowed(k, v) for k, v in report.items())
    ):
        raise ValueError("Invalid report")
    return report


def panel_action(report):
    """Offer only a step that applies to this installation."""
    if (
        report["files"] != "same"
        or report["pending"] != "absent"
        or report["guard"] != "inactive"
        or report["startup"] not in ("enabled", "disabled")
    ):
        return None
    if report["pin"] == "unset" and report["startup"] == "disabled":
        return "set_pin"
    if report["pin"] == "configured" and report["profile"] in (
        "absent",
        "unverified",
        "qualifying",
        "mismatch",
    ):
        return "hardware"
    return None


def guidance(report):
    if report["pending"] == "unsafe":
        return "damaged"
    if report["pending"] == "valid" and report["files"] in ("same", "other"):
        return "pending"
    if report["profile"] == "mismatch":
        return "mismatch"
    if (
        any(value in ("unsafe", "partial", "failed", "unsupported") for value in report.values())
        or any(report[k] in ("inactive", "absent") for k in ("client", "moonraker", "klipper"))
        or (
            report["guard"] != "unknown"
            and (report["files"] == "absent") != (report["guard"] == "absent")
        )
        or (report["guard"] == "active" and report["profile"] in ("absent", "unverified"))
        or (
            (report["guard"] == "active" or report["startup"] == "enabled")
            and report["settings"] == "absent"
        )
    ):
        return "inspect"
    if report["files"] == "absent":
        return "absent"
    if report["profile"] == "qualifying" or (
        report["startup"] == "enabled" and report["profile"] in ("absent", "unverified")
    ):
        return "qualifying"
    if report["language"] == "fallback":
        return "language"
    if any(v == "unknown" for k, v in report.items() if k != "expected"):
        return "unknown"
    return "info"


def rows(report, lang):
    for key, label in FIELDS.items():
        value = report[key]
        if not allowed(key, value):
            raise ValueError("Invalid report field")
        text = VALUES[value][lang] if value in VALUES else value
        yield f"{label[lang]:<22} {text}"


def render(report, lang):
    title = ("QIDI Q2 Child Lock · Диагностика", "QIDI Q2 Child Lock - Diagnostics")[lang]
    return "\n".join([title, "", *rows(report, lang), "", GUIDANCE[guidance(report)][lang]])
