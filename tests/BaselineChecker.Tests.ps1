# Run with: Invoke-Pester .\tests
BeforeAll {
    Import-Module (Join-Path $PSScriptRoot '../BaselineChecker.psm1') -Force
    $script:supported = Get-Content (Join-Path $PSScriptRoot '../supported-windows.json') -Raw | ConvertFrom-Json
    $script:today = [datetime]'2026-12-29'

    function Fact($Value) { [pscustomobject]@{ Ok = $true; Value = $Value; Error = $null } }
    function GoodFacts {
        [pscustomobject]@{
            BitLocker  = Fact ([pscustomobject]@{ Protection = 'On'; Volume = 'FullyEncrypted' })
            Firewall   = Fact @('Domain', 'Private', 'Public' | ForEach-Object { [pscustomobject]@{ Name = $_; Enabled = $true } })
            Defender   = Fact ([pscustomobject]@{ Mode = 'Normal'; RealTime = $true; SignatureAgeDays = 0; TamperProtected = $true })
            Windows    = Fact ([pscustomobject]@{ Name = 'Windows 11 Pro'; Build = 26200; Edition = 'Professional' })
            Smb1       = Fact ([pscustomobject]@{ Enabled = $false })
            Accounts   = Fact ([pscustomobject]@{ GuestEnabled = $false; AdministratorEnabled = $false })
            AutoPlay   = Fact ([pscustomobject]@{ PolicyValue = 255 })
            SecureBoot = Fact ([pscustomobject]@{ Enabled = $true })
            Tpm        = Fact ([pscustomobject]@{ Present = $true; Enabled = $true; Spec = '2.0' })
            LastUpdate = Fact ([datetime]'2026-12-09')
        }
    }
    function StatusOf($Facts, $Id) {
        (Test-Baseline -Facts $Facts -SupportedWindows $supported -Today $today | Where-Object Id -eq $Id).Status
    }
}

Describe 'Test-Baseline' {
    It 'passes all 12 checks on a well set up PC' {
        $r = @(Test-Baseline -Facts (GoodFacts) -SupportedWindows $supported -Today $today)
        $r.Count | Should -Be 12
        @($r | Where-Object Status -ne 'Pass').Count | Should -Be 0
    }

    It 'fails <Id> when <Case>' -ForEach @(
        @{ Id = 'BL-01'; Case = 'protection is paused'; Fact = 'BitLocker'; Set = @{ Protection = 'Off' } }
        @{ Id = 'BL-01'; Case = 'encryption is unfinished'; Fact = 'BitLocker'; Set = @{ Volume = 'EncryptionInProgress' } }
        @{ Id = 'BL-03'; Case = 'real-time scanning is off'; Fact = 'Defender'; Set = @{ RealTime = $false } }
        @{ Id = 'BL-04'; Case = 'definitions are 2 days old'; Fact = 'Defender'; Set = @{ SignatureAgeDays = 2 } }
        @{ Id = 'BL-05'; Case = 'tamper protection is off'; Fact = 'Defender'; Set = @{ TamperProtected = $false } }
        @{ Id = 'BL-06'; Case = 'it is Windows 10'; Fact = 'Windows'; Set = @{ Build = 19045 } }
        @{ Id = 'BL-06'; Case = 'it is 24H2 Pro'; Fact = 'Windows'; Set = @{ Build = 26100 } }
        @{ Id = 'BL-07'; Case = 'SMB 1 is on'; Fact = 'Smb1'; Set = @{ Enabled = $true } }
        @{ Id = 'BL-08'; Case = 'Guest is on'; Fact = 'Accounts'; Set = @{ GuestEnabled = $true } }
        @{ Id = 'BL-08'; Case = 'Administrator is on'; Fact = 'Accounts'; Set = @{ AdministratorEnabled = $true } }
        @{ Id = 'BL-09'; Case = 'the policy is missing'; Fact = 'AutoPlay'; Set = @{ PolicyValue = $null } }
        @{ Id = 'BL-10'; Case = 'Secure Boot is off'; Fact = 'SecureBoot'; Set = @{ Enabled = $false } }
        @{ Id = 'BL-11'; Case = 'the TPM is version 1.2'; Fact = 'Tpm'; Set = @{ Spec = '1.2' } }
    ) {
        $f = GoodFacts
        foreach ($k in $Set.Keys) { $f.$Fact.Value.$k = $Set[$k] }
        StatusOf $f $Id | Should -Be 'Fail'
    }

    It 'fails BL-02 and names the profile that is off' {
        $f = GoodFacts; $f.Firewall.Value[2].Enabled = $false
        $r = Test-Baseline -Facts $f -SupportedWindows $supported -Today $today | Where-Object Id -eq 'BL-02'
        $r.Status | Should -Be 'Fail'; $r.Found | Should -Match 'Public'
    }

    It 'gives <Want> when the last update was <Days> days ago' -ForEach @(
        @{ Days = 49; Want = 'Pass' }, @{ Days = 50; Want = 'Fail' }
    ) {
        $f = GoodFacts; $f.LastUpdate.Value = $today.AddDays(-$Days)
        StatusOf $f 'BL-12' | Should -Be $Want
    }

    It 'gives <Want> on support date <Date>' -ForEach @(
        @{ Date = '2027-10-12'; Want = 'Pass' }, @{ Date = '2027-10-13'; Want = 'Fail' }
    ) {
        (Test-Baseline -Facts (GoodFacts) -SupportedWindows $supported -Today ([datetime]$Date) | Where-Object Id -eq 'BL-06').Status | Should -Be $Want
    }

    It 'treats 24H2 Enterprise as supported' {
        $f = GoodFacts; $f.Windows.Value.Build = 26100; $f.Windows.Value.Edition = 'Enterprise'
        StatusOf $f 'BL-06' | Should -Be 'Pass'
    }

    It 'is unknown, not failed, for <Case>' -ForEach @(
        @{ Case = 'a newer Windows build'; Id = 'BL-06'; Fact = 'Windows'; Set = @{ Build = 99999 } }
        @{ Case = 'another antivirus'; Id = 'BL-03'; Fact = 'Defender'; Set = @{ Mode = 'Not running'; RealTime = $false } }
    ) {
        $f = GoodFacts
        foreach ($k in $Set.Keys) { $f.$Fact.Value.$k = $Set[$k] }
        StatusOf $f $Id | Should -Be 'Unknown'
    }

    It 'is unknown and keeps the reason when a setting cannot be read' {
        $f = GoodFacts; $f.BitLocker = [pscustomobject]@{ Ok = $false; Value = $null; Error = 'Access denied' }
        $r = Test-Baseline -Facts $f -SupportedWindows $supported -Today $today | Where-Object Id -eq 'BL-01'
        $r.Status | Should -Be 'Unknown'; $r.Found | Should -Match 'Access denied'
    }
}

Describe 'Get-BaselineExitCode' {
    It 'returns <Want> for <List>' -ForEach @(
        @{ List = 'Pass', 'Pass'; Want = 0 }
        @{ List = 'Pass', 'Unknown'; Want = 2 }
        @{ List = 'Unknown', 'Fail'; Want = 1 }
    ) {
        Get-BaselineExitCode -Results @($List | ForEach-Object { [pscustomobject]@{ Status = $_ } }) | Should -Be $Want
    }
}

Describe 'ConvertTo-BaselineHtml' {
    It 'escapes text from the PC so it cannot become part of the page' {
        $r = Test-Baseline -Facts (GoodFacts) -SupportedWindows $supported -Today $today
        $html = ConvertTo-BaselineHtml -Results $r -DeviceText '<script>x</script>'
        $html | Should -Not -Match '<script>'
        $html | Should -Match '12 passed'
    }
    It 'fills every part of the template' {
        $r = Test-Baseline -Facts (GoodFacts) -SupportedWindows $supported -Today $today
        $html = ConvertTo-BaselineHtml -Results $r -DeviceText 'PC1'
        $html | Should -Not -Match '\{\{(HEADLINE|PASSED|FAILED|UNKNOWN|DEVICE|CREATED|KEYPASS|KEYFAIL|KEYNONE|MAP|SECTIONS)\}\}'
        $html | Should -Match 'Every check passed'
        ([regex]::Matches($html, '<a class="tile Pass"')).Count | Should -Be 12
    }
    It 'shows a failed check first, with its fix' {
        $f = GoodFacts; $f.SecureBoot.Value.Enabled = $false
        $html = ConvertTo-BaselineHtml -Results (Test-Baseline -Facts $f -SupportedWindows $supported -Today $today)
        $html | Should -Match '1 setting needs fixing'
        $html | Should -Match 'Turn on Secure Boot in'
        $html.IndexOf('id="BL-10"') | Should -BeLessThan $html.IndexOf('id="BL-01"')
    }
    It 'has a picture for every check and status' {
        $art = Join-Path $PSScriptRoot '../report-art'
        $places = Get-Content (Join-Path $art 'places.json') -Raw | ConvertFrom-Json
        foreach ($id in (Test-Baseline -Facts (GoodFacts) -SupportedWindows $supported -Today $today).Id) {
            foreach ($status in 'Pass', 'Fail', 'Unknown') {
                Join-Path $art "$id-$status.webp" | Should -Exist
                $places."$id-$status".hit | Should -Not -BeNullOrEmpty
            }
        }
    }
    It 'opens offline, with every picture inside the page' {
        $r = Test-Baseline -Facts (GoodFacts) -SupportedWindows $supported -Today $today
        ConvertTo-BaselineHtml -Results $r | Should -Not -Match '(src|href)="(?!data:|#)'
    }
    It 'still lists a new check that has no place in the picture' {
        $new = [pscustomobject]@{ Id = 'BL-99'; Name = 'New check'; Rule = '1'; Status = 'Pass'; Found = 'ok'; Why = 'w'; Fix = 'x' }
        ConvertTo-BaselineHtml -Results @($new) | Should -Match 'New check'
    }
    It 'leaves template marks in text from the PC alone' {
        $r = Test-Baseline -Facts (GoodFacts) -SupportedWindows $supported -Today $today
        ConvertTo-BaselineHtml -Results $r -DeviceText '{{MAP}}' | Should -Match '<p class="pc">\{\{MAP\}\}<br>'
    }
}
