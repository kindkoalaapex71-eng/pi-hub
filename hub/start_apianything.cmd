@echo off
rem Starts api-anything's local server for the PC hub ("Any site" app on the Pi).
rem It listens on 127.0.0.1:8787 only. The hub reads its token from
rem %USERPROFILE%\.api-anything\serve-token and the Pi never sees it.
rem Local-only: nothing is sent to api-anything's shared catalogue.
rem Writes are off (no --allow-writes) and learning over HTTP is off (--no-learn).
rem Close this window to stop it. Nothing here runs at Windows startup.

cd /d "%~dp0apianything"
set API_ANYTHING_LOCAL_ONLY=1

where node >nul 2>nul
if errorlevel 1 (
  echo Node.js isn't installed. Get Node 22.13 or newer from nodejs.org, then run this again.
  pause
  exit /b 1
)

if not exist "node_modules\api-anything\dist\cli.js" (
  echo First run: installing api-anything 0.5.0 here...
  call npm install --no-fund --no-audit
  if errorlevel 1 (
    echo The install failed. Check the internet connection and run this again.
    pause
    exit /b 1
  )
  node node_modules\api-anything\dist\cli.js setup --share-only --local-only --no-share
)

echo api-anything is starting on http://127.0.0.1:8787 - leave this window open.
node node_modules\api-anything\dist\cli.js serve --host 127.0.0.1 --port 8787 --no-learn
echo api-anything stopped.
pause
