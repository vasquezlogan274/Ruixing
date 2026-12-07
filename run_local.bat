@echo off
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"
title LUCKIN AI 点单台 · Streamlit 本地版

if not exist ".streamlit\secrets.toml" (
  echo.
  echo 还没有配置 Token。
  echo 请先执行：
  echo   copy .streamlit\secrets.toml.example .streamlit\secrets.toml
  echo 然后编辑 .streamlit\secrets.toml 填入 LUCKIN_MCP_TOKEN。
  echo.
  pause
  exit /b 1
)

echo.
echo 正在启动 Streamlit，本地地址通常为 http://localhost:8501
echo 按 Ctrl+C 停止。
echo.
python -m streamlit run streamlit_app.py
pause
