@echo off
setlocal DisableDelayedExpansion
rem All source paths are anchored to this script, not the shell's working directory.
if not exist "%~dp0GlasBar_LU.pyw" goto sourcefailed
if not exist "%~dp0glasbar\__init__.py" goto sourcefailed
if not exist "%~dp0glasbar\runtime_env.py" goto sourcefailed
if not exist "%~dp0tools\launch_check.py" goto sourcefailed
if not exist "%~dp0requirements.txt" goto sourcefailed
if not exist "%~dp0requirements-audio.txt" goto sourcefailed
where py.exe >nul 2>nul
if errorlevel 1 goto python
py -3.11 -E -P -c "import sys; assert sys.version_info[:2] == (3,11)" >nul 2>nul
if errorlevel 1 goto python
py -3.11 -E -P "%~dp0tools\launch_check.py"
if "%ERRORLEVEL%"=="20" goto tclfailed
if not "%ERRORLEVEL%"=="0" goto sourcefailed
py -3.11 -E -P -c "import PIL, psutil; from PIL import Image,ImageTk; assert (10,4) <= tuple(map(int,PIL.__version__.split('.')[:2])) < (14,0); assert (5,9) <= tuple(map(int,psutil.__version__.split('.')[:2])) < (8,0)" >nul 2>nul
if not errorlevel 1 goto ready
choice /M "GlasBar LU needs Pillow and psutil. Install them now"
if errorlevel 2 exit /b 1
py -3.11 -E -P -m pip --version >nul 2>nul
if errorlevel 1 py -3.11 -E -P -m ensurepip --upgrade
py -3.11 -E -P -m pip install --user -r "%~dp0requirements.txt"
if errorlevel 1 goto failed
:ready
py -3.11 -E -P -c "import PIL, psutil; from PIL import Image,ImageTk; assert (10,4) <= tuple(map(int,PIL.__version__.split('.')[:2])) < (14,0); assert (5,9) <= tuple(map(int,psutil.__version__.split('.')[:2])) < (8,0)" >nul 2>nul
if errorlevel 1 goto failed
py -3.11 -E -P -c "import pyaudiowpatch" >nul 2>nul
if not errorlevel 1 goto audioready
choice /M "Install optional audio visualizer support (PyAudioWPatch)"
if errorlevel 2 goto audioready
py -3.11 -E -P -m pip --version >nul 2>nul
if errorlevel 1 py -3.11 -E -P -m ensurepip --upgrade
py -3.11 -E -P -m pip install --user -r "%~dp0requirements-audio.txt"
if errorlevel 1 echo Audio support not installed. Other widgets will still work.
:audioready
where pyw.exe >nul 2>nul
if errorlevel 1 goto consolepy
start "" pyw.exe -3.11 -E -P "%~dp0GlasBar_LU.pyw" --portable
exit /b 0
:consolepy
py -3.11 -E -P "%~dp0GlasBar_LU.pyw" --portable
exit /b %errorlevel%
:python
where python.exe >nul 2>nul
if errorlevel 1 goto missing
python -E -P -c "import sys; assert sys.version_info[:2] == (3,11)" >nul 2>nul
if errorlevel 1 goto missing
python -E -P "%~dp0tools\launch_check.py"
if "%ERRORLEVEL%"=="20" goto tclfailed
if not "%ERRORLEVEL%"=="0" goto sourcefailed
python -E -P -c "import PIL, psutil; from PIL import Image,ImageTk; assert (10,4) <= tuple(map(int,PIL.__version__.split('.')[:2])) < (14,0); assert (5,9) <= tuple(map(int,psutil.__version__.split('.')[:2])) < (8,0)" >nul 2>nul
if not errorlevel 1 goto pythonready
choice /M "GlasBar LU needs Pillow and psutil. Install them now"
if errorlevel 2 exit /b 1
python -E -P -m pip --version >nul 2>nul
if errorlevel 1 python -E -P -m ensurepip --upgrade
python -E -P -m pip install --user -r "%~dp0requirements.txt"
if errorlevel 1 goto failed
:pythonready
python -E -P -c "import PIL, psutil; from PIL import Image,ImageTk; assert (10,4) <= tuple(map(int,PIL.__version__.split('.')[:2])) < (14,0); assert (5,9) <= tuple(map(int,psutil.__version__.split('.')[:2])) < (8,0)" >nul 2>nul
if errorlevel 1 goto failed
python -E -P -c "import pyaudiowpatch" >nul 2>nul
if not errorlevel 1 goto audio_pythonready
choice /M "Install optional audio visualizer support (PyAudioWPatch)"
if errorlevel 2 goto audio_pythonready
python -E -P -m pip --version >nul 2>nul
if errorlevel 1 python -E -P -m ensurepip --upgrade
python -E -P -m pip install --user -r "%~dp0requirements-audio.txt"
if errorlevel 1 echo Audio support not installed. Other widgets will still work.
:audio_pythonready
python -E -P "%~dp0GlasBar_LU.pyw" --portable
exit /b %errorlevel%

:sourcefailed
echo Could not load the GlasBar LU source files.
echo Extract the ENTIRE archive to a normal folder. Keep the glasbar and tools folders next to Start_GlasBar_LU.cmd.
echo Do not repair Python just for this error. Review the details above.
pause
exit /b 1
:tclfailed
echo Tcl/Tk initialization failed. Check the details above.
echo Test it in PowerShell: py -3.11 -E -P -m tkinter
pause
exit /b 1
:missing
echo Python 3.11 with Tcl/Tk is required. Install it from python.org.
pause
exit /b 1
:failed
echo Could not install or import Pillow and psutil. Review the error above.
pause
exit /b 1
