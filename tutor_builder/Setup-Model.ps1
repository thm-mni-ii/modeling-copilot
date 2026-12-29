param([string]$Container = 'thm-tutor-model')
$ErrorActionPreference = 'Stop'
$command = Get-Command docker -ErrorAction SilentlyContinue
$dockerExe = if ($command) { $command.Source } else { "$env:ProgramFiles\Docker\Docker\resources\bin\docker.exe" }
if (-not (Test-Path $dockerExe)) { throw 'Install and open Docker Desktop first.' }
& $dockerExe inspect $Container *> $null
if ($LASTEXITCODE -ne 0) {
    throw "Container $Container does not exist. See tutor_builder/README.md for first-time Ollama setup."
}
& $dockerExe start $Container
if ($LASTEXITCODE -ne 0) { throw 'Could not start the model container.' }
& $dockerExe exec $Container ollama show qwen3:4b-instruct-2507-q4_K_M *> $null
if ($LASTEXITCODE -ne 0) {
    throw "Base model is missing. Download it explicitly with: docker exec $Container ollama pull qwen3:4b-instruct-2507-q4_K_M"
}
@'
FROM qwen3:4b-instruct-2507-q4_K_M
PARAMETER num_ctx 16384
PARAMETER num_predict 512
'@ | & $dockerExe exec -i $Container sh -c 'cat > /tmp/tutor-preview.Modelfile'
if ($LASTEXITCODE -ne 0) { throw 'Could not prepare the model configuration.' }
& $dockerExe exec $Container ollama create tutor-preview:4b-16k -f /tmp/tutor-preview.Modelfile
if ($LASTEXITCODE -ne 0) { throw 'Could not create the local model alias.' }
Write-Output 'PASS: tutor-preview:4b-16k is available. Model weights are reused.'
