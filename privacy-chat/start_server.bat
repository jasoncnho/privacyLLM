@echo off
echo Starting Privacy Chat MVP Server...

:: Start the FastAPI uvicorn server in a new window
start "Privacy Chat Server" py -m uvicorn app:app --host 127.0.0.1 --port 8000

:: Wait 2 seconds to let the server boot up
timeout /t 2 /nobreak > NUL

:: Open the default web browser to the app
echo Opening browser to http://127.0.0.1:8000/
start http://127.0.0.1:8000/
