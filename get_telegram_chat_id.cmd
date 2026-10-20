@echo off
setlocal
cd /d "%~dp0"
echo Keep this window open and follow the live setup code it gives you.
echo This helper reads your bot identity and private chat ID. It sends no messages.
echo.
if exist "%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe" (
  "%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe" "%~dp0telegram_setup.py"
) else (
  where py >nul 2>nul
  if not errorlevel 1 (
    py -3 "%~dp0telegram_setup.py"
  ) else (
    echo Python was not found. Open this chat on the computer running Codex and use this helper there.
  )
)
echo.
pause
