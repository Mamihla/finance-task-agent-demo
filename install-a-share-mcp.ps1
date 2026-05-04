param(
    [string]$Python312
)

$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$ServerRoot = Join-Path $RepoRoot "vendor\a-share-mcp"
$ServerPythonDefault = Join-Path $ServerRoot ".venv\Scripts\python.exe"

if (-not $Python312) {
    $Python312 = $env:A_SHARE_MCP_BOOTSTRAP_PYTHON
}

if (-not $Python312) {
    throw "请通过 -Python312 指定 Python 3.12 可执行文件路径，例如：.\install-a-share-mcp.ps1 -Python312 C:\Python312\python.exe"
}

if (-not (Test-Path -LiteralPath $Python312)) {
    throw "未找到指定的 Python 3.12 可执行文件：$Python312"
}

if (-not (Test-Path -LiteralPath $ServerRoot)) {
    throw "未找到 vendored MCP server：$ServerRoot"
}

$VenvRoot = Join-Path $ServerRoot ".venv"
$VenvPython = Join-Path $VenvRoot "Scripts\python.exe"
$TempDependencyScript = Join-Path $env:TEMP "a-share-mcp-dependencies.py"

Write-Host "Creating sidecar virtualenv at $VenvRoot ..."
& $Python312 -m venv $VenvRoot

Write-Host "Upgrading pip inside sidecar virtualenv ..."
& $VenvPython -m pip install --upgrade pip

$DependencyJson = @'
from pathlib import Path
import json
import tomllib

pyproject_path = Path("pyproject.toml")
payload = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
dependencies = payload.get("project", {}).get("dependencies", [])
print(json.dumps(dependencies, ensure_ascii=False))
'@

Push-Location $ServerRoot
try {
    Set-Content -LiteralPath $TempDependencyScript -Value $DependencyJson -Encoding UTF8
    try {
        $DependencyList = & $VenvPython $TempDependencyScript | ConvertFrom-Json
        if (-not $DependencyList) {
            throw "pyproject.toml 中未解析到 dependencies"
        }

        Write-Host "Installing vendored MCP dependencies ..."
        & $VenvPython -m pip install @DependencyList
    }
    finally {
        if (Test-Path -LiteralPath $TempDependencyScript) {
            Remove-Item -LiteralPath $TempDependencyScript -Force
        }
    }
}
finally {
    Pop-Location
}

Write-Host ""
Write-Host "A-share MCP sidecar is ready."
Write-Host "Sidecar python: $VenvPython"
Write-Host "Recommended .env values:"
Write-Host "A_SHARE_MCP_ENABLED=1"
Write-Host "A_SHARE_MCP_SERVER_ROOT=vendor/a-share-mcp"
Write-Host "A_SHARE_MCP_SERVER_PYTHON=vendor/a-share-mcp/.venv/Scripts/python.exe"
Write-Host "A_SHARE_MCP_TIMEOUT_SECONDS=20"
