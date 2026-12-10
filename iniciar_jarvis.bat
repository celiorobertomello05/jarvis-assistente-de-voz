@echo off
rem Inicia o Jarvis em segundo plano (sem janela).
cd /d "%~dp0"
start "" pythonw jarvis_fundo.py
