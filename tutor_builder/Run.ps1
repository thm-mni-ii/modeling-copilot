param([ValidateSet('Builder','Check')][string]$Mode = 'Builder')
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root
$python = Join-Path $root '.local\venvs\tutor-builder\Scripts\python.exe'
if (-not (Test-Path $python)) {
    New-Item -ItemType Directory -Force (Split-Path $python -Parent) | Out-Null
    $venv = Join-Path $root '.local\venvs\tutor-builder'
    if (Get-Command py -ErrorAction SilentlyContinue) {
        & py -3 -m venv $venv
    } elseif (Get-Command python -ErrorAction SilentlyContinue) {
        & python -m venv $venv
    } else { throw 'Install Python 3.11 or newer, then reopen the terminal.' }
    if ($LASTEXITCODE -ne 0) { throw 'Could not create the isolated Python environment.' }
}
& $python -c 'import sys; assert sys.version_info >= (3,11), "Python 3.11 or newer is required"'
if ($LASTEXITCODE -ne 0) { throw 'Use Python 3.11 or newer for the isolated environment.' }
$requirements = Join-Path $PSScriptRoot 'requirements.txt'
$stamp = Join-Path $root '.local\venvs\tutor-builder\requirements.sha256'
$digest = (Get-FileHash $requirements -Algorithm SHA256).Hash
if (-not (Test-Path $stamp) -or (Get-Content $stamp -Raw).Trim() -ne $digest) {
    & $python -m pip install -r $requirements
    if ($LASTEXITCODE -ne 0) { throw 'Installing the isolated dependencies failed.' }
    & $python -m pip check
    if ($LASTEXITCODE -ne 0) { throw 'The isolated dependency check failed.' }
    Set-Content -Path $stamp -Value $digest -Encoding ASCII
}
$env:PYTHONPATH = "$root;$root\agents\src"
$env:AGENTS_HOME = "$root\agents"
if (-not $env:MONGODB_URI) {
    $docker = Get-Command docker -ErrorAction SilentlyContinue
    $dockerExe = if ($docker) { $docker.Source } else { "$env:ProgramFiles\Docker\Docker\resources\bin\docker.exe" }
    if (-not (Test-Path $dockerExe)) { throw 'Open Docker Desktop; Docker executable not found.' }
    & $dockerExe info --format '{{.ServerVersion}}'
    if ($LASTEXITCODE -ne 0) { throw 'Docker engine is not running. Open Docker Desktop and retry.' }
    $container = @(& $dockerExe compose ps -a -q mongo)
    if ($LASTEXITCODE -ne 0) { throw 'Unable to inspect the repository MongoDB service.' }
    if ($container.Count -gt 0) {
        & $dockerExe compose start mongo
    } else {
        & $dockerExe compose up -d --no-deps mongo
    }
    if ($LASTEXITCODE -ne 0) { throw 'MongoDB startup failed. No other compose services were requested.' }
    # Existing repository-local development endpoint; never exported in a definition.
    $env:MONGODB_URI = 'mongodb://admin:admin@127.0.0.1:27222/?authSource=admin'
}
$env:TUTOR_MONGODB_DATABASE = 'agents_architecture_preview'
if (-not $env:LOCAL_MODEL_BASE_URL) { $env:LOCAL_MODEL_BASE_URL = 'http://127.0.0.1:11434/v1' }
if (-not $env:LOCAL_MODEL) { $env:LOCAL_MODEL = 'tutor-preview:4b-16k' }
@'
import os,time
from pathlib import Path
import yaml
from pymongo import MongoClient
from pymongo.uri_parser import parse_uri
uri=os.environ['MONGODB_URI']
if any(host not in ('127.0.0.1','localhost','::1') for host,_ in parse_uri(uri)['nodelist']):
    raise RuntimeError('This laptop launcher accepts only a local MongoDB endpoint. It will not write to a remote database.')
expected=yaml.safe_load(Path('docker-compose.yaml').read_text(encoding='utf-8-sig'))['services']['mongo']['image'].split(':')[-1]
for attempt in range(30):
    client=MongoClient(os.environ['MONGODB_URI'],serverSelectionTimeoutMS=1000)
    try:
        client.admin.command('ping')
        break
    except Exception:
        if attempt==29: raise RuntimeError('MongoDB did not become available. Check MONGODB_URI and Docker logs.')
        time.sleep(1)
    finally: client.close()
client=MongoClient(uri,serverSelectionTimeoutMS=5000)
try:
    actual=client.server_info()['version']
    if actual != expected:
        raise RuntimeError(f'MongoDB version mismatch: repository expects {expected}; connected server is {actual}. No checks or preview writes were started.')
    print(f'PASS: MongoDB {actual} matches the repository configuration.')
finally: client.close()
'@ | & $python -
if ($LASTEXITCODE -ne 0) { throw 'MongoDB connection verification failed.' }
if ($Mode -eq 'Check') {
    & $python -m tutor_builder.verify
    if ($LASTEXITCODE -ne 0) { throw 'MongoDB acceptance did not pass.' }
} else {
    if ($env:LOCAL_MODEL_BASE_URL -eq 'http://127.0.0.1:11434/v1') {
        try {
            $models = Invoke-RestMethod -Uri "$env:LOCAL_MODEL_BASE_URL/models" -TimeoutSec 5
        } catch { Write-Warning 'Local model service unavailable. Configuration and scripted architecture checks still work; live chat requires the local model.'; $models = $null }
        if ($models -and @($models.data | Where-Object { $_.id -eq $env:LOCAL_MODEL }).Count -eq 0) {
            Write-Warning "Model $env:LOCAL_MODEL is missing. Run .\tutor_builder\Setup-Model.ps1 before live chat."
        }
    }
    Write-Output 'Agent Definition Builder: http://127.0.0.1:8092'
    Write-Output 'Keep this terminal open while using the tutor builder.'
    # Python opens the browser after the database and HTTP server are ready.
    & $python -m tutor_builder.server
    if ($LASTEXITCODE -ne 0) { throw 'Tutor Builder server stopped with an error.' }
}
