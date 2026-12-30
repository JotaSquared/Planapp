@echo off
cd /d "%~dp0"
if not exist .env (
  powershell -NoProfile -Command "$a=[guid]::NewGuid().ToString('N'); $b=[guid]::NewGuid().ToString('N')+[guid]::NewGuid().ToString('N'); Set-Content -Encoding ascii .env -Value @(('DB_PASSWORD='+$a),('SECRET_KEY='+$b))"
  if errorlevel 1 exit /b 1
)
docker compose up --build -d
if errorlevel 1 (
  echo Comprueba Docker Desktop y el registro anterior.
  pause
  exit /b 1
)
powershell -NoProfile -Command "foreach($i in 1..60){try{if((Invoke-RestMethod 'http://localhost:8000/api/v1/health').db){Start-Process 'http://localhost:8000';exit 0}}catch{}; Start-Sleep 2};exit 1"
if errorlevel 1 (
  docker compose logs api
  pause
)
