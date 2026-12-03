@echo off
setlocal EnableExtensions
cd /d "%~dp0"

echo.
echo ============================================================
echo   Shelby Recovery Tool 2.2 - build (portable single EXE)
echo ============================================================
echo.

where python >nul 2>nul
if errorlevel 1 (
    echo [FAIL] Python was not found on PATH.
    echo        Install Python 3.11+ 64-bit and enable "Add to PATH".
    exit /b 1
)

python -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)"
if errorlevel 1 (
    echo [FAIL] Python 3.11 or newer is required.
    exit /b 1
)

echo [1/5] Installing build requirements...
python -m pip install --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto :fail

echo [2/5] Generating the icon set from ui\brand.py...
python assets\make_icon.py
if errorlevel 1 goto :fail

echo [3/5] Running the source self-test...
python main.py --selftest
if errorlevel 1 goto :fail

echo [4/5] Building the portable one-file executable...
if exist "dist" (
    del /q /f "dist\*" >nul 2>nul
    for /d %%D in ("dist\*") do rmdir /s /q "%%D"
)
if exist "dist\Shelby_Recovery_Tool_v2.2.exe" (
    echo [FAIL] Could not clear dist - close any running copy of the tool.
    goto :fail
)
python -m PyInstaller --clean --noconfirm Shelby_Recovery_Tool.spec
if errorlevel 1 goto :fail

if not exist "dist\Shelby_Recovery_Tool_v2.2.exe" (
    echo [FAIL] dist\Shelby_Recovery_Tool_v2.2.exe was not produced.
    goto :fail
)

echo [5/5] Running the frozen self-test...
"dist\Shelby_Recovery_Tool_v2.2.exe" --selftest
if errorlevel 1 goto :fail

if not exist "dist\data\selftest_report.txt" (
    echo [FAIL] The frozen build did not create its portable data folder.
    goto :fail
)

rem The portable data folder is created on first launch. Remove the build-time
rem copy so dist ships as one file.
rmdir /s /q "dist\data"

echo.
echo ============================================================
echo   BUILD OK
echo   Executable : dist\Shelby_Recovery_Tool_v2.2.exe
echo   Portable   : a "data" folder is created beside the EXE
echo                on first launch (settings, logs, history)
echo   Fallback   : %%APPDATA%%\ShelbyRecoveryTool when read-only
echo ============================================================
exit /b 0

:fail
echo.
echo ============================================================
echo   BUILD FAILED - see the messages above.
echo ============================================================
exit /b 1
