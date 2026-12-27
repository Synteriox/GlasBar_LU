# Third-party notices / Сторонние компоненты

The MIT license in this repository covers GlasBar LU's own source and documentation; it does not relicense third-party software, system icons, trademarks, data or services. The source archive includes dependency declarations, not the third-party Python distributions themselves. Binary distributors must review the exact version-specific notices and preserve all required license and attribution texts. A build creates a `THIRD_PARTY_LICENSES/` directory with a best-effort inventory of available installed license files; inspect `INDEX.json` and fill any missing or upstream-specific obligations before distributing binaries.

Лицензия MIT распространяется на собственные исходники и документацию GlasBar LU, а не переоформляет лицензии библиотек, системных иконок, товарных знаков, данных и сервисов. В исходном архиве — списки зависимостей, но не дистрибутивы сторонних библиотек. Перед публикацией бинарников проверьте лицензии фактически включённых версий. Сборка формирует `THIRD_PARTY_LICENSES/` с найденными текстами лицензий; проверьте `INDEX.json`, дополните недостающие уведомления и соблюдайте условия компонентов.

| Component / Компонент | Role / Назначение | Upstream / Условия |
| --- | --- | --- |
| CPython, Tkinter, Tcl/Tk | Runtime and GUI | [Python licenses](https://docs.python.org/3/license.html), [Tcl/Tk licenses](https://www.tcl.tk/software/tcltk/license.html) |
| Pillow | Image rendering | [Upstream](https://github.com/python-pillow/Pillow) |
| psutil | System monitoring | [Upstream](https://github.com/giampaolo/psutil) |
| PyAudioWPatch, PortAudio | Optional Windows WASAPI loopback | [PyAudioWPatch](https://github.com/s0d3s/PyAudioWPatch), [PortAudio](https://www.portaudio.com/) |
| PyInstaller | Windows packaging | [License and bootloader exception](https://pyinstaller.org/en/stable/license.html) |
| Inno Setup | Installer compiler and setup engine | [Official website / license](https://jrsoftware.org/isinfo.php) |
| Windows system icons, DXGI, PDH, NVML | Native integrations (obtained from the user's system; availability varies) | Applicable Microsoft and GPU vendor terms |
| WinRust | Optional third-party shell; not bundled | [WinRust repository](https://github.com/HuhDept/WinRust) |

See `requirements.txt`, `requirements-audio.txt`, `requirements-build.txt` and the generated `DEPENDENCIES_RESOLVED.txt` for dependency versions. The package inventory is not an exhaustive audit of embedded native libraries. Inno Setup is not included in the repository; ensure its applicable terms permit your intended distribution.

## Weather / Погода

Weather data by [Open-Meteo.com](https://open-meteo.com/) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); city data via Open-Meteo geocoding (based on [GeoNames](https://www.geonames.org/)). GlasBar LU formats these values and labels for display. See [Open-Meteo data licensing](https://open-meteo.com/en/license) and [API terms](https://open-meteo.com/en/terms). The configured open-access API is for non-commercial usage; review the service terms and arrange an appropriate service configuration before commercial use. The project source license does not grant API access rights.

Данные погоды: Open-Meteo, CC BY 4.0; поиск городов — геокодирование Open-Meteo на основе GeoNames. Приложение форматирует данные и подписи для отображения. Бесплатный настроенный API предназначен для некоммерческого использования. Для коммерческого использования проверьте условия сервиса и отдельно предусмотрите разрешённый способ доступа.

Windows, NVIDIA, AMD, Intel and other third-party names and marks identify their respective products and owners. There is no affiliation, endorsement or sponsorship implied.
