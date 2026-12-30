<#
.SYNOPSIS
Checks this PC against part of the Government of Canada endpoint requirements.
.DESCRIPTION
Reads settings only. Saves an HTML and a JSON report in the output folder.
Exit code: 0 all passed, 1 something failed, 2 nothing failed but something is unknown.
.EXAMPLE
.\Invoke-BaselineCheck.ps1
#>
#Requires -Version 5.1
[CmdletBinding()]
param([string]$OutputFolder = (Join-Path $PSScriptRoot 'reports'))

$ErrorActionPreference = 'Stop'
if ($env:OS -ne 'Windows_NT') { throw 'This checker reads Windows settings, so it must run on Windows.' }
Import-Module (Join-Path $PSScriptRoot 'BaselineChecker.psm1') -Force

$identity = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
if (-not $identity.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Write-Warning 'Not running as administrator, so some checks will show Unknown.'
}

$supported = Get-Content (Join-Path $PSScriptRoot 'supported-windows.json') -Raw | ConvertFrom-Json
$facts = Get-BaselineFacts
$now = Get-Date
$results = @(Test-Baseline -Facts $facts -SupportedWindows $supported -Today $now)

$device = 'Unknown device'
if ($facts.Device.Ok) { $device = "$($facts.Device.Value.Name), $($facts.Device.Value.Manufacturer) $($facts.Device.Value.Model)" }

New-Item -ItemType Directory -Path $OutputFolder -Force | Out-Null
$base = Join-Path $OutputFolder ("baseline-" + $now.ToString('yyyyMMdd-HHmmss'))
ConvertTo-BaselineHtml -Results $results -DeviceText $device -Created $now | Set-Content "$base.html" -Encoding UTF8
ConvertTo-BaselineJson -Results $results -Facts $facts -Created $now | Set-Content "$base.json" -Encoding UTF8

$results | Format-Table Status, Id, Name, Found -AutoSize -Wrap | Out-String -Width 120 | Write-Host
Write-Host "Report: $base.html"
exit (Get-BaselineExitCode -Results $results)
