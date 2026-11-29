@echo off
chcp 65001 >nul
cd /d %~dp0
echo [1/4] Python 확인
python --version || (echo Python 3.10 이상을 설치하세요: https://www.python.org/downloads/ & pause & exit /b 1)
echo [2/4] 패키지 설치
python -m pip install -r requirements.txt
echo [3/4] ffmpeg 확인 (편집·믹스·납품에 필요)
ffmpeg -version >nul 2>&1 || echo ffmpeg가 없습니다. 설치: winget install Gyan.FFmpeg
echo [4/4] MiniMax 키 확인
if "%MINIMAX_API_KEY%"=="" (echo MINIMAX_API_KEY가 없습니다. M Plan 키를 넣으세요: setx MINIMAX_API_KEY "sk-cp-..." ^(새 창부터 적용^)) else (python llm.py ping)
where gemini >nul 2>&1 && (python gemini.py status) || echo ^(선택^) Gemini 영상 검수: npm i -g @google/gemini-cli 후 gemini 실행 ^(Login with Google^)
where codex >nul 2>&1 && (python crosscheck.py status) || echo ^(선택^) Codex 교차 검수: npm i -g @openai/codex 후 codex login ^(ChatGPT 로그인^)
if not "%ANTHROPIC_API_KEY%"=="" echo 주의: ANTHROPIC_API_KEY가 설정되어 있습니다. 구독으로만 쓰려면 지우세요 ^(API 과금^).
echo.
echo 완료. Claude Code에서 이 폴더를 열고 /production-meeting 으로 시작하세요. 업데이트: git pull
pause
