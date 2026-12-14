"""Installer text. The Q2 screen has its own language selector."""

TEXT = {
    "hardware": ("Проверить экран и сенсор", "Test screen and touch"),
    "guide_device": ("Прошивка {}   ·   Слой экрана {}", "Firmware {}   ·   Display plane {}"),
    "guide_targets_title": ("1 из 3   ·   Калибровка сенсора", "1 of 3   ·   Touch calibration"),
    "guide_targets_note": (
        "Встаньте у Q2. После запуска дождитесь синего квадрата. Коснитесь центра каждой из пяти мишеней одним пальцем. Каждый раз отпускайте палец. Когда мишень исчезнет, уберите руки.",
        "Stand by the Q2. Wait for a blue square, then tap the centers of five targets in turn. Use one finger and lift it after each tap. Keep hands away when the targets disappear.",
    ),
    "guide_limit": (
        "До 10 секунд штатные кнопки, включая остановку, будут недоступны. Кнопки «Стоп» в тесте нет. Не касайтесь экрана во время перехода.",
        "Stock touch controls, including stop, will be blocked for up to 10 seconds. This test has no STOP button. Do not touch the screen during transitions.",
    ),
    "guide_targets_check": (
        "Я у остывшего Q2 в простое. Удалённый запуск исключён. У меня есть независимый способ остановки и доступ по SSH для восстановления.",
        "I am at a cold, idle Q2. Remote starts are prevented. I have an independent means of stopping the machine and SSH recovery access.",
    ),
    "guide_targets": ("Показать мишени", "Show targets"),
    "guide_keys_title": ("2 из 3   ·   Проверка клавиатуры", "2 of 3   ·   Keypad check"),
    "guide_keys_note": (
        "Калибровка рассчитана. Проверьте штатный экран и безобидное касание. Запустите тест и нажимайте только подсвеченные клавиши 1 → 6 → 0. Свой PIN не вводите.",
        "Calibration calculated. Check the stock screen and try a harmless tap. Start the test, then tap only the highlighted keys 1 → 6 → 0. Do not enter your PIN.",
    ),
    "guide_keys_check": (
        "Все мишени были видны. Штатный экран и касания восстановились без случайных нажатий. Q2 по-прежнему в простое.",
        "All targets were visible. Stock display and touch returned without stray taps. The Q2 is still idle.",
    ),
    "guide_keys": ("Показать клавиатуру", "Show keypad"),
    "guide_save_title": ("3 из 3   ·   Профиль блокировки", "3 of 3   ·   Lock profile"),
    "guide_save_note": (
        "Клавиши распознаны. Проверьте штатный экран и касание ещё раз. Выберите режим для нового профиля. При сомнениях отмените сохранение. Печать и аварийная остановка в тестах не проверялись.",
        "Keys matched. Check the stock screen and touch again. Choose a mode for the replacement profile. Cancel if unsure. Printing and emergency stop were untested.",
    ),
    "guide_save_check": (
        "Клавиатура была видна целиком, цвета верны. Экран и сенсор восстановились без случайных нажатий.",
        "The entire keypad was visible with correct colors. Stock display and touch returned without stray taps.",
    ),
    "guide_panel": (
        "Принимаю экспериментальный режим с кнопкой «Стоп». Блокировка действует и во время печати. Штатный экран недоступен. «Стоп» без PIN виден только при печати, исчезает на паузе и при потере данных.",
        "I accept experimental continuous locking during printing. Stock controls are blocked. The lock screen offers PIN-free STOP only during printing. It disappears on pause or data loss.",
    ),
    "guide_stock": (
        "Только холодный простой. Я отдельно проверил доступность штатной аварийной остановки при захвате сенсора. Для Q2 с остановкой только на экране этот вариант не подходит.",
        "Cold idle only. I independently verified that stock emergency controls remain accessible during capture. Unsuitable for a Q2 with touchscreen-only stop.",
    ),
    "guide_auto": (
        "После перезагрузки Q2 включится автоблокировка.",
        "Auto-lock will be enabled at the next Q2 boot.",
    ),
    "guide_manual": (
        "Автозапуск включён, автоблокировка выключена.",
        "Startup is enabled, auto-lock is off.",
    ),
    "guide_off": ("Автозапуск останется выключенным.", "Startup will stay off."),
    "guide_save": ("Сохранить профиль", "Save profile"),
    "qualified_auto_ok": (
        "Профиль сохранён. Автозапуск и автоблокировка включены. После перезагрузки Q2 проверьте разблокировку своим PIN под присмотром.",
        "Profile saved. Startup and auto-lock enabled. After rebooting the Q2, supervise a test unlock with your PIN.",
    ),
    "qualified_manual_ok": (
        "Профиль сохранён. Служба запустится при следующей загрузке Q2. Автоблокировка выключена.",
        "Profile saved. The service will start at the next Q2 boot. Auto-lock is off.",
    ),
    "qualified_off_ok": (
        "Профиль сохранён. Служба остановлена. Чтобы включить блокировку после перезагрузки Q2, включите автозапуск.",
        "Profile saved. Service stopped. Enable startup to use automatic locking at the next Q2 boot.",
    ),
    "trial_failed": (
        "Тест не завершён или касания не совпали. Профиль не изменён. Уберите руки, дождитесь штатного экрана и проверьте сенсор перед повтором.",
        "The trial failed or taps did not match. Profile unchanged. Keep hands clear, wait for the stock screen and check touch before retrying.",
    ),
    "trial_expired": (
        "Время ожидания истекло. Начните проверку заново.",
        "Session expired. Start the checks again.",
    ),
    "trial_changed": (
        "Состояние Q2 изменилось. Повторите диагностику.",
        "Q2 state changed. Run diagnostics again.",
    ),
    "trial_write": (
        "Не удалось сохранить профиль. Проверьте отчёт до перезагрузки.",
        "Profile save failed. Check diagnostics before rebooting.",
    ),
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
        "Установщик остановит локер и сохранит копию на Q2. Копию настроек на ПК можно сделать на вкладке «Подключение».",
        "Setup stops the guard and keeps a rollback copy on the Q2. Save preferences to your PC from Connection.",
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
        "Без пароля SSH используются ключи или агент. Пароли действуют до смены подключения или закрытия окна.",
        "Leave SSH password blank for keys or agent. Passwords stay in memory until you change connection or close setup.",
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
    "check_title": ("Совместимость", "Compatibility"),
    "enable_boot": ("Включить автозапуск", "Enable startup"),
    "disable_boot": ("Остановить и отключить", "Stop and disable"),
    "enable_boot_question": (
        "Включить автозапуск и автоблокировку с сохранённым на Q2 PIN? Данные из формы не применятся. Прямо сейчас служба не запустится. Нужен проверенный профиль.",
        "Enable startup and auto-lock using the PIN already saved on the Q2? Form edits are ignored. The service will stay stopped until a boot with a verified profile.",
    ),
    "disable_boot_question": (
        "Остановить локер и отключить его автозапуск? Экран останется без блокировки. PIN, тайм-аут, профиль и настройка автоблокировки сохранятся.",
        "Stop Child Lock and disable startup? The screen will be unguarded. Keep the PIN, delay, profile and auto-lock preference.",
    ),
    "enable_boot_ok": (
        "Автозапуск и автоблокировка включены. Запуск при загрузке Q2 требует проверенного профиля.",
        "Startup and auto-lock enabled. A verified profile is required at boot.",
    ),
    "disable_boot_ok": (
        "Локер остановлен, автозапуск выключен. Проверьте изображение и сенсор на Q2.",
        "Guard stopped and startup disabled. Verify the stock display and touch on the Q2.",
    ),
    "boot_update": (
        "Сначала обновите локер до версии из этого пакета.",
        "Update Child Lock to the version in this package first.",
    ),
    "backup": ("Сохранить настройки", "Save preferences"),
    "backup_question": (
        "Сохранить зашифрованную копию настроек на этом компьютере? PIN в копию не входит. Локер продолжит работать.",
        "Save encrypted preferences on this computer? The backup excludes the PIN. This leaves Child Lock unchanged.",
    ),
    "backup_ok": (
        "Копия сохранена и проверена. Открыть её можно через «Версии → Прошивка Q2 → Загрузить настройки».",
        "Backup saved and verified. Load it under Versions → Q2 firmware → Load preferences.",
    ),
    "startup": (
        "Автозапуск и автоблокировка при включении Q2",
        "Start and auto-lock when the Q2 boots",
    ),
    "boot_note": (
        "До завершения проверок профиля запуск будет пропускаться.",
        "Startup is skipped until the hardware profile passes validation.",
    ),
    "boot_keep": (
        "Без выбора сохранятся текущие настройки Q2. Нажмите, чтобы включить автозапуск, ещё раз — чтобы выключить.",
        "Leave unchanged to keep the current Q2 settings. Click once to enable startup, twice to disable it.",
    ),
    "boot_off": (
        "Отключить автозапуск и остановить локер, даже если файлы совпадают. Экран останется без блокировки.",
        "Disable startup and stop the guard even if files match. The screen will be unlocked.",
    ),
    "boot_existing": (
        "Включить автозапуск и автоблокировку с PIN на Q2. При изменении настроек локер остановится до перезагрузки. Нужен проверенный профиль.",
        "Enable startup and auto-lock with the saved PIN. Changing these settings stops the guard until reboot. A verified profile is required.",
    ),
    "boot_pin": (
        "Сначала задайте PIN на вкладке «Настройки».",
        "Set a PIN in Settings to use this option.",
    ),
    "startup_ok": (
        "Автозапуск и автоблокировка включены. Экран открыт. До перезагрузки проверьте экран и сенсор.",
        "Startup and auto-lock enabled. Screen unlocked. Check the display and touch before rebooting.",
    ),
    "startup_failed": (
        "Не удалось включить автозапуск. Программа установлена, служба выключена.",
        "Startup could not be enabled. Child Lock is installed and the service is disabled.",
    ),
    "startup_unknown": (
        "Автозапуск не подтверждён. Проверьте состояние службы и настройки перед перезагрузкой.",
        "Startup unconfirmed. Verify service state and settings before rebooting.",
    ),
    "stop_unknown": (
        "Не удалось подтвердить остановку локера. Проверьте службу и штатный экран.",
        "Stop unconfirmed. Check the guard service and the stock screen.",
    ),
    "managed": (
        "Локер установлен. Файлы отличаются. Для обновления удалять его не нужно. Проверка экрана пройдёт при обновлении.",
        "Installed files differ. Update without uninstalling. Setup checks the display during the update.",
    ),
    "matched": (
        "Файлы локера уже совпадают с пакетом. Изменений нет. Работа экрана не подтверждена.",
        "Installed files match this package. No changes made. Screen operation is unconfirmed.",
    ),
    "install": ("Установить", "Install"),
    "detect": ("Проверка установки", "Checking installation"),
    "detected": ("Локер установлен", "Child Lock installed"),
    "saved_pin": (
        "PIN уже задан на Q2. Вводить его повторно не нужно. Файлы совпадают с этой версией.",
        "A PIN is already set on the Q2. No need to re-enter it. Installed files match this version.",
    ),
    "update_saved_pin": (
        "PIN уже задан на Q2. Нажмите «Обновить», чтобы заменить файлы с сохранением PIN и тайм-аута.",
        "A PIN is already set on the Q2. Choose Update to replace the files and keep the PIN and delay.",
    ),
    "missing_pin": (
        "Локер установлен без PIN. Для автозапуска и проверки экрана задайте PIN в настройках.",
        "Child Lock is installed without a PIN. Set one in Settings for startup and screen checks.",
    ),
    "set_pin": ("Задать PIN", "Set PIN"),
    "updated_no_pin": (
        "Обновление проверено. Копия сохранена на Q2. Служба выключена. Перед проверкой экрана задайте PIN.",
        "Update verified. Backup saved on Q2. Service disabled. Set a PIN before the screen test.",
    ),
    "settings": ("Применить к установленной версии", "Apply to existing installation"),
    "remove": ("Удалить", "Remove"),
    "pin": ("Новый PIN", "New PIN"),
    "repeat": ("Повторите PIN", "Repeat PIN"),
    "timeout": ("Тайм-аут блокировки, с", "Auto-lock delay, seconds"),
    "pin_note": (
        "4 цифры. Оставьте поля пустыми, чтобы сохранить PIN или задать его после установки.",
        "Use 4 digits. Leave blank to keep your current PIN or set one after installation.",
    ),
    "delay_note": (
        "От 1 до 86 400 с. Пустое поле сохраняет текущий тайм-аут. При первой установке по умолчанию 60 с.",
        "1 to 86,400 seconds. Leave blank to keep the current delay or use 60 seconds on a fresh install.",
    ),
    "unchanged": ("без изменений", "unchanged"),
    "no_changes": ("Введите новый PIN или тайм-аут.", "Enter a new PIN or delay."),
    "inactive": (
        "«Установить» сначала проверит, есть ли локер на Q2.",
        "Install checks for an existing copy on the Q2 first.",
    ),
    "reenter": (
        "Для завершения сеанса закройте установщик.",
        "Close setup to end this session.",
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
    "supervise_ready": (
        "Убедитесь, что Q2 остыл и находится в Ready или Idle. Оставайтесь рядом и исключите удалённый запуск печати.",
        "Make sure the Q2 is cold and in Ready or Idle. Stay nearby and prevent remote starts.",
    ),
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
        "Обновить Child Lock? PIN и тайм-аут сохранятся. Если файлы отличаются, установщик остановит локер, заменит прошлую копию на Q2 и сбросит калибровку и проверки. При сбое экран может остаться без блокировки.",
        "Update Child Lock? PIN and delay are kept. If files differ, setup stops the guard, replaces the previous backup on Q2 and resets calibration and checks. The screen may stay unlocked on failure.",
    ),
    "rollback_question": (
        "Вернуть программу и профиль из копии на Q2? Текущие PIN и тайм-аут сохранятся. Аппаратные подтверждения сбросятся. После отката копия удалится. В версиях без выбора языка настройка языка сбросится. При незавершённой операции сначала восстановится исходное состояние. Служба останется выключенной.",
        "Restore the previous program and profile? Keep the current PIN and delay, reset hardware approvals and consume the backup. Restoring a Russian-only version clears the language preference. An interrupted operation restores its original state first. The service stays disabled.",
    ),
    "activation_note": (
        "Установка не запустит службу. Для запуска нужны аппаратные проверки и согласие владельца.",
        "Installation leaves the service stopped. Activation requires hardware checks and owner consent.",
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
    "cold_ready": (
        "Нужны свежие данные Moonraker, Ready или Idle, без печати и паузы. Температуры ниже 40 °C, нагрев выключен.",
        "Requires fresh Moonraker data, Ready or Idle, no print or pause, heaters off and temperatures below 40 °C.",
    ),
    "cold": (
        "Нужны свежие данные Moonraker, состояние Idle и температуры ниже 40 °C при выключенном нагреве.",
        "Requires fresh Moonraker data, Idle state, heaters off and temperatures below 40 °C.",
    ),
    "exists": (
        "Файлы уже есть на Q2. Для установленного локера выберите «Обновить». Удалять его не нужно.",
        "Files already exist on the Q2. Choose Update for an existing installation. No uninstall required.",
    ),
    "active": (
        "Выберите «Настройки → Остановить и отключить». Проверьте, что штатный экран работает.",
        "Choose Settings → Stop and disable. Verify the stock screen works.",
    ),
    "current": (
        "Файлы программы уже совпадают. Изменений нет.",
        "Program files already match. No changes made.",
    ),
    "not_installed": (
        "На Q2 пока нет Child Lock. Нажмите «Установить», чтобы начать.",
        "Child Lock is not installed on this Q2. Choose Install to get started.",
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
    "update_boot_ok": (
        "Обновление проверено. Копия сохранена на Q2. Автозапуск включён. Служба остановлена до повторной проверки профиля и загрузки Q2.",
        "Update verified. Backup saved on the Q2. Startup enabled. The service stays stopped until a boot with a verified profile.",
    ),
    "boot_only_ok": (
        "Файлы уже совпадают. Автозапуск и автоблокировка включены. Запуск при загрузке Q2 требует проверенного профиля.",
        "Files already match. Startup and auto-lock enabled. A verified profile is required at boot.",
    ),
    "boot_off_ok": (
        "Файлы уже совпадают. Локер остановлен, автозапуск выключен. Профиль и копия сохранены без изменений.",
        "Files already match. Guard stopped and startup disabled. Profile and backup unchanged.",
    ),
    "update_boot_unknown": (
        "Файлы обновлены, но автозапуск не подтверждён. Проверьте «Сведения о принтере» и настройки автозапуска.",
        "Files updated, but startup is unconfirmed. Check Printer details and startup settings.",
    ),
    "rollback_ok": (
        "Файлы восстановлены и проверены. Служба выключена. Повторите аппаратные проверки.",
        "Files restored and verified. Service disabled. Repeat hardware checks.",
    ),
    "unknown_install": (
        "Установка не распознана или несовместима с этой версией. Проверьте «Сведения о принтере».",
        "Unknown or incompatible installation. Check Printer details.",
    ),
    "client": ("Штатный клиент QIDI должен работать.", "The stock QIDI client must be running."),
    "firmware_format": (
        "Пакет qd-q2-system найден, но формат номера прошивки не поддерживается. Проверьте версию прошивки на Q2.",
        "The qd-q2-system package was found, but its version format is unsupported. Check the firmware version on the Q2.",
    ),
    "firmware_missing": (
        "Не найден установленный пакет прошивки qd-q2-system. Проверьте адрес принтера и модель Q2.",
        "No installed qd-q2-system firmware package was found. Check the printer address and Q2 model.",
    ),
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
        "Установка проверена. Служба выключена. Задайте PIN, если ещё не сделали этого, и проверьте экран и сенсор.",
        "Installation verified. Service disabled. Set a PIN if needed, then test the screen and touch.",
    ),
    "remove_ok": ("Child Lock и настройки PIN удалены.", "Child Lock and PIN settings removed."),
    "settings_ok": (
        "Настройки сохранены и проверены. Служба выключена.",
        "Settings saved and verified. Service disabled.",
    ),
}
