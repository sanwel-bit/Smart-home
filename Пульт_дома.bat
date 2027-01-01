@echo off
chcp 65001 >nul
title SmartHomeServer
cd /d "%~dp0"

:: Запускаем сервер в отдельном окне, чтобы скрипт мог подождать его готовности
start "SmartHome Backend" cmd /c "venv\Scripts\python.exe -m uvicorn main:app --host 0.0.0.0 --port 8000 || pause"

:: Ждём 2 секунды, пока FastAPI поднимется, и только потом открываем страницу
timeout /t 2 /nobreak >nul
start "" http://127.0.0.1:8000
