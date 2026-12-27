# Contributing / Вклад в проект

- Open an issue describing the improvement or reproducible problem; include Windows version, GPU driver, GlasBar LU version, shell (Explorer or WinRust) and reproduction steps. Redact personal paths, account names, coordinates and credentials. Do not attach full configuration or logs without checking them.
- Fork the repository, work in a separate branch, keep the current Tkinter/Win32 architecture and low resource usage, and preserve the JSON schema and existing workflows unless a change is agreed upon.
- Run `py -3.11 -m pip install -r requirements.txt` and `py -3.11 -m unittest discover -s tests -q`. GUI/natively integrated behavior needs an interactive Windows session; do not rely solely on mocked tests.
- Explain changes, tests and known limitations in the pull request. By submitting code you confirm you have the right to contribute it under the repository's MIT License; do not add third-party material without permission and required notices.

---

- Создайте Issue с описанием и шагами воспроизведения, версией Windows/программы, видеокартой, драйвером и используемой оболочкой. Удалите личные данные из журналов и конфигураций.
- Работайте через fork и отдельную ветку, сохраняйте архитектуру Tkinter/Win32, низкую фоновую нагрузку и совместимость JSON.
- Установите зависимости и запустите тесты командами выше. Нативную интеграцию и GUI проверяйте на реальной Windows.
- В Pull Request укажите изменения, тесты и ограничения. Вносимый код должен быть допустим к распространению по MIT; сторонние материалы — только с необходимыми разрешениями и уведомлениями.
