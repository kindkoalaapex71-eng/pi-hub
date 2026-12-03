@echo off
rem Builds the LearnHarness copy in learn\app. Run once, and again after its code changes. Takes a few minutes.
rem The hub (hub\learn_pc.py) starts it afterwards; nothing here starts a server.
cd /d "%~dp0..\learn\app"
set NEXT_TELEMETRY_DISABLED=1
if not exist node_modules call npm ci --no-audit --no-fund || goto fail
call npm run plugins:setup || goto fail
call npm run build || goto fail
echo.
echo LearnHarness is built. Open Learn on the Pi Hub and the hub will start it.
exit /b 0
:fail
echo.
echo The build stopped with an error (see above).
exit /b 1
