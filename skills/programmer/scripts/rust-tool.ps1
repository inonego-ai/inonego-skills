param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]] $Arguments
)

$ErrorActionPreference = 'Stop'
$tool = Join-Path $PSScriptRoot 'rust-tool.py'
if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    Write-Error 'Python 3 is required for rust-tool'
    exit 4
}

& python $tool @Arguments
exit $LASTEXITCODE
