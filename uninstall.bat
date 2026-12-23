@echo off
REM ODF Windows Uninstaller
REM Removes binary, Start Menu shortcuts, and optionally user data.

set INSTALL_DIR=%LOCALAPPDATA%\ODF
set START_MENU=%APPDATA%\Microsoft\Windows\Start Menu\Programs\ODF
set CONFIG_DIR=%APPDATA%\ODF
set CACHE_DIR=%LOCALAPPDATA%\ODF\Cache
set DATA_DIR=%APPDATA%\ODF

echo ODF Uninstaller
echo ===============
echo Binary:     %INSTALL_DIR%\ODF.exe
echo Start Menu: %START_MENU%
echo Config:     %CONFIG_DIR%
echo Cache:      %CACHE_DIR% (includes AI model ~130MB)
echo Data:       %DATA_DIR% (search index)
echo.

choice /C YN /M "Remove binary & Start Menu shortcuts? [Y/N] "
if errorlevel 2 goto skip_binary

echo Removing binary...
if exist "%INSTALL_DIR%\ODF.exe" del /f /q "%INSTALL_DIR%\ODF.exe"
if exist "%INSTALL_DIR%" rmdir /s /q "%INSTALL_DIR%" 2>nul

echo Removing Start Menu shortcuts...
if exist "%START_MENU%" rmdir /s /q "%START_MENU%" 2>nul

echo Binary & shortcuts removed.

:skip_binary
echo.
choice /C YN /M "Also remove ALL user data (config, index, model cache)? [Y/N] "
if errorlevel 2 goto skip_data

echo Removing user data...
if exist "%CONFIG_DIR%" rmdir /s /q "%CONFIG_DIR%" 2>nul
if exist "%CACHE_DIR%" rmdir /s /q "%CACHE_DIR%" 2>nul
if exist "%DATA_DIR%" rmdir /s /q "%DATA_DIR%" 2>nul

echo All user data removed.
goto done

:skip_data
echo.
echo Kept user data at:
echo   %CONFIG_DIR%
echo   %CACHE_DIR%
echo   %DATA_DIR%
echo Remove manually later if desired.

:done
echo.
echo Uninstall complete.
pause