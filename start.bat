@echo off
rem 本文件为 UTF-8 编码，先切 UTF-8 代码页，否则下方中文提示会乱码
chcp 65001 >nul
title 名将杀 Agent
cd /d "%~dp0"

rem Python 解释器：默认 myenv，不存在则回退到 PATH 中的 python
set "PY=G:\CONDA\Anaconda3\envs\myenv\python.exe"
if not exist "%PY%" set "PY=python"

echo ============================================
echo   名将杀 Agent (开发模式) 启动中 ...
echo   入口: python -m src.main
echo ============================================
echo.

"%PY%" -m src.main

echo.
echo --------------------------------------------
echo 程序已退出。若启动失败，请检查：
echo   1. Python 路径存在（或 PATH 中有 python）
echo   2. 依赖已安装: conda env create -f environment.yml
echo --------------------------------------------
pause
