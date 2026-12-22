@echo off
where ollama >nul 2>nul
if errorlevel 1 (
  echo Install and launch Ollama for Windows first: https://ollama.com/download/windows
  pause
  exit /b 1
)
ollama pull qwen3-vl:8b-instruct-q4_K_M
if errorlevel 1 (
  echo Could not download the model. Check that the local Ollama app is running and there is free disk space.
  pause
  exit /b 1
)
ollama pull gemma4:12b
if errorlevel 1 (
  echo Could not download Gemma 4 12B.
  pause
  exit /b 1
)
echo Gemma and Qwen are ready. Open or return to the Vienna Local app.
pause
