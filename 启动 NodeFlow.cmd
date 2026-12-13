@echo off
setlocal
title NodeFlow
pushd "%~dp0"
where python >nul 2>&1
if errorlevel 1 (
    py -3 -X utf8 server.py
) else (
    python -X utf8 server.py
)
if errorlevel 1 pause
popd
