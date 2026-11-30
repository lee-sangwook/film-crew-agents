# Story Factory (film-crew-agents) PC 설치 — Windows PowerShell에 한 줄 붙여 넣기로 실행:
#   irm https://raw.githubusercontent.com/lee-sangwook/film-crew-agents/claude/fervent-gauss-98kv17/install_pc.ps1 | iex
# 하는 일: Git·Python·Node.js·ffmpeg(없을 때만) 설치 → %USERPROFILE%\Claude\film-crew-agents에 프로젝트 받기(있으면 업데이트)
#         → Python 패키지 → Gemini CLI → Google 로그인 화면 → 연결 확인
& {
    $Branch = "claude/fervent-gauss-98kv17"
    $Repo = "https://github.com/lee-sangwook/film-crew-agents.git"
    $Base = Join-Path $env:USERPROFILE "Claude"
    $Dir = Join-Path $Base "film-crew-agents"

    function Step($m) { Write-Host ""; Write-Host "== $m" -ForegroundColor Cyan }
    function Fail($m) { Write-Host ""; Write-Host "!! $m" -ForegroundColor Red; Write-Host "이 창의 내용을 캡처해서 Claude에게 보여 주세요." }
    function Refresh-Path {
        $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" +
                    [Environment]::GetEnvironmentVariable("Path", "User") + ";" + (Join-Path $env:APPDATA "npm")
    }
    function Has-Python {
        try { $v = & python --version 2>&1; return ("$v" -match "Python 3") } catch { return $false }
    }
    function Install($id, $name) {
        Write-Host "$name 설치 중... (관리자 권한 창이 뜨면 '예')"
        winget install -e --id $id --accept-source-agreements --accept-package-agreements --silent
        Refresh-Path
    }

    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
        Fail "winget이 없습니다. Microsoft Store에서 '앱 설치 관리자(App Installer)'를 설치한 뒤 다시 실행하세요."
        return
    }

    Step "1/6 필요한 프로그램 확인"
    Refresh-Path
    if (Get-Command git -ErrorAction SilentlyContinue) { Write-Host "Git 있음" } else { Install "Git.Git" "Git" }
    if (Has-Python) { Write-Host "Python 있음" } else { Install "Python.Python.3.12" "Python" }
    if (Get-Command node -ErrorAction SilentlyContinue) { Write-Host "Node.js 있음" } else { Install "OpenJS.NodeJS.LTS" "Node.js" }
    if (Get-Command ffmpeg -ErrorAction SilentlyContinue) { Write-Host "ffmpeg 있음" } else { Install "Gyan.FFmpeg" "ffmpeg" }
    Refresh-Path
    foreach ($c in "git", "node", "npm") {
        if (-not (Get-Command $c -ErrorAction SilentlyContinue)) {
            Fail "$c 를 찾지 못했습니다. PowerShell 창을 닫고 새로 연 뒤 같은 한 줄을 다시 붙여 넣으세요."
            return
        }
    }
    if (-not (Has-Python)) {
        Fail "Python을 찾지 못했습니다. PowerShell 창을 닫고 새로 연 뒤 같은 한 줄을 다시 붙여 넣으세요."
        return
    }

    Step "2/6 프로젝트 받기 → $Dir"
    New-Item -ItemType Directory -Force -Path $Base | Out-Null
    if (Test-Path (Join-Path $Dir ".git")) {
        git -C $Dir fetch origin $Branch
        git -C $Dir checkout $Branch
        git -C $Dir pull --ff-only origin $Branch
    } else {
        git clone -b $Branch $Repo $Dir
    }
    if (-not (Test-Path (Join-Path $Dir "gemini.py"))) { Fail "프로젝트를 받지 못했습니다."; return }
    Set-Location $Dir

    Step "3/6 Python 패키지 설치"
    python -m pip install -r requirements.txt
    if ($LASTEXITCODE -ne 0) { Fail "Python 패키지 설치 실패"; return }

    Step "4/6 Gemini CLI 설치"
    npm install -g @google/gemini-cli
    Refresh-Path
    if (-not (Get-Command gemini -ErrorAction SilentlyContinue)) { Fail "Gemini CLI 설치 실패"; return }

    Step "5/6 Google 로그인"
    if (Test-Path (Join-Path $env:USERPROFILE ".gemini\oauth_creds.json")) {
        Write-Host "이미 로그인되어 있습니다."
    } else {
        Write-Host "곧 Gemini 화면이 열립니다."
        Write-Host "  1) 'Login with Google'을 고르고 Enter → 브라우저에서 개인 Google 계정으로 로그인"
        Write-Host "  2) 로그인이 끝나 Gemini 입력창이 보이면 /quit 입력 후 Enter"
        Read-Host "준비되면 Enter"
        gemini
    }

    Step "6/6 연결 확인"
    python gemini.py ping
    if ($LASTEXITCODE -eq 0) {
        Write-Host ""
        Write-Host "설치 완료. 프로젝트 폴더: $Dir" -ForegroundColor Green
    } else {
        Fail "연결 확인 실패"
    }
}
