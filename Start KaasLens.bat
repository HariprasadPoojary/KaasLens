@echo off
setlocal DisableDelayedExpansion
pushd "%~dp0" || goto :failed
if not exist "uv.lock" goto :incomplete
if not exist "app\__main__.py" goto :incomplete
for %%I in (uv.exe) do set "UV_EXE=%%~$PATH:I"
if not defined UV_EXE goto :missing
echo Starting KaasLens. The first run may download Python and dependencies.
"%UV_EXE%" run --locked --no-dev python -m app --open
if errorlevel 1 goto :failed
popd
exit /b 0

:missing
echo Install uv from https://docs.astral.sh/uv/getting-started/installation/
echo Then reopen this folder and double-click Start KaasLens again.
goto :stop

:incomplete
echo Extract the entire KaasLens ZIP to a writable folder before starting.
goto :stop

:failed
echo KaasLens could not start. Check the error above and see README.md.
:stop
pause
exit /b 1
