# GlasBar LU

**Customizable desktop shortcut bars & system widgets for Windows.**

[Русский README](README.ru.md) · [Releases](https://github.com/Synteriox/GlasBar_LU/releases) · [Issues](https://github.com/Synteriox/GlasBar_LU/issues) · [MIT License](LICENSE)

![GlasBar LU version](https://img.shields.io/badge/version-1.2.5--rc.2-5299bc) ![Platform](https://img.shields.io/badge/platform-Windows%2010%20%2F%2011%20x64-467ca8) ![License](https://img.shields.io/badge/license-MIT-3b9c77)

GlasBar LU is an independent desktop customization application by **[Synteriox](https://github.com/Synteriox)**. Create personal launch bars and modular desktop widgets with a glass-inspired visual style, flexible layouts and lightweight resource monitoring. It uses Python, Tkinter, Pillow, psutil and native Windows APIs; no Chromium or Electron runtime is required.

![GlasBar LU visual preview](VISUAL_PREVIEW.png)

*Illustrative preview rendered from the application: sample icons and readings, not a live Windows screenshot. The current version is a release candidate, not a declaration of full stability.*

## Features

| Area | Capabilities |
| --- | --- |
| Quick launch | Horizontal and vertical bars, app/file/folder/URL shortcuts, groups, separators, custom and high-resolution system icons; This PC, Recycle Bin, File Explorer and Control Panel presets |
| Appearance | Transparency independent of icons and text, gradients, palette, shapes, borders, glow, shadows, animation and experimental native blur |
| Layout | Drag and resize widgets, docking and snapping, placement on the desktop or above windows, automatic hiding and position locking |
| Monitoring | CPU with per-core activity, RAM, GPU utilization/VRAM, network and disk, top four processes by CPU or working-set memory, separate process manager |
| Widgets | Digital and analog clocks, audio waveform/bars/dots, optional city weather |
| Personalization | Appearance presets, named workspaces, automatic local saving, JSON export/import, optional Windows startup |
| Gaming | Fullscreen detection or manual pause to hide widgets and suspend monitoring; resume the previous layout afterward |
| GPU & shell | NVIDIA, AMD and Intel adapter detection through DXGI when available; WinRust 0.9.0 compatibility measures |

GPU counters and temperatures depend on driver and sensor support. The process manager is a separate application feature, not a replacement installed over Windows Task Manager. The automatic game mode detects fullscreen applications rather than specific game titles. Native glass blur is experimental.

## Interface

![Management window](UI_PREVIEW.png)
![Settings window](UI_SETTINGS_PREVIEW.png)

*Management and settings previews are from an earlier version (V1.2.0) and may differ slightly from RC2. The application UI is currently Russian; this documentation is available in English and Russian.*

## System requirements

- Windows 10 or Windows 11, x64, with a working desktop shell. Administrator rights are generally not required.
- For running from source/building: CPython 3.11 x64 with Tcl/Tk and the Python launcher. For building the installer: Inno Setup 6 (6.3+).
- Internet access for source dependency installation and optional weather/geocoding. The compiled EXE does not need a separate Python installation.
- WASAPI loopback requires a compatible Windows audio device; GPU metrics require supported drivers. Some integrations may be unavailable.

## Installation and first run

1. Open [GitHub Releases](https://github.com/Synteriox/GlasBar_LU/releases) and choose an available verified release. If no binaries have been published, use the source instructions below.
2. Back up existing settings and review [the disclaimer](DISCLAIMER.md). Check hashes against the corresponding release's checksum file. Builds may be unsigned; do not disable Windows security protections.
3. Run `GlasBar_LU_Setup_x64.exe`, or extract the portable package and launch `Start_Portable.cmd` alongside the EXE. Keep the supplied license and third-party notices with it.
4. From the management window, choose `+ Панель` (add bar) or `+ Виджет` (add widget). Right-click a bar to add shortcuts or customize its appearance. Use `+ Системные` for system shortcuts in the settings.

## Run from source

Clone the repository or extract its complete source ZIP. Open PowerShell in its root:

```powershell
py -3.11 --version
.\Start_GlasBar_LU.cmd
```

The launcher checks Python/Tcl/Tk and offers missing dependency installation. For manual launch:

```powershell
py -3.11 -m pip install -r requirements.txt
py -3.11 -m pip install -r requirements-audio.txt  # optional audio support
py -3.11 -E -P .\GlasBar_LU.pyw --portable
```

## Build EXE and installer

Build on Windows, not by cross-compiling on Linux. From a fresh source directory with Python 3.11 x64 and Inno Setup 6 installed:

```powershell
.\Build_Release_Windows.cmd
```

For EXE only use `Build_EXE_Windows.cmd`; after its successful completion, use `Build_Installer_Windows.cmd` if needed. The scripts use an isolated virtual environment, test suite and packaged smoke test. Output: `dist\V1.2.5-rc.2\`, containing the EXE, installer (if requested), build reports, license files and checksums. Existing verified release folders are never overwritten. See [Windows build guide](BUILD_WINDOWS.md) and [publication guide (RU)](docs/PUBLISH_GITHUB_RU.md) before publishing binaries.

## Configuration and privacy

- Installed mode: `%APPDATA%\GlasBar LU\config.json`.
- Portable mode: `config.json` alongside the EXE or source entry point.
- Export JSON before upgrading. Existing configuration is preserved on normal uninstall; do not run two versions simultaneously.
- Monitoring and audio processing are local. Optional weather sends city search or saved coordinates to Open-Meteo. See [Privacy](PRIVACY.md) for details.

The weather widget shows the provider domain and offers a source link in its context menu. Weather data by [Open-Meteo](https://open-meteo.com/) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); geocoding based on [GeoNames](https://www.geonames.org/). The configured free API is intended for non-commercial usage. Commercial use requires reviewing and meeting [provider terms](https://open-meteo.com/en/terms). No warranty is made about weather data accuracy.

## Development and testing

```powershell
py -3.11 -m unittest discover -s tests -q
py -3.11 -m compileall -q glasbar tests tools GlasBar_LU.pyw
py -3.11 -E -P .\GlasBar_LU.pyw --self-test .\smoke-local.json
```

The source package contains the full GlasBar LU application source, build scripts, tests and original project assets. Automated tests cover configuration, rendering, UI, native-integration models and build safeguards. Native Windows behavior, GPU sensors, WASAPI, WinRust and installer installation/uninstallation still need real-machine checks. Performance depends on active widgets, hardware, drivers and settings; no fixed RAM or CPU limit is guaranteed.

- [Test report (RU)](TEST_REPORT.md) · [Windows acceptance checklist (RU)](WINDOWS_TEST_CHECKLIST.md)
- [Release history (RU)](docs/RELEASE_HISTORY_RU.md) · [Release notes (EN/RU)](docs/RELEASE_NOTES.md)
- [Contributing](CONTRIBUTING.md) · [Report an issue](https://github.com/Synteriox/GlasBar_LU/issues)

## License and disclaimer

Copyright © 2026 **Synteriox**. GlasBar LU is open-source under the [MIT License](LICENSE). It may be used, modified and redistributed subject to that license. This [project repository](https://github.com/Synteriox/GlasBar_LU) contains the complete application source; external components remain subject to their own terms.

**Provided as is, without warranties.** To the extent allowed by applicable law, the author is not responsible for damage, data loss, system failures or other consequences of installation or use. Mandatory statutory rights and liability remain unaffected. See [full disclaimer](DISCLAIMER.md) and [third-party notices](THIRD_PARTY_NOTICES.md). GlasBar LU is not affiliated with Microsoft or other third-party vendors.
