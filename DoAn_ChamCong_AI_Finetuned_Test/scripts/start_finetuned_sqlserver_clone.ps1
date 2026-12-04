[CmdletBinding()]
param(
    [ValidateSet('finetuned','original')]
    [string]$ModelProfile = 'finetuned'
)
$ErrorActionPreference = 'Stop'
Write-Output 'SQL Server launcher retired. Starting the isolated XAMPP MySQL clone instead.'
& (Join-Path $PSScriptRoot 'start_test_clone.ps1') -ModelProfile $ModelProfile
if ($LASTEXITCODE -and $LASTEXITCODE -ne 0) { throw 'XAMPP clone launcher failed.' }
