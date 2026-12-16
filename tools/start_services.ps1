[CmdletBinding()]
param([switch]$AIOnly)
$ErrorActionPreference='Stop'
$canonicalLauncher=Join-Path $PSScriptRoot '..\START_PBL4.bat'
if(!(Test-Path -LiteralPath $canonicalLauncher)){$canonicalLauncher=Join-Path $PSScriptRoot '..\..\START_PBL4.bat'}
if(!(Test-Path -LiteralPath $canonicalLauncher)){throw 'Canonical PBL4 launcher was not found.'}
if($AIOnly){throw 'The former AI-only stack is retired. Use START_PBL4.bat so one launcher owns the full application.'}
& $canonicalLauncher
