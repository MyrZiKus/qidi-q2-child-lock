"""Installer text. The Q2 screen has its own language selector."""

TEXT = {
    "title": ("Установка", "Setup"),
    "preview": ("Предпросмотр", "Preview"),
    "screen_language": ("Язык экрана Q2", "Q2 screen language"),
    "language": ("Сменить язык на Q2", "Set language on Q2"),
    "language_question": (
        "Изменить только язык экрана Q2? Служба должна быть остановлена, а автозапуск выключен. PIN и тайм-аут сохранятся.",
        "Change only the Q2 screen language? Stop the service and disable startup first. The PIN and delay will stay the same.",
    ),
    "language_ok": (
        "Язык сохранён. Изменение вступит в силу при следующем запуске локера.",
        "Language saved. The change takes effect the next time Child Lock starts.",
    ),
    "language_update": (
        "Сначала обновите локер до версии с выбором языка.",
        "Update Child Lock to a version with screen language support first.",
    ),
    "offline": ("Без подключения", "Offline preview"),
    "printing": ("Печать", "Printing"),
    "keypad": ("Ввод PIN", "Keypad"),
    "variant": ("Вариант экрана", "Screen variant"),
    "standard": ("Стандартный", "Standard"),
    "stop": ("С кнопкой «Стоп»", "With STOP"),
    "standard_note": (
        "Во время блокировки штатные кнопки недоступны. На этом экране нет кнопки остановки.",
        "The lock blocks stock touchscreen controls. This screen has no stop button.",
    ),
    "stop_note": (
        "Удержание «Стоп» 2 секунды отправляет запрос на остановку печати без PIN. На паузе и при потере данных кнопка скрыта.",
        "During printing, hold STOP for 2 seconds to send a request without a PIN. Pause or lost data hides the button.",
    ),
    "connect": ("Подключение", "Connection"),
    "back": ("Вернуться к подключению", "Back to connection"),
    "options": ("Настройки", "Settings"),
    "versions": ("Версии", "Versions"),
    "firmware": ("Прошивка Q2", "Q2 firmware"),
    "before_fw": ("Перед сменой прошивки", "Before changing firmware"),
    "before_note": (
        "Сохраните защищённую копию на компьютере. Локер будет выключен. Установщик не меняет прошивку Q2.",
        "Save an encrypted copy on this computer. Child Lock will be disabled. Setup never changes Q2 firmware.",
    ),
    "prepare": ("Сохранить копию и отключить локер", "Back up and disable Child Lock"),
    "after_fw": ("После перезагрузки", "After restarting the printer"),
    "after_note": (
        "Проверьте принтер и сравните версии с копией. Для новой установки можно загрузить тайм-аут и вариант экрана. Новый PIN задайте отдельно.",
        "Check the printer and compare versions with the backup. For a fresh install, load the delay and screen variant, then set a new PIN.",
    ),
    "load_copy": ("Загрузить настройки", "Load preferences"),
    "compare_copy": ("Сравнить с копией", "Compare backup"),
    "copy_name": ("Копия настроек Q2", "Q2 preferences backup"),
    "previous_auto": ("Прежний режим автоблокировки", "Previous auto-lock setting"),
    "copy_password": (
        "Пароль копии, минимум 12 символов",
        "Backup passphrase, at least 12 characters",
    ),
    "copy_repeat": ("Повторите пароль копии", "Repeat the backup passphrase"),
    "copy_mismatch": (
        "Введите одинаковые пароли длиной от 12 символов.",
        "Enter matching passphrases of at least 12 characters.",
    ),
    "copy_exists": (
        "Файл уже существует. Выберите другое имя для новой копии.",
        "This file already exists. Choose a different name for the new backup.",
    ),
    "copy_failed": (
        "Не удалось создать и проверить копию. Выберите новое имя файла. Локер не изменён.",
        "Could not create and verify the backup. Use a new filename. Child Lock was left unchanged.",
    ),
    "copy_bad": (
        "Не удалось открыть копию. Проверьте файл и пароль.",
        "Cannot open the backup. Check the file and passphrase.",
    ),
    "copy_loaded": (
        "Тайм-аут, язык и вариант экрана загружены только в форму. При новой установке задайте PIN. Автоблокировка не включится автоматически.",
        "Delay, language and screen variant loaded into the form only. Set a PIN for a fresh install. Auto-lock will remain off.",
    ),
    "need_pin": (
        "Для переустановки по копии задайте новый PIN.",
        "Set a new PIN for a fresh install from backup.",
    ),
    "comparison": (
        "Слева данные из копии, справа — последний отчёт. Даже при совпадении повторите аппаратные проверки.",
        "Backup on the left, last report on the right. Repeat hardware checks even if all entries match.",
    ),
    "prepare_question": (
        "Сохранить копию без PIN, остановить Child Lock, отключить автозапуск и сбросить калибровку и аппаратные подтверждения? Экран останется без блокировки. Прошивка не изменится.",
        "Save a backup without the PIN, stop Child Lock, disable startup and reset calibration and hardware approvals? The screen will be unlocked. Firmware will stay unchanged.",
    ),
    "prepare_ok": (
        "Копия проверена. Локер и автозапуск выключены. Прошивка не менялась. После перезагрузки выполните диагностику.",
        "Backup verified. Child Lock and startup disabled. Firmware unchanged. Run diagnostics after reboot.",
    ),
    "panel_question": (
        "Блокировка отключена. Проверьте штатную панель на самом Q2. Изображение видно и сенсор отвечает?",
        "Child Lock is disabled. Check the stock panel on the Q2. Is the image visible and does touch respond?",
    ),
    "panel_unconfirmed": (
        "Локер отключён. Работа штатного экрана не подтверждена. Не начинайте обновление прошивки.",
        "Child Lock is disabled. Stock panel operation unconfirmed. Do not start a firmware update.",
    ),
    "prepare_changed": (
        "Состояние изменилось после создания копии. Повторите диагностику.",
        "State changed after backup. Run diagnostics again.",
    ),
    "prepare_invalid": (
        "Нельзя подтвердить параметры Q2. Проверьте отчёт диагностики.",
        "Cannot verify Q2 parameters. Review the diagnostic report.",
    ),
    "prepare_incomplete": (
        "Подготовка не подтверждена. Локер может быть отключён. Не обновляйте прошивку. Проверьте штатную панель и службу.",
        "Preparation unconfirmed. Child Lock may be disabled. Do not update firmware. Check the stock panel and service.",
    ),
    "fw_notice": (
        "После подготовки блокировка будет отключена.",
        "Preparation leaves Child Lock disabled.",
    ),
    "update": ("Обновить", "Update"),
    "rollback": ("Откатить", "Roll back"),
    "update_title": ("Обновление из пакета {}", "Update from package {}"),
    "update_note": (
        "Установщик проверит Q2 и сохранит копию программы на принтере. Сначала остановите службу и отключите автозапуск.",
        "Setup checks the Q2 and saves a backup on the printer. Stop the service and disable automatic startup first.",
    ),
    "rollback_title": ("Возврат к предыдущей версии", "Restore previous version"),
    "rollback_note": (
        "Откат вернёт программу и прежний профиль. Текущие PIN и тайм-аут сохранятся. После отката копия удаляется. Повторите аппаратные проверки.",
        "Restore the previous program and profile. Keep the current PIN and delay. Rollback consumes the backup. Repeat hardware checks.",
    ),
    "report": ("Отчёт", "Report"),
    "host": ("IP-адрес или имя принтера", "Printer IP or hostname"),
    "port": ("Порт", "Port"),
    "user": ("Пользователь", "Username"),
    "password": ("Пароль SSH", "SSH password"),
    "sudo": ("Пароль sudo, если отличается", "Sudo password, if different"),
    "credentials": (
        "Оставьте пароль SSH пустым для входа через SSH-агент или ключи из ~/.ssh. Пароли не сохраняются.",
        "Leave the SSH password blank to use an SSH agent or default keys in ~/.ssh. Passwords are never saved.",
    ),
    "diagnose": ("Сведения о принтере", "Printer details"),
    "save_report": ("Сохранить отчёт", "Save report"),
    "diagnose_unknown": (
        "Нет ответа по SSH. Состояние принтера неизвестно. Проверьте адрес и сеть.",
        "No SSH response. Printer state unknown. Check the address and network.",
    ),
    "save_error": (
        "Не удалось сохранить отчёт. Проверьте права на папку.",
        "Could not save report. Check folder permissions.",
    ),
    "invalid_report": (
        "Получен неполный или некорректный отчёт. Состояние принтера неизвестно.",
        "Report incomplete or invalid. Printer state unknown.",
    ),
    "check": ("Проверить совместимость", "Check compatibility"),
    "install": ("Установить", "Install"),
    "settings": ("Применить к установленной версии", "Apply to existing installation"),
    "remove": ("Удалить", "Remove"),
    "pin": ("Новый PIN", "New PIN"),
    "repeat": ("Повторите PIN", "Repeat PIN"),
    "timeout": ("Тайм-аут блокировки, с", "Auto-lock delay, seconds"),
    "pin_note": (
        "Введите 4 цифры или оставьте оба поля пустыми. При установке PIN можно задать позже. При изменении настроек пустые поля сохраняют прежний PIN.",
        "Enter 4 digits or leave both fields blank. You can set a PIN later. Blank fields preserve the PIN on an existing installation.",
    ),
    "delay_note": (
        "От 1 до 86 400 с. Пустое поле сохраняет текущий тайм-аут. При первой установке по умолчанию 60 с.",
        "1 to 86,400 seconds. Leave blank to keep the current delay or use 60 seconds on a fresh install.",
    ),
    "unchanged": ("без изменений", "unchanged"),
    "no_changes": ("Введите новый PIN или тайм-аут.", "Enter a new PIN or delay."),
    "inactive": (
        "После установки служба остаётся выключенной.",
        "The service stays disabled after installation.",
    ),
    "reenter": (
        "Перед новой операцией проверьте данные входа.",
        "Review your login details before the next operation.",
    ),
    "empty": (
        "Здесь появятся результаты проверки и установки.",
        "Check and installation results will appear here.",
    ),
    "busy": (
        "Выполняется операция. Дождитесь ответа принтера.",
        "Operation in progress. Waiting for the printer.",
    ),
    "wait": (
        "Дождитесь завершения операции перед выходом.",
        "Wait for the operation to finish before closing.",
    ),
    "confirm": ("Подтвердите действие", "Confirm action"),
    "cancel": ("Отмена", "Cancel"),
    "apply": ("Применить", "Apply"),
    "delay": ("Тайм-аут блокировки", "Auto-lock delay"),
    "seconds": ("{} с", "{} s"),
    "supervise": (
        "Убедитесь, что принтер остыл и простаивает (Idle). Оставайтесь рядом и исключите удалённый запуск печати.",
        "Make sure the printer is cold and idle.\nStay nearby and prevent remote starts.",
    ),
    "check_question": (
        "Проверить экран и сенсор без захвата управления?",
        "Probe the display and touch hardware without capturing input?",
    ),
    "install_question": (
        "Установить Child Lock на Q2?",
        "Install Child Lock on the Q2?",
    ),
    "settings_question": (
        "Применить настройки к выключенной службе? Новый PIN заменит предыдущий.",
        "Apply settings to the disabled service? A new PIN will replace the previous PIN.",
    ),
    "remove_question": (
        "Удалить Child Lock, профиль, PIN и резервные копии с принтера? Служба будет остановлена. Это действие нельзя отменить.",
        "Remove Child Lock, its profile, PIN and backups from the printer? The service will stop. This cannot be undone.",
    ),
    "update_question": (
        "Обновить Child Lock? Текущие файлы заменят предыдущую резервную копию. PIN и тайм-аут сохранятся. Аппаратные подтверждения и калибровка сбросятся. Служба останется выключенной.",
        "Update Child Lock? Current files will replace the previous backup. Keep the PIN and delay, reset hardware approvals and calibration, and leave the service disabled.",
    ),
    "rollback_question": (
        "Вернуть программу и профиль из копии на Q2? Текущие PIN и тайм-аут сохранятся. Аппаратные подтверждения сбросятся. После отката копия удалится. В версиях без выбора языка настройка языка сбросится. При незавершённой операции сначала восстановится исходное состояние. Служба останется выключенной.",
        "Restore the previous program and profile? Keep the current PIN and delay, reset hardware approvals and consume the backup. Restoring a Russian-only version clears the language preference. An interrupted operation restores its original state first. The service stays disabled.",
    ),
    "activation_note": (
        "Служба останется выключенной. Для включения нужны аппаратные проверки и согласие владельца.",
        "The service will stay disabled. Activation requires hardware checks and owner consent.",
    ),
    "pin_yes": ("Будет задан новый PIN", "Set a new PIN"),
    "pin_later": ("Задать позже", "Set later"),
    "trust": (
        "Ключ этого принтера неизвестен. Сверьте отпечаток с владельцем или через доверенный канал. Если отпечаток совпадает, доверять ключу до закрытия окна?",
        "New printer key. Verify this fingerprint independently with the owner or a trusted source. If it matches, trust this key until this window closes?",
    ),
    "changed": (
        "Ключ SSH изменился. Соединение отклонено. Проверьте адрес и отпечаток принтера.",
        "SSH host key changed. Connection refused. Verify the address and printer fingerprint.",
    ),
    "known_hosts": (
        "Не удалось прочитать файл known_hosts. Проверьте файл ключей SSH.",
        "Cannot read known_hosts. Check your SSH host keys file.",
    ),
    "cancelled": ("Действие отменено.", "Operation cancelled."),
    "pin_error": (
        "Введите одинаковый PIN из четырёх цифр в оба поля.",
        "Enter the same four digits in both PIN fields.",
    ),
    "timeout_error": (
        "Введите целое число от 1 до 86 400 секунд.",
        "Enter a whole number from 1 to 86,400 seconds.",
    ),
    "address_error": (
        "Проверьте адрес, пользователя и порт SSH (1–65535).",
        "Check the hostname, username and SSH port (1–65535).",
    ),
    "auth": (
        "Не удалось войти по SSH. Проверьте имя, пароль или ключи SSH.",
        "SSH login failed. Check the username, password or SSH keys.",
    ),
    "sudo_error": (
        "Нет доступа sudo. Проверьте пароль и права пользователя.",
        "Sudo access failed. Check the password and account permissions.",
    ),
    "interrupted": (
        "Нет ответа по SSH. Проверьте адрес и сеть.",
        "No SSH response. Check the address and network.",
    ),
    "unconfirmed": (
        "Результат неизвестен. Операция на Q2 может ещё выполняться. Перед повтором проверьте службу и настройки, включая PIN.",
        "Result unknown. The operation may still be running on the Q2. Check the service and settings, including the PIN, before retrying.",
    ),
    "remove_error": (
        "Не удалось удалить Child Lock. Проверьте службу и оставшиеся файлы по SSH.",
        "Removal failed. Check the service and remaining files over SSH.",
    ),
    "remote": (
        "Результат не подтверждён. Проверьте состояние принтера и службы через SSH.",
        "Result unconfirmed. Inspect the printer and service over SSH.",
    ),
    "package": (
        "Проверьте комплектность архива и версию установщика.",
        "Check the archive contents and installer version.",
    ),
    "dependency": (
        "Для SSH установите Paramiko или запустите готовый EXE.",
        "Install Paramiko for SSH or use the bundled EXE.",
    ),
    "partial": (
        "Файлы скопированы, но проверка установки или настроек не завершена. Не запускайте службу.",
        "Files copied, but installation or settings could not be verified. Leave the service off.",
    ),
    "cold": (
        "Нужны свежие данные Moonraker, состояние Idle и температуры ниже 40 °C при выключенном нагреве.",
        "Requires fresh Moonraker data, Idle state, heaters off and temperatures below 40 °C.",
    ),
    "exists": (
        "Обнаружена существующая установка. Перезапись отключена. Перед удалением сохраните настройки.",
        "Existing installation detected. Overwrite is disabled. Save your settings before removal.",
    ),
    "active": (
        "Остановите службу Child Lock и отключите автозапуск. Проверьте, что экран свободен.",
        "Stop Child Lock and disable automatic startup. Verify that the touchscreen is free.",
    ),
    "current": (
        "Файлы программы уже совпадают. Изменений нет.",
        "Program files already match. No changes made.",
    ),
    "setup_busy": (
        "На Q2 ещё работает установщик. Дождитесь завершения.",
        "Setup is already running on the Q2. Wait for it to finish.",
    ),
    "backup_error": (
        "Копия отсутствует или не прошла проверку. Оставьте службу выключенной.",
        "Backup missing or invalid. Leave the service off.",
    ),
    "restored": (
        "Операция не удалась. Исходные файлы, профиль и настройки восстановлены. Служба выключена.",
        "Operation failed. Original files, profile and settings restored. Service disabled.",
    ),
    "recovery": (
        "Замена файлов не завершена. Оставьте службу выключенной. Используйте «Откатить» для восстановления.",
        "Replacement incomplete. Leave the service disabled and use Roll back to recover.",
    ),
    "update_ok": (
        "Обновление проверено. Копия сохранена на Q2. Служба выключена. Повторите аппаратные проверки.",
        "Update verified. Backup saved on the Q2. Service disabled. Repeat hardware checks.",
    ),
    "rollback_ok": (
        "Файлы восстановлены и проверены. Служба выключена. Повторите аппаратные проверки.",
        "Files restored and verified. Service disabled. Repeat hardware checks.",
    ),
    "unknown_install": (
        "Установка не распознана или несовместима с этой версией.",
        "Unknown or incompatible installation.",
    ),
    "client": ("Штатный клиент QIDI должен работать.", "The stock QIDI client must be running."),
    "platform": (
        "Проверьте модель Q2, ARM64, пакет qd-q2-system и системный Python 3.9+.",
        "Check Q2 model, ARM64, qd-q2-system and system Python 3.9+.",
    ),
    "probe": (
        "Проверка не пройдена. Проверьте штатный клиент, сенсор Goodix и доступ к экрану DRM по инструкции INSTALL.md.",
        "Preflight failed. Check the stock client, Goodix input and DRM access in INSTALL.md.",
    ),
    "diagnose_ok": (
        "Сведения получены. Совместимость оборудования ещё не проверена.",
        "Printer details received. Hardware compatibility has not been tested.",
    ),
    "check_ok": (
        "Предварительная проверка пройдена. Проверьте работу сенсора и видимость экрана отдельно перед активацией.",
        "Preflight passed. Verify physical touch and visibility separately before activation.",
    ),
    "install_ok": (
        "Установка проверена. Служба выключена, экран разблокирован. Дальнейшие проверки описаны в README.md.",
        "Installation verified. Service disabled and touchscreen unlocked. See README.md for hardware checks.",
    ),
    "remove_ok": ("Child Lock и настройки PIN удалены.", "Child Lock and PIN settings removed."),
    "settings_ok": (
        "Настройки сохранены и проверены. Служба выключена.",
        "Settings saved and verified. Service disabled.",
    ),
}
