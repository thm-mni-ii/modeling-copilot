param(
    [ValidateSet("Check", "Live", "Export", "Builder")][string]$Mode = "Check",
    [ValidateSet("beginner", "experienced", "follow-up", "all")][string]$Scenario = "all",
    [ValidateSet("memory", "mongo")][string]$Memory = "memory",
    [string]$Model = ""
)

$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $python)) { throw "Install agents/requirements.txt in agents/.venv first." }

Push-Location $projectRoot
$oldPythonPath = $env:PYTHONPATH
$oldPythonUtf8 = $env:PYTHONUTF8
try {
    $env:PYTHONPATH = Join-Path $PSScriptRoot "src"
    $env:PYTHONUTF8 = "1"
    if (-not $env:LOCAL_MODEL_BASE_URL) { $env:LOCAL_MODEL_BASE_URL = "http://127.0.0.1:11434/v1" }
    if (-not $env:LOCAL_MODEL) { $env:LOCAL_MODEL = "qwen3:4b-instruct-2507-q4_K_M" }
    switch ($Mode) {
        "Builder" {
            & $python -m modeling_agents.builder_ui --open-browser
            if ($LASTEXITCODE -ne 0) { throw "The local builder stopped with an error." }
        }
        "Check" {
            $check = Join-Path $projectRoot "agents\tests\test_runtime.py"
            if (-not (Test-Path -LiteralPath $check)) { throw "Acceptance script is missing: agents/tests/test_runtime.py." }
            & $python $check
            if ($LASTEXITCODE -ne 0) { throw "Acceptance checks failed. See the output above." }
        }
        "Export" {
            foreach ($extension in @("json", "yaml")) {
                & $python -m modeling_agents.definition_io export --definition adaptive-modeling-tutor --output ".local/tmp/tutor-demo/exports/adaptive-modeling-tutor.$extension" --overwrite
                if ($LASTEXITCODE -ne 0) { throw "Definition export failed." }
            }
        }
        "Live" {
            if (-not $env:LOCAL_MODEL_BASE_URL) { $env:LOCAL_MODEL_BASE_URL = "http://127.0.0.1:11434/v1" }
            if (-not $env:LOCAL_MODEL) { $env:LOCAL_MODEL = "qwen3:4b-instruct-2507-q4_K_M" }
            $arguments = @("-m", "modeling_agents.tutor_demo", "--scenario", $Scenario, "--memory", $Memory)
            if ($Model) { $arguments += @("--model", $Model) }
            & $python @arguments
            if ($LASTEXITCODE -ne 0) { throw "The live demonstration failed. Review its report; do not describe it as passed." }
        }
    }
}
finally {
    $env:PYTHONPATH = $oldPythonPath
    $env:PYTHONUTF8 = $oldPythonUtf8
    Pop-Location
}
