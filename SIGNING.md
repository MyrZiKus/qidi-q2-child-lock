# Code signing policy

**Windows builds are unsigned.** This project is preparing to apply to the [SignPath Foundation](https://signpath.org/). No certificate or signing service is active. Windows may show “Unknown publisher” or a SmartScreen warning. The product name, icon and version in File Properties are supplied by the build and cannot authenticate the publisher.

Download from [GitHub Releases](https://github.com/MyrZiKus/qidi-q2-child-lock/releases). Follow the [checksum instructions](RELEASING.md#verify-a-download) before running setup. A matching SHA-256 confirms that the file matches the manifest. Check the source of the manifest too.

## Responsibilities

[MyrZiKus](https://github.com/MyrZiKus) maintains the repository, reviews external contributions and is the designated approver for future signing requests. Any additional maintainers, reviewers or approvers must be listed here before receiving access. Everyone in these roles must use multi-factor authentication on GitHub and SignPath.

## Scope and approval

Only the standalone Windows x64 setup EXE built from this repository is in scope. The source ZIP, third-party binaries, printer files, pull request builds and manual test builds are excluded.

After onboarding, a reviewed version tag must match [VERSION](VERSION). The approver will check the commit, build scripts, dependencies, tests and GitHub Actions run before manually approving each signing request. The [release checklist](RELEASING.md#signpath-onboarding) describes the planned controls. A signed installer would establish its publisher and integrity. Hardware compatibility still requires [separate checks](QUALIFICATION.md).

## Privacy

Child Lock has no telemetry, analytics or automatic update checks. Previewing a screen works offline. The installer uses SSH to contact the host you specify when you request an operation. It sends setup files, settings and authentication data as needed for that operation. Windows setup reads local SSH host keys and can use an SSH agent or key files. It keeps SSH and sudo passwords in memory for this window and connection only. Changing the host, port or username or closing setup clears both fields. The application does not write passwords to disk.

The Q2 stores a salted PIN verifier and settings locally. The screen reads print status from Moonraker on the printer, including the job name. The optional STOP control sends a request to that local service. No printer data is sent to GitHub, SignPath or the project maintainers by the application.

You choose where to save diagnostic reports and encrypted preferences backups. Reports can include system versions and hardware information. Backups exclude the PIN and its verifier. Review files before sharing them. See [installation and recovery](INSTALL.md) for what each operation changes.

## По-русски

**Установщик Windows пока без цифровой подписи.** Мы готовим заявку в SignPath Foundation. Название, версия и значок в свойствах файла не подтверждают издателя. Скачивайте файлы со [страницы релизов](https://github.com/MyrZiKus/qidi-q2-child-lock/releases) и [сверяйте SHA-256](RELEASING.md#verify-a-download).

За код, ревью внешних изменений и будущее ручное подтверждение каждой подписи отвечает [MyrZiKus](https://github.com/MyrZiKus). Планируем подписывать только установщик Windows x64, собранный в GitHub Actions по проверенному тегу.

Программа не собирает телеметрию. Предпросмотр работает без сети. По вашей команде установщик подключается к указанному принтеру по SSH. Установщик Windows хранит пароли SSH и sudo только в памяти окна. При смене адреса, порта, пользователя или закрытии окна поля очищаются. Программа не записывает пароли на диск. Настройки и данные для проверки PIN хранятся на Q2. Статус печати и команда «Стоп» обрабатываются локально через Moonraker. Программа не передаёт сведения о принтере разработчикам, GitHub или SignPath.

Вы сами выбираете, куда сохранить отчёт и зашифрованную копию настроек. В отчёте могут быть версии программ и сведения об оборудовании. В копии нет PIN и данных для его проверки. Перед публикацией проверяйте содержимое отчёта.
