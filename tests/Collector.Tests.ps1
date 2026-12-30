# Replaces the Windows commands with stand-ins (mocks), so reading can be tested without changing a PC.
BeforeAll {
    # Off Windows these commands do not exist, so make empty ones for Pester to mock.
    $names = 'Get-CimInstance', 'Get-BitLockerVolume', 'Get-NetFirewallProfile', 'Get-MpComputerStatus',
             'Get-SmbServerConfiguration', 'Get-LocalUser', 'Get-HotFix'
    foreach ($n in $names) {
        if (-not (Get-Command $n -ErrorAction SilentlyContinue)) {
            Set-Item "function:global:$n" -Value { [CmdletBinding()] param([Parameter(Position = 0)]$ClassName, $Namespace, $MountPoint, $PolicyStore) }
        }
    }
    Import-Module (Join-Path $PSScriptRoot '../BaselineChecker.psm1') -Force
    $in = @{ ModuleName = 'BaselineChecker' }
    Mock Get-CimInstance @in { [pscustomobject]@{ Name = 'PC1'; Manufacturer = 'Maker'; Model = 'M1'; Caption = 'Windows 11 Pro'; BuildNumber = '26200'; IsEnabled_InitialValue = $true; SpecVersion = '2.0, 0, 1.38' } }
    Mock Get-ItemProperty @in {
        if ("$Path" -like '*SecureBoot*') { [pscustomobject]@{ UEFISecureBootEnabled = 1 } }
        elseif ("$Path" -like '*Explorer*') { $null }
        else { [pscustomobject]@{ EditionID = 'Professional' } }
    }
    Mock Get-BitLockerVolume @in { throw 'Access denied' }
    Mock Get-NetFirewallProfile @in { foreach ($n in 'Domain', 'Private', 'Public') { [pscustomobject]@{ Name = $n; Enabled = 'True' } } }
    Mock Get-MpComputerStatus @in { [pscustomobject]@{ AMRunningMode = 'Normal'; RealTimeProtectionEnabled = $true; AntivirusSignatureAge = 0; IsTamperProtected = $true } }
    Mock Get-SmbServerConfiguration @in { [pscustomobject]@{ EnableSMB1Protocol = $false } }
    Mock Get-LocalUser @in {
        [pscustomobject]@{ Name = 'Invite'; SID = 'S-1-5-21-1-2-3-501'; Enabled = $false }
        [pscustomobject]@{ Name = 'Renamed'; SID = 'S-1-5-21-1-2-3-500'; Enabled = $false }
    }
    Mock Get-HotFix @in {
        [pscustomobject]@{ InstalledOn = [datetime]'2026-11-10' }
        [pscustomobject]@{ InstalledOn = $null }
        [pscustomobject]@{ InstalledOn = [datetime]'2026-12-09' }
    }
    $script:facts = Get-BaselineFacts
}

Describe 'Get-BaselineFacts' {
    It 'reads the Windows build and TPM version' {
        $facts.Windows.Value.Build | Should -Be 26200
        $facts.Tpm.Value.Spec | Should -Be '2.0'
    }
    It 'reads three firewall profiles' { @($facts.Firewall.Value | Where-Object Enabled).Count | Should -Be 3 }
    It 'finds built-in accounts that were renamed' { $facts.Accounts.Ok | Should -BeTrue }
    It 'uses the newest update and skips ones with no date' { $facts.LastUpdate.Value | Should -Be ([datetime]'2026-12-09') }
    It 'keeps going, with the reason, when one read is refused' {
        $facts.BitLocker.Ok | Should -BeFalse
        $facts.BitLocker.Error | Should -Be 'Access denied'
    }
    It 'feeds the rules: 10 pass, AutoPlay fails, BitLocker is unknown' {
        $s = Get-Content (Join-Path $PSScriptRoot '../supported-windows.json') -Raw | ConvertFrom-Json
        $r = Test-Baseline -Facts $facts -SupportedWindows $s -Today ([datetime]'2026-12-29')
        @($r | Where-Object Status -eq 'Pass').Count | Should -Be 10
        ($r | Where-Object Status -eq 'Fail').Id | Should -Be 'BL-09'
        ($r | Where-Object Status -eq 'Unknown').Id | Should -Be 'BL-01'
    }
    It 'saves JSON with the fields other tools import' {
        $s = Get-Content (Join-Path $PSScriptRoot '../supported-windows.json') -Raw | ConvertFrom-Json
        $r = Test-Baseline -Facts $facts -SupportedWindows $s -Today ([datetime]'2026-12-29')
        $text = ConvertTo-BaselineJson -Results $r -Facts $facts -Created ([datetime]::new(2026, 12, 29, 15, 0, 0, [System.DateTimeKind]::Utc))
        $text | Should -Match '"checkedAt": +"2026-12-29T15:00:00Z"'
        $j = $text | ConvertFrom-Json
        $j.computerName | Should -Be 'PC1'
        @($j.checks).Count | Should -Be 12
        $j.checks[0].id | Should -Be 'BL-01'
        $j.checks[0].result | Should -Be 'unknown'
    }
}
