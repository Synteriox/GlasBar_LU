# Privacy / Конфиденциальность

## English

- Settings, shortcut targets and arguments, layouts, profiles, workspaces and selected weather city/coordinates are kept in a local JSON configuration. Local logs and backups may also contain machine-specific information. Do not publish these files without checking them for sensitive data.
- CPU, memory, processes, disks, network metrics and supported GPU counters are read locally. When enabled, the audio visualizer reads system output via WASAPI loopback locally. GlasBar LU has no application telemetry, account requirement or implemented cloud sync; ordinary shortcut launches may initiate their own network connections independently.
- Weather is optional. City search sends the entered city query to Open-Meteo's geocoding endpoint; forecasts use the saved city coordinates. The provider also receives ordinary connection metadata such as an IP address. This feature does not request GPS or look up a city by IP. See [provider terms and privacy](https://open-meteo.com/en/terms).
- The source launcher and build scripts may contact package repositories to install dependencies. Installed EXE use does not require Python or a package download.
- Standard configuration: `%APPDATA%\GlasBar LU\config.json`; portable: `config.json` next to the executable or source. Uninstalling normally preserves user settings. Export or copy your settings before deleting them.

## Русский

- Настройки, пути и аргументы ярлыков, раскладки, профили, рабочие пространства, выбранный город и его координаты хранятся локально в JSON. В журналах и резервных копиях могут быть данные о компьютере. Не публикуйте их без проверки.
- Загрузка CPU, ОЗУ, процессы, диски, сетевые показатели и доступные счётчики GPU считываются локально. При включённом визуализаторе приложение локально получает системный звук через WASAPI loopback. В GlasBar LU нет реализованной телеметрии, учётных записей или облачной синхронизации. Запускаемые ярлыками программы могут осуществлять собственные сетевые подключения.
- Погода необязательна. При поиске города введённый запрос отправляется в геокодирование Open-Meteo; прогноз запрашивается по сохранённым координатам. Сервис также видит обычные сетевые метаданные, включая IP-адрес. GPS и поиск города по IP не используются. [Условия и конфиденциальность сервиса](https://open-meteo.com/en/terms).
- Скрипты запуска исходников и сборки могут обращаться к репозиториям пакетов для установки зависимостей. Запуск готового EXE не требует Python или скачивания пакетов.
- Обычная конфигурация: `%APPDATA%\GlasBar LU\config.json`; portable — `config.json` рядом с EXE или исходниками. Удаление приложения обычно сохраняет настройки. Перед удалением данных экспортируйте или скопируйте их.
