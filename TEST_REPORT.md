# GitHub source package — V1.2.5 RC2

Публичная редакция исходников Synteriox (MIT). Версия приложения сохранена; изменения касаются документации, предупреждения установщика, сборки сопровождающих лицензионных файлов, обезличивания тестового пути и ссылки на источник погоды. Включены 4 дополнительные проверки публичного пакета, в том числе реальное меню Tk без интерактивного popup; существующие тесты сборщика дополнены проверками файлов уведомлений и хэшей.

281 из 281 автоматических тестов прошли успешно в Linux x86_64 / CPython 3.12.16 с графическим тестовым дисплеем Tk; встроенная самопроверка (Tcl/Tk, конфигурация, стили UI, 10 поверхностей и системные ярлыки) вернула ok=true. Проверено копирование реальных установленных лицензионных файлов Pillow и psutil. Настоящая Windows-сборка и отображение Inno Setup должны проверяться на Windows; автоматическая инвентаризация лицензий не равна юридической проверке всех сторонних компонентов.

---

# GlasBar LU V1.2.5 RC2 — Windows Build Hotfix

Linux x86_64 с отдельным графическим тестовым дисплеем.

- По пользовательскому журналу V1.2.5 RC1 на Windows/Python 3.11.9: 273 теста, 2 ошибки одного теста и его cleanup, 2 пропуска. Установка зависимостей и pip check успешны; сборка остановилась до PyInstaller. Ошибка в `test_menu_actions_with_live_tk_images` после `Menu.post`: нативное меню Tk могло войти в модальный цикл. Точную причину уничтожения Tk-окна из журнала установить нельзя.
- 277 автоматических тестов в RC2: исправленная проверка меню через настоящий зарегистрированный postcommand и invoke без интерактивного popup, повторное использование изображений; 4 новых проверки транзакционной публикации EXE, повторной попытки после сбоя, сохранения диагностики, отказа установщика без манифеста. Встроенная самопроверка Tk/Tcl, конфигурации, UI и рендера. Проверка целостности и запуск тестов из распакованного архива.
- Фактический Win32, PyInstaller и Inno Setup в этой Linux-среде не проверены. Модели сборщика не создают настоящий EXE; необходимо снова выполнить Build_Release_Windows.cmd на Windows пользователя. Функции приложения и схема не менялись.

---

# GlasBar LU V1.2.5 RC1 — проверка системных ярлыков

Linux x86_64 с отдельным графическим тестовым дисплеем.

- 273 автоматических теста (259 предыдущих и 14 новых): пресеты и отсутствие дубликатов, прежние вручную добавленные команды, сохранение/рабочие пространства, пользовательские иконки, точные команды запуска в модели Win32, ограниченный общий кэш, PIDL и освобождение памяти, обычный Unicode путь, stock fallback, откат при ошибке записи, меню и редактирование в реальном Tk, добавление из настроек в реальную конфигурацию.
- Проверка целостности и тесты из распакованного архива, встроенная самопроверка десяти поверхностей, Tk/Tcl, конфигурации, UI и четырёх пресетов.
- Реальные Windows системные иконки, команды оболочки, WinRust, упаковка EXE и установщик не проверены в этой среде. Доступность каждой Windows-иконки отображается в отчёте самопроверки на настоящей Windows. Изменений периода мониторинга, потоков и зависимостей нет; фактический расход ОЗУ на Windows не измерялся.

---

# GlasBar LU V1.2.4 RC1 — проверки Source Launcher Hotfix

27 декабря 2026 г., Linux x86_64 с отдельным графическим тестовым дисплеем.

- 259 автоматических тестов (252 предыдущих и 7 новых): реальное воспроизведение исходной ошибки PYTHONSAFEPATH=1, запуск с безопасным путём и из другой папки, игнорирование некорректного PYTHONHOME, раздельные коды ошибок неполной распаковки / импорта / Tcl/Tk, проверка содержимого CMD и режима portable.
- Встроенная самопроверка Tk, Tcl/Tk, UI style, конфигурации и десяти типов поверхностей; проверка целостности и тесты из распакованного ZIP. Фактический Win32 CMD/WinRust, EXE и установщик не запускались: модельные тесты и реальные проверки Python/Tk выполнялись на Linux.

---

# GlasBar LU V1.2.3 RC1 — Shell Compatibility / WinRust

27 декабря 2026 г., Linux x86_64 с отдельным графическим тестовым дисплеем.

- 252 автоматических теста: 237 предыдущих и 15 новых модельных проверок Win32. Включены совместный Explorer/WinRust, отсутствие зарегистрированной оболочки, WinRust как зарегистрированная оболочка, скрытый/скрытый DWM рабочий стол, отказ доступа к PID, точная резервная сигнатура, кэш и лимит, исключение файлового менеджера и других оболочек из игрового режима, сохранение детектирования полноэкранного приложения.
- Встроенная самопроверка Tk, Tcl/Tk, UI style, конфигурации и десяти типов поверхностей; проверка целостности и тесты из распакованного ZIP.
- Изменения не создают новых потоков, периодических задач или зависимостей. Реальное потребление CPU/RAM на Windows не измерялось; небольшой ограниченный кэш имён процессов не является измерением RSS.
- Фактический WinRust 0.9.0, Win32 Z-order, Win+D, контекстное меню, EXE и установщик на Windows в этой среде недоступны; проверяются по WINDOWS_TEST_CHECKLIST.md. Подтверждена логика в модели, но причина конкретного бага и его устранение на ПК пользователя пока не подтверждены.

---

# GlasBar LU V1.2.2 RC1 — проверки Startup Hotfix

27 декабря 2026 г., Linux x86_64 с отдельным графическим тестовым дисплеем.

- 237 автоматических тестов (228 предыдущих + 9 новых): замена устаревших путей _MEI, сохранение действительных пользовательских настроек, отсутствие изменений frozen-окружения, восстановление переменных после запуска и ошибки, имитированный ShellExecute/SetDllDirectory, реальная загрузка Tcl после очистки ошибочных путей.
- Встроенная самопроверка: Tcl/Tk-скрипты, Tk, UI style, конфигурация и рендерер. Проверена целостность ZIP и повторный запуск тестов из распакованного архива.
- Не проверены реальные Windows API, PyInstaller EXE и Inno Setup, а также устранение ошибки на компьютере пользователя. Версия RC1.

---

## История тестирования V1.2.1 RC1

# GlasBar LU V1.2.1 RC1 — отчёт о проверках

27 декабря 2026 г., Linux x86_64 с отдельным графическим тестовым дисплеем.

- **228/228 тестов прошли**, включая 216 прежних, 12 дополнительных (11 игровых и одна новая проверка владельца десктопного HWND). Старые тесты размещения обновлены для проверки восстановления при другом активном окне и выбора переднего слоя WorkerW. Встроенная самопроверка: конфигурация, 10 поверхностей, Tk, UI style — успешно.
- Реальный тест Tk: пауза, восстановление панели, сохранение вручную скрытого элемента и полоски автоскрытия, создание новой панели во время паузы. Проверены режимы auto/manual/off, задержка возврата, политика сохранения, геометрия нескольких мониторов, исключение оболочки и собственных окон в имитации Win32, отсутствие повторного опроса мониторинга в паузе.
- В Linux реальный процесс GlasBar LU работал с пятью виджетами (CPU/RAM/сеть/часы/процессы) и одним хотбаром, менеджер открыт; два интервала по 7 секунд после прогрева. CPU-время процесса: 0,82 с в обычном режиме и 0,01 с в паузе (11,71% и 0,14% одного логического ядра). RSS в обоих интервалах: 52 760 576 байт (~50,32 МиБ); память не форсируется к освобождению. Во время паузы 0 активных запросов монитора/погоды, звук выключен, 0 отображаемых панелей при 6 сохранённых видимых; после паузы 6 отображаемых панелей. Данные в GAME_MODE_BENCHMARK.json. Это короткий локальный тест, не бенчмарк Windows, GPU, WASAPI или конкретной игры.
- Проверены compileall, целостность ZIP, тесты из распакованного архива.
- **Не проверены** фактическое закрепление при контекстном меню Explorer, Win+D, несколько мониторов и перезапуск Explorer на Windows; автоматическая реакция на реальные игры и сборка EXE/установщика. Поэтому релиз остаётся RC1.

---

## История тестирования V1.2.0 RC1

# GlasBar LU V1.2.0 RC1 — отчёт о проверках

27 декабря 2026 г., Linux x86_64 с отдельным графическим тестовым дисплеем.

- 216 автоматических тестов (204 прежних + 12 новых), включая реальные GUI-проверки Tk. Проверены сохранение тем, акцента и непрозрачности, совместимость старых конфигураций, восстановление при ошибке сохранения, контраст, отрисовка состояний и повторное использование изображений.
- Встроенная самопроверка исходников и десяти типов поверхностей, Tk и нового стиля. Проверены масштабирование интерфейса и нижние панели действий при уменьшении окна.
- Контрольное измерение RSS в Linux, одинаковая раскладка из девяти скрытых панелей, менеджер открыт: V1.1.0 RC1 — 37,64 МиБ, V1.2.0 RC1 — 38,54 МиБ (+0,90 МиБ). После 25 смен темы — 38,82 МиБ; число изображений Tk осталось 35, их идентификаторы не изменились (20 общих ресурсов стиля). После четырёх открытий и закрытий диалога интерфейса — 39,90 МиБ, зарегистрировано одно окно. Это один контрольный замер, а не гарантия отсутствия утечек и не измерение Windows или девяти активных виджетов.
- Ручная проверка внешнего вида на графическом дисплее Linux. Снимки UI_PREVIEW.png и UI_SETTINGS_PREVIEW.png показывают реальное окно без системной рамки Windows.
- Проверены целостность исходного ZIP и запуск тестов из распакованного архива.
- Не проверены: Win32/DWM blur, тёмный заголовок и поведение непрозрачности в Windows, фактическая RAM/CPU на Windows с активными виджетами, PyInstaller EXE и Inno Setup. Сборка остаётся RC1.

---

## История тестирования V1.1.0 RC1

# GlasBar LU V1.1.0 RC1 — отчёт о проверках

27 декабря 2026 г., Linux x86_64; настоящей Windows 10/11 и графического дисплея в среде разработки нет.

## Итоги текущей версии

- **204/204 автоматических теста прошли:** 183 прежних, 21 новый.
- Новые проверки: поиск неоднозначного города, проверка координат, обработка отсутствующих показателей, формат запроса Open-Meteo, ленивый сетевой поток, общий запрос для одного города, удержание предыдущих данных при сбое, сохранение города и сортировки процессов в рабочем пространстве.
- Проверены нормированные разности CPU процессов, выбор топ-4 по CPU/RAM, повторное использование PID, сброс исходных счётчиков, отсутствие истории полных таблиц, проверки завершения процесса на имитированных данных (реальные процессы не завершались).
- Выполнен фактический сбор списка процессов в Linux: в изолированной среде найдены 3 процесса, после второго замера CPU получен у 3/3. Это проверка сборщика, не измерение Windows.
- Проверены агрегация WDDM по LUID и отдельным движкам, выбор дискретного адаптера, ручной выбор Intel, NVML для NVIDIA, неоднозначное сопоставление карт, fallback и структура PDH на x64. Данные видеокарт в этих тестах имитированы.
- Рендер новых виджетов CPU/RAM и погоды проверен на 260×150, 360×204 и 960×600, с блокировкой размера и без неё. VISUAL_PREVIEW.png — результат настоящего рендерера с явно демонстрационными показателями, не снимок интерфейса Windows.
- Проверен compileall. Сборка исходного ZIP и повторный запуск тестов из распакованного архива.
- **Не проверены в этой среде:** реальные HTTP-ответы Open-Meteo/GeoNames, нативные DXGI/PDH/WDDM и NVML на Windows, работа GUI Tk/Win32, реальное завершение процесса, сборка EXE и Inno Setup, память/CPU на целевом компьютере. Поэтому версия имеет статус RC1. См. WINDOWS_TEST_CHECKLIST.md и BUILD_WINDOWS.md.
- Схема config.json и AppId сохранены; перед обновлением рекомендуется экспорт конфигурации.

---

## История тестирования V1.0.0 RC1

# GlasBar LU V1.0.0 RC1 — отчёт о проверках

25 декабря 2026 г. Среда Linux x86_64, CPython 3.12.16, Pillow 13.0.0, psutil 7.2.2.

## Выполнено в RC1

- **183/183** автоматических тестов (160 предыдущих + 23 новых). Проверены код модели, профили, резервное восстановление, защита будущей схемы и внешних правок, отказ записи основной/резервной копии и повтор, отсутствие лишней записи, ограничение кэшей, тишина, отмена таймеров, завершение потоков, автозапуск, защитные проверки сценария сборки.
- Миграция реальной конфигурации, созданной исходниками V0.6.1, с 8 панелями, 2 рабочими пространствами, пользовательской темой и активным профилем: исходный и сохранённый файлы совпали побайтно.
- Синтетический рендерер: 25 комбинаций размеров 1x1–960x600 и направлений градиента имеют идентичные SHA-256 пикселей с V0.6.1. Это проверка конкретных 25 случаев, не утверждение обо всех возможных комбинациях.
- Сравнение на 960x600: диагональ ~36,35 → 3,12 мс (медиана пяти запусков); временные Python-аллокации ~9,0 → 3,5 МиБ. Свободный угол ~236,63 → 279,98 мс (в этом тесте медленнее), временные Python-аллокации ~4,54 → 0,13 МиБ. Крупная тестовая иконка 2048x2048: кэш исходника 16 МиБ пикселей → 0,5625 МиБ (384x384). Результаты конкретного микротеста, не измерение общей памяти или нагрузки Windows. Полные данные: BENCHMARK_RC1.json.
- CLI измерения ресурсов выполнен на тестовом процессе Linux (проверка работы, не метрика GlasBar LU). 
- Встроенная самопроверка в исходниках успешно проверила зависимости, конфигурацию и рендер 8 поверхностей. Остановилась на Tk с ожидаемой ошибкой отсутствия дисплея; полная GUI самопроверка НЕ пройдена. Windows-ветка, включая импорт WASAPI в замороженном EXE и layered HWND, не выполнялась.
- Проверен отказ Windows-сценария на Linux. Фактический PyInstaller EXE и Inno Setup не компилировались, не проверены установщик, автостарт, Windows Z-order, настоящее аудиоустройство, датчики и потребление ресурсов на целевой ОС. Новая версия имеет статус RC1, а не Stable. Инструкции: BUILD_WINDOWS.md.
- Сборка исходников: compileall и контроль целостности ZIP; повторный запуск тестов из распакованного архива.

---

## История тестирования V0.6.1

# GlasBar LU V0.6.1 — отчёт о проверках

25 декабря 2026 г. Linux, Python 3.12.16.

- 160/160 автоматических тестов: 140 прежних + 20 новых.
- Проверены миграция V0.6.0, создание, активация, переименование и удаление пространства, независимость полных снимков, сохранение ярлыков и настроек, восстановление последнего активного (в том числе пустого) профиля, отказ от повреждённого снимка, атомарность записи, откат при отказе диска.
- Проверены контроллеры переключения профилей, массового размещения, синхронизации открытых настроек и уведомления «Изменения применены» только после успешной записи. Проверки контроллеров используют заглушки Tk/Win32.
- Дополнительных зависимостей, фоновых потоков и таймеров не внесено. Снимки профилей увеличивают объём конфигурации в зависимости от числа сохранённых раскладок.
- Нативное окно Windows, фактическое размещение поверх окон/на рабочем столе, Win+D, запуск после входа в Windows и потребление RAM/CPU на целевом ПК в Linux не проверялись. См. WINDOWS_TEST_CHECKLIST.md. EXE и установщик остаются задачей V1.0.0.

---

## История проверок предыдущей версии

# GlasBar LU V0.6.0 — отчёт о проверках

25 декабря 2026 г. Linux, Python 3.12.16, Pillow 13.0.0, psutil 7.2.2.

## Выполнено

- **140/140** автоматических тестов (121 прежний и 19 новых).
- Миграция реальной конфигурации, сформированной исходниками V0.5.3: все прежние поля идентичны; добавлены пустая коллекция, стандартный профиль по умолчанию, автоматический цвет подписей и размер 8 px.
- 8 встроенных тем, отдельные снимки параметров, сохранение/загрузка коллекции и профиля по умолчанию, независимость встроенных тем от копий, ограничения и нормализация данных.
- Строгий whitelist внешнего вида: профиль не содержит команды запуска, пути ярлыков, координаты, размеры виджетов, источники данных, назначения устройств, режим окна и видимость. Только четыре соответствующие области применения. Капсула адаптируется к скруглённой форме виджета; неприменимые поля исключаются.
- JSON для профилей: экспорт, повторный импорт копией без перезаписи, уникальные ID/имена, обработка ошибочной структуры и лимитов, сохранение в составе конфигурации.
- Контроллеры: глобальное применение с одной записью и откатом при ошибке, обновление открытых настроек, сброс профиля по умолчанию при удалении, назначение его только новым панелям. Стадирование темы не применяет фон автоматически из-за триггеров слайдеров градиента и не записывает другие поля.
- Рендер 8 тем на всех семи типах виджетов и хотбаре (64 комбинации), включая миниатюры, прозрачный профиль, крупные цветные подписи. VISUAL_PREVIEW.png визуально проверен; это программная отрисовка, не скриншот реального Windows.
- Все прошлые проверки оконного порядка, автоскрытия, геометрии, прозрачности, рендерера, мониторинга, аудио и часов проходят.
- Компиляция Python-кода. Новых постоянных потоков или обязательных пакетов нет.

## Не выполнено

- Реальный Windows GUI (Tk/Win32), физический WASAPI, NVML, Win+D, Explorer, DPI и реальная интерактивная проверка кнопок профилей: текущая среда Linux без графической сессии X11/Windows.
- Фактическое потребление RAM/CPU и тесты на компьютере пользователя. В этой версии не заявляется результат 51–52 МБ.
- Windows EXE и установщик не собраны. Сейчас исходный ZIP и сценарий существующей Windows-сборки. Следующий этап — ROADMAP_V1.0.0.md.
- Ручная проверка: WINDOWS_TEST_CHECKLIST.md.

## Лог unittest

```text
test_auto_hide_show_delay_and_block (test_desktop.DesktopTests.test_auto_hide_show_delay_and_block) ... ok
test_empty_group_and_duplicate_ids (test_desktop.DesktopTests.test_empty_group_and_duplicate_ids) ... ok
test_group_order_and_ungroup (test_desktop.DesktopTests.test_group_order_and_ungroup) ... ok
test_group_serialization_and_nested_rejection (test_desktop.DesktopTests.test_group_serialization_and_nested_rejection) ... ok
test_invalid_group_keeps_list (test_desktop.DesktopTests.test_invalid_group_keeps_list) ... ok
test_magnetic_align_adjacent (test_desktop.DesktopTests.test_magnetic_align_adjacent) ... ok
test_nearest_edge_and_clamped_dock (test_desktop.DesktopTests.test_nearest_edge_and_clamped_dock) ... ok
test_old_plain_shortcut_migration (test_desktop.DesktopTests.test_old_plain_shortcut_migration) ... ok
test_render_group_separator (test_desktop.DesktopTests.test_render_group_separator) ... ok
test_reveal_handle_on_work_boundary (test_desktop.DesktopTests.test_reveal_handle_on_work_boundary) ... ok
test_separator_compact_axes (test_desktop.DesktopTests.test_separator_compact_axes) ... ok
test_snap_disabled_clamp_has_no_dock (test_desktop.DesktopTests.test_snap_disabled_clamp_has_no_dock) ... ok
test_snap_negative_monitor (test_desktop.DesktopTests.test_snap_negative_monitor) ... ok
test_snap_screen_and_corner_orientation (test_desktop.DesktopTests.test_snap_screen_and_corner_orientation) ... ok
test_tray_safe_non_windows (test_desktop.DesktopTests.test_tray_safe_non_windows) ... ok
test_all_media_modes_at_min_max_and_zero_background (test_media.MediaTests.test_all_media_modes_at_min_max_and_zero_background) ... ok
test_backend_only_default_loopback (test_media.MediaTests.test_backend_only_default_loopback) ... ok
test_clock_format_and_stable_tokens (test_media.MediaTests.test_clock_format_and_stable_tokens) ... ok
test_controller_requests_only_visible_audio (test_media.MediaTests.test_controller_requests_only_visible_audio) ... ok
test_controller_routes_media_away_from_system_monitor (test_media.MediaTests.test_controller_routes_media_away_from_system_monitor) ... ok
test_decode (test_media.MediaTests.test_decode) ... ok
test_denies_non_loopback_and_cleans_up (test_media.MediaTests.test_denies_non_loopback_and_cleans_up) ... ok
test_fft_peak (test_media.MediaTests.test_fft_peak) ... ok
test_integer_pcm_fallback (test_media.MediaTests.test_integer_pcm_fallback) ... ok
test_lazy_shared_worker_and_hide (test_media.MediaTests.test_lazy_shared_worker_and_hide) ... ok
test_missing_backend_and_restart (test_media.MediaTests.test_missing_backend_and_restart) ... ok
test_old_config_and_validated_media_fields (test_media.MediaTests.test_old_config_and_validated_media_fields) ... ok
test_silence_and_no_fft_in_wave_mode (test_media.MediaTests.test_silence_and_no_fft_in_wave_mode) ... ok
test_silent_vs_active_graph (test_media.MediaTests.test_silent_vs_active_graph) ... ok
test_atomic_failure_retains_original (test_model.ModelTests.test_atomic_failure_retains_original) ... ok
test_blending (test_model.ModelTests.test_blending) ... ok
test_clamping_and_bad_color (test_model.ModelTests.test_clamping_and_bad_color) ... ok
test_duplicate_ids (test_model.ModelTests.test_duplicate_ids) ... ok
test_empty_config_valid (test_model.ModelTests.test_empty_config_valid) ... ok
test_empty_panel_shape (test_model.ModelTests.test_empty_panel_shape) ... ok
test_layout (test_model.ModelTests.test_layout) ... ok
test_png_encoding (test_model.ModelTests.test_png_encoding) ... ok
test_reorder (test_model.ModelTests.test_reorder) ... ok
test_roundtrip (test_model.ModelTests.test_roundtrip) ... ok
test_shortcut_names (test_model.ModelTests.test_shortcut_names) ... ok
test_strict_schema (test_model.ModelTests.test_strict_schema) ... ok
test_base_cache_and_true_alpha (test_monitor.MonitorTests.test_base_cache_and_true_alpha) ... ok
test_clamp_and_layout (test_monitor.MonitorTests.test_clamp_and_layout) ... ok
test_cpu_priming_and_core_values (test_monitor.MonitorTests.test_cpu_priming_and_core_values) ... ok
test_disk_aggregate_shared_between_volumes (test_monitor.MonitorTests.test_disk_aggregate_shared_between_volumes) ... ok
test_formatting (test_monitor.MonitorTests.test_formatting) ... ok
test_gpu_and_missing_psutil (test_monitor.MonitorTests.test_gpu_and_missing_psutil) ... ok
test_gpu_ctypes_mapping (test_monitor.MonitorTests.test_gpu_ctypes_mapping) ... ok
test_missing_sensor_isolation (test_monitor.MonitorTests.test_missing_sensor_isolation) ... ok
test_network_aggregate_interface_change_and_member_reset (test_monitor.MonitorTests.test_network_aggregate_interface_change_and_member_reset) ... ok
test_network_two_intervals_and_reset (test_monitor.MonitorTests.test_network_two_intervals_and_reset) ... ok
test_placement_nonoverlap_negative_monitor (test_monitor.MonitorTests.test_placement_nonoverlap_negative_monitor) ... ok
test_ram_physical_memory (test_monitor.MonitorTests.test_ram_physical_memory) ... ok
test_rate_gap_and_nonmonotonic (test_monitor.MonitorTests.test_rate_gap_and_nonmonotonic) ... ok
test_service_lifecycle_and_shared_requests (test_monitor.MonitorTests.test_service_lifecycle_and_shared_requests) ... ok
test_unavailable_disk_io_is_unknown_and_restarts (test_monitor.MonitorTests.test_unavailable_disk_io_is_unknown_and_restarts) ... ok
test_widget_model_roundtrip_migration (test_monitor.MonitorTests.test_widget_model_roundtrip_migration) ... ok
test_widget_render_all_modes_and_missing_data (test_monitor.MonitorTests.test_widget_render_all_modes_and_missing_data) ... ok
test_widget_round_robin_draw_budget (test_monitor.MonitorTests.test_widget_round_robin_draw_budget) ... ok
test_widget_stale_reading_not_displayed_as_current (test_monitor.MonitorTests.test_widget_stale_reading_not_displayed_as_current) ... ok
test_custom_angular_directions (test_premium.PremiumVisuals.test_custom_angular_directions) ... ok
test_effect_margins_and_logical_coords (test_premium.PremiumVisuals.test_effect_margins_and_logical_coords) ... ok
test_effects_keep_opaque_icon (test_premium.PremiumVisuals.test_effects_keep_opaque_icon) ... ok
test_glow_and_shadow_outside_not_inside (test_premium.PremiumVisuals.test_glow_and_shadow_outside_not_inside) ... ok
test_native_blur_nonwindows_safe (test_premium.PremiumVisuals.test_native_blur_nonwindows_safe) ... ok
test_preview_does_not_mutate_saved_appearance (test_premium.PremiumVisuals.test_preview_does_not_mutate_saved_appearance) ... ok
test_three_color_stop_exact (test_premium.PremiumVisuals.test_three_color_stop_exact) ... ok
test_transition_interrupted_and_stops (test_premium.PremiumVisuals.test_transition_interrupted_and_stops) ... ok
test_v02_migration_and_full_roundtrip (test_premium.PremiumVisuals.test_v02_migration_and_full_roundtrip) ... ok
test_zoom_reserved_geometry_and_icon_sizes (test_premium.PremiumVisuals.test_zoom_reserved_geometry_and_icon_sizes) ... ok
test_default_style_applies_only_to_new_panel (test_profiles.ProfileControllerTests.test_default_style_applies_only_to_new_panel) ... ok
test_global_apply_is_single_persist_and_scope_only (test_profiles.ProfileControllerTests.test_global_apply_is_single_persist_and_scope_only) ... ok
test_global_apply_rolls_back_on_failed_save (test_profiles.ProfileControllerTests.test_global_apply_rolls_back_on_failed_save) ... ok
test_replace_profiles_clears_deleted_default_not_panel_style (test_profiles.ProfileControllerTests.test_replace_profiles_clears_deleted_default_not_panel_style) ... ok
test_replace_profiles_rolls_back_default_and_collection (test_profiles.ProfileControllerTests.test_replace_profiles_rolls_back_default_and_collection) ... ok
test_staged_profile_does_not_commit_or_trigger_gradient_callbacks (test_profiles.ProfileControllerTests.test_staged_profile_does_not_commit_or_trigger_gradient_callbacks) ... ok
test_all_presets_render_all_widgets_and_bar (test_profiles.ProfileTests.test_all_presets_render_all_widgets_and_bar) ... ok
test_apply_every_type_without_touching_data_or_layout (test_profiles.ProfileTests.test_apply_every_type_without_touching_data_or_layout) ... ok
test_builtin_collection_independent_and_valid (test_profiles.ProfileTests.test_builtin_collection_independent_and_valid) ... ok
test_config_legacy_and_full_roundtrip (test_profiles.ProfileTests.test_config_legacy_and_full_roundtrip) ... ok
test_custom_hotbar_label_color_and_font_size (test_profiles.ProfileTests.test_custom_hotbar_label_color_and_font_size) ... ok
test_import_wrong_format_invalid_rows_and_size_rejected (test_profiles.ProfileTests.test_import_wrong_format_invalid_rows_and_size_rejected) ... ok
test_limit_no_overwrite (test_profiles.ProfileTests.test_limit_no_overwrite) ... ok
test_malformed_style_clamped_and_whitelisted (test_profiles.ProfileTests.test_malformed_style_clamped_and_whitelisted) ... ok
test_normalize_reserved_ids_duplicates_and_name_controls (test_profiles.ProfileTests.test_normalize_reserved_ids_duplicates_and_name_controls) ... ok
test_profile_import_renames_collisions_and_never_replaces (test_profiles.ProfileTests.test_profile_import_renames_collisions_and_never_replaces) ... ok
test_scopes_preserve_unselected_fields (test_profiles.ProfileTests.test_scopes_preserve_unselected_fields) ... ok
test_style_profile_has_no_launch_or_device_data (test_profiles.ProfileTests.test_style_profile_has_no_launch_or_device_data) ... ok
test_widget_pill_normalized_and_hotbar_specific_fields_skipped (test_profiles.ProfileTests.test_widget_pill_normalized_and_hotbar_specific_fields_skipped) ... ok
test_antialiased_corner (test_renderer.RendererTests.test_antialiased_corner) ... ok
test_gradient_directions (test_renderer.RendererTests.test_gradient_directions) ... ok
test_half_opacity_and_highlight (test_renderer.RendererTests.test_half_opacity_and_highlight) ... ok
test_hover_does_not_change_background_opacity (test_renderer.RendererTests.test_hover_does_not_change_background_opacity) ... ok
test_icon_opaque_independent_of_background (test_renderer.RendererTests.test_icon_opaque_independent_of_background) ... ok
test_independent_border (test_renderer.RendererTests.test_independent_border) ... ok
test_modern_slider (test_renderer.RendererTests.test_modern_slider) ... ok
test_original_png_and_largest_ico (test_renderer.RendererTests.test_original_png_and_largest_ico) ... ok
test_premultiplied_bgra (test_renderer.RendererTests.test_premultiplied_bgra) ... ok
test_preset_palettes_and_preview (test_renderer.RendererTests.test_preset_palettes_and_preview) ... ok
test_shapes_orientations_and_sizes (test_renderer.RendererTests.test_shapes_orientations_and_sizes) ... ok
test_size_preserves_aspect_ratio (test_renderer.RendererTests.test_size_preserves_aspect_ratio) ... ok
test_v1_compatibility_and_roundtrip (test_renderer.RendererTests.test_v1_compatibility_and_roundtrip) ... ok
test_cancel_does_not_change_config (test_resize.ResizeControllerTests.test_cancel_does_not_change_config) ... ok
test_drag_preview_only_then_commit_once (test_resize.ResizeControllerTests.test_drag_preview_only_then_commit_once) ... ok
test_handle_hit_and_lock (test_resize.ResizeControllerTests.test_handle_hit_and_lock) ... ok
test_noop_resize_not_saved (test_resize.ResizeControllerTests.test_noop_resize_not_saved) ... ok
test_numeric_dimension_entry_clamp_and_sync (test_resize.ResizeControllerTests.test_numeric_dimension_entry_clamp_and_sync) ... ok
test_remember_settings_size_once (test_resize.ResizeControllerTests.test_remember_settings_size_once) ... ok
test_resize_with_settings_keeps_pending_appearance (test_resize.ResizeControllerTests.test_resize_with_settings_keeps_pending_appearance) ... ok
test_config_preservation_and_size_preferences (test_resize.ResizeGeometryTests.test_config_preservation_and_size_preferences) ... ok
test_dock_anchors (test_resize.ResizeGeometryTests.test_dock_anchors) ... ok
test_grip_is_inside_hit_region_for_all_docks (test_resize.ResizeGeometryTests.test_grip_is_inside_hit_region_for_all_docks) ... ok
test_hits_edges_and_excludes_shadow (test_resize.ResizeGeometryTests.test_hits_edges_and_excludes_shadow) ... ok
test_negative_monitor_and_work_limit (test_resize.ResizeGeometryTests.test_negative_monitor_and_work_limit) ... ok
test_northwest_opposite_anchor (test_resize.ResizeGeometryTests.test_northwest_opposite_anchor) ... ok
test_screen_fit_and_window_preferences (test_resize.ResizeGeometryTests.test_screen_fit_and_window_preferences) ... ok
test_session_no_incremental_drift (test_resize.ResizeGeometryTests.test_session_no_incremental_drift) ... ok
test_single_axis (test_resize.ResizeGeometryTests.test_single_axis) ... ok
test_southeast_and_minmax (test_resize.ResizeGeometryTests.test_southeast_and_minmax) ... ok
test_grip_clickable_even_when_invisible_background_and_lock (test_resize.ResizeVisualTests.test_grip_clickable_even_when_invisible_background_and_lock) ... ok
test_mask_cache_byte_budget (test_resize.ResizeVisualTests.test_mask_cache_byte_budget) ... ok
test_scaled_text_and_all_widget_extremes (test_resize.ResizeVisualTests.test_scaled_text_and_all_widget_extremes) ... ok
test_autohide_only_reveal_tab_joins_layer (test_window_layer.LayerControllerTests.test_autohide_only_reveal_tab_joins_layer) ... ok
test_context_switch_updates_settings_and_saves_once (test_window_layer.LayerControllerTests.test_context_switch_updates_settings_and_saves_once) ... ok
test_hidden_handle_covered_by_app_does_not_reveal (test_window_layer.LayerControllerTests.test_hidden_handle_covered_by_app_does_not_reveal) ... ok
test_only_visible_desktop_surfaces_join_layer (test_window_layer.LayerControllerTests.test_only_visible_desktop_surfaces_join_layer) ... ok
test_empty_group_no_op_duplicate_handles (test_window_layer.WindowLayerTests.test_empty_group_no_op_duplicate_handles) ... ok
test_failed_zorder_write_reported (test_window_layer.WindowLayerTests.test_failed_zorder_write_reported) ... ok
test_group_behind_programs_above_wallpaper (test_window_layer.WindowLayerTests.test_group_behind_programs_above_wallpaper) ... ok
test_legacy_config_modes_and_all_widgets_roundtrip (test_window_layer.WindowLayerTests.test_legacy_config_modes_and_all_widgets_roundtrip) ... ok
test_no_shell_bottom_fallback_is_stable (test_window_layer.WindowLayerTests.test_no_shell_bottom_fallback_is_stable) ... ok
test_passive_topmost_auxiliary_remains_noactivate (test_window_layer.WindowLayerTests.test_passive_topmost_auxiliary_remains_noactivate) ... ok
test_prepare_preserves_layered_and_tool_styles (test_window_layer.WindowLayerTests.test_prepare_preserves_layered_and_tool_styles) ... ok
test_repair_after_click_or_shell_reordering (test_window_layer.WindowLayerTests.test_repair_after_click_or_shell_reordering) ... ok
test_shell_host_discovery_prefers_visible_icon_host (test_window_layer.WindowLayerTests.test_shell_host_discovery_prefers_visible_icon_host) ... ok
test_show_desktop_and_return_to_application (test_window_layer.WindowLayerTests.test_show_desktop_and_return_to_application) ... ok
test_switch_back_to_topmost_restores_activation_policy (test_window_layer.WindowLayerTests.test_switch_back_to_topmost_restores_activation_policy) ... ok
test_sync_restores_only_registered_windows_when_desktop_active (test_window_layer.WindowLayerTests.test_sync_restores_only_registered_windows_when_desktop_active) ... ok
test_topmost_panel_can_switch_to_desktop (test_window_layer.WindowLayerTests.test_topmost_panel_can_switch_to_desktop) ... ok
test_zorder_flags_preserve_geometry_activation_and_owner (test_window_layer.WindowLayerTests.test_zorder_flags_preserve_geometry_activation_and_owner) ... ok

----------------------------------------------------------------------
Ran 140 tests in 6.520s

OK

```
