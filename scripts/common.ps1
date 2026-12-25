$ErrorActionPreference = 'Stop'
$script:ProjectRoot = Split-Path $PSScriptRoot -Parent
$script:BackendRoot = Join-Path $script:ProjectRoot 'backend\tldr_backend'
$script:FrontendRoot = Join-Path $script:ProjectRoot 'frontend\tldr-frontend'
$script:PythonExe = Join-Path $script:ProjectRoot 'backend\.venv\Scripts\python.exe'
function Import-LocalConfiguration {
    param([string]$Path = '')
    $config = if ($Path) { (Resolve-Path -LiteralPath $Path).Path } else { Join-Path $script:ProjectRoot '.env.local' }
    if (-not (Test-Path -LiteralPath $config)) { return }
    $allowed = @('ELEVENLABS_API_KEY', 'ELEVENLABS_VOICE_ID', 'GEMINI_API_KEY', 'TLDR_GEMINI_MODEL', 'TLDR_FREE_PROJECT_ACK', 'TLDR_DATA_TERMS_ACK', 'TLDR_OLLAMA_EMBEDDINGS', 'OLLAMA_NO_CLOUD', 'TESSERACT_CMD', 'TLDR_DATA_DIR', 'DJANGO_SECRET_KEY', 'TLDR_CHROMIUM_PATH', 'TLDR_YOUTUBE_OAUTH_CLIENT_FILE', 'TLDR_YOUTUBE_OAUTH_CLIENT_JSON', 'TLDR_YOUTUBE_CLIENT_ID', 'TLDR_YOUTUBE_CLIENT_SECRET')
    foreach ($line in Get-Content -LiteralPath $config) {
        if ($line -match '^\s*(#|$)') { continue }
        if ($line -notmatch '^([A-Z_][A-Z_0-9]*)=(.*)$') { throw 'Invalid .env.local entry. Use NAME=value without shell commands.' }
        $configName = $Matches[1]
        $configValue = $Matches[2].Trim()
        if ($configName -notin $allowed) { throw "Unknown local configuration name: $configName" }
        [Environment]::SetEnvironmentVariable($configName, $configValue, 'Process')
    }
}
function Assert-ExitCode([string]$operation) {
    if ($LASTEXITCODE -ne 0) { throw "$operation failed (exit $LASTEXITCODE)." }
}
