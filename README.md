# Windows baseline checker

[![Tests](https://github.com/HakimGtat/windows-baseline-checker/actions/workflows/tests.yml/badge.svg)](https://github.com/HakimGtat/windows-baseline-checker/actions/workflows/tests.yml)

A PowerShell tool that checks a Windows PC against 12 Government of Canada security settings and explains how to
fix each failure.

![A report for a made-up PC. A 3D circuit board holds 12 tiles, one per check, each with its own model. Two failed checks stick out in red and one unknown check is an empty socket](docs/report.png)

| | |
| --- | --- |
| **Built with** | PowerShell, Pester, GitHub Actions |
| **Checks** | Drive encryption, firewall, antivirus, Windows support and updates, Secure Boot, TPM, built-in accounts and more |
| **Rules from** | [Endpoint Management Configuration Requirements](https://www.canada.ca/en/government/system/digital-government/policies-standards/enterprise-it-service-common-configurations/endpoint.html) |
| **Tested** | On Windows, in PowerShell 5.1 and 7, on every push |
| **Works with** | [Device inventory](https://github.com/HakimGtat/device-inventory-app), which imports its reports |

It reads settings and changes nothing. This is a personal learning project: it covers part of the standard and does
not certify compliance.

## Run it

1. Right-click the Start button, open **Terminal (Admin)** and go to this folder with `cd`.
2. Run these lines. The first two apply to these files and this window only.

```powershell
Get-ChildItem -Recurse -Include *.ps1, *.psm1 | Unblock-File
Set-ExecutionPolicy -Scope Process RemoteSigned
.\Invoke-BaselineCheck.ps1
```

The HTML and JSON reports go in `reports`. They name your PC and list its weak spots, so do not publish them.

| Result | Meaning |
| --- | --- |
| Pass | The setting meets the rule |
| Fail | The setting does not meet the rule; the report says how to fix it |
| Unknown | The setting could not be read or judged. It is never counted as a pass |

Exit code: 0 all passed, 1 something failed, 2 nothing failed but something is unknown.

## Test it

The tests use made-up PCs, so they are safe to run anywhere. They need [Pester](https://pester.dev) 5:

```powershell
Install-Module Pester -MinimumVersion 5.0 -MaximumVersion 5.99 -Scope CurrentUser -SkipPublisherCheck
Invoke-Pester .\tests
```

## Files

- `Invoke-BaselineCheck.ps1`: the script you run
- `BaselineChecker.psm1`: reads the settings, applies the rules, writes the report
- `report-template.html`: the look of the HTML report, with its fonts built in so it opens offline. The fonts, Anybody and Atkinson Hyperlegible Next, use the [SIL Open Font License 1.1](https://openfontlicense.org)
- `report-art`: the pictures of the board and its tiles. `art/render.py` and `art/places.py` make them from the 3D models in `art/board.py`, using Blender's Python package
- `supported-windows.json`: Windows 11 support dates from [Microsoft](https://learn.microsoft.com/en-us/windows/release-health/windows11-release-information), as updated 2026-12-11. Refresh it when a new version comes out
- `sample-report.html` and `sample-report.json`: a report for a made-up PC

## Known limits

- A few checks need administrator rights and show Unknown without them.
- If another antivirus replaces Microsoft Defender, checks 3 to 5 show Unknown.
- The SMB 1 check covers sharing from this PC, not connecting to old servers.
- The update check uses the newest date Windows lists, not whether a specific patch is missing. The 49-day limit is this project's choice.
- It also runs on Windows 10. Check 6 fails there because support has ended, even if the PC is enrolled in [Extended Security Updates](https://www.microsoft.com/en-us/windows/extended-security-updates).
- The BitLocker check covers the system drive only.
