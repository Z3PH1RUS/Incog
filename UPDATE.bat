@echo off
cd /d "%~dp0"
pythonw "%~dp0UPDATE.pyw" 2>nul && exit /b 0
pyw "%~dp0UPDATE.pyw" 2>nul && exit /b 0
py -3 "%~dp0UPDATE.pyw" 2>nul && exit /b 0
python "%~dp0UPDATE.pyw" 2>nul && exit /b 0
echo Double-click UPDATE.pyw in this Incog folder (the one with RUN.pyw).
pause
