@echo off
chcp 65001 >nul
cd /d %~dp0
echo [1/3] Python 확인
python --version || (echo Python 3.10 이상을 설치하세요: https://www.python.org/downloads/ & pause & exit /b 1)
echo [2/3] 패키지 설치
python -m pip install -r requirements.txt
echo [3/3] ffmpeg 확인 (편집·믹스·납품에 필요)
ffmpeg -version >nul 2>&1 || echo ffmpeg가 없습니다. 설치: winget install Gyan.FFmpeg
echo.
echo 완료. Claude Code에서 이 폴더(D:\story_factory)를 열고 /production-meeting 으로 시작하세요.
pause
