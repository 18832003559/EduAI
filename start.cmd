@echo off
setlocal
set EDUAI_MODEL_HOSTS=api.openai.com,api.deepseek.com,open.bigmodel.cn
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  python -m venv .venv || goto error
)
.venv\Scripts\python.exe -m pip install -r requirements.txt || goto error
if not exist node_modules\.bin\vite.cmd (
  call npm.cmd ci --registry=https://registry.npmjs.org || goto error
)
call npm.cmd run build || goto error
.venv\Scripts\python.exe run.py || goto error
exit /b 0
:error
echo EduAI could not start. See the error above.
pause
exit /b 1
