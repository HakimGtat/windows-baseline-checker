# BaselineChecker.psm1
# Step 1: Get-BaselineFacts reads settings from this PC. It never changes them.
# Step 2: Test-Baseline compares those facts with the rules and returns results.
# Step 3: ConvertTo-BaselineHtml turns the results into a report.
# Works in Windows PowerShell 5.1 and PowerShell 7.

Set-StrictMode -Version 2.0

function New-Fact {
    # Runs one read. Keeps the value, or the reason it could not be read.
    param([Parameter(Mandatory)][scriptblock]$Read)
    try {
        $value = & $Read
        if ($null -eq $value) { throw 'Windows returned no value.' }
        [pscustomobject]@{ Ok = $true; Value = $value; Error = $null }
    }
    catch {
        [pscustomobject]@{ Ok = $false; Value = $null; Error = ($_.Exception.Message -split '\r?\n')[0] }
    }
}

function Get-BaselineFacts {
    [CmdletBinding()]
    param()

    $explorerPolicy = 'SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\Explorer'

    [pscustomobject]@{
        Device = New-Fact {
            $cs = Get-CimInstance Win32_ComputerSystem -ErrorAction Stop
            [pscustomobject]@{ Name = $cs.Name; Manufacturer = $cs.Manufacturer; Model = $cs.Model }
        }
        Windows = New-Fact {
            $os = Get-CimInstance Win32_OperatingSystem -ErrorAction Stop
            $cv = Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion' -ErrorAction Stop
            [pscustomobject]@{ Name = $os.Caption; Build = [int]$os.BuildNumber; Edition = [string]$cv.EditionID }
        }
        BitLocker = New-Fact {
            $v = Get-BitLockerVolume -MountPoint $env:SystemDrive -ErrorAction Stop
            [pscustomobject]@{ Protection = [string]$v.ProtectionStatus; Volume = [string]$v.VolumeStatus }
        }
        Firewall = New-Fact {
            # ActiveStore is the combined result of local settings and Group Policy.
            $profiles = Get-NetFirewallProfile -PolicyStore ActiveStore -ErrorAction Stop
            , @($profiles | ForEach-Object {
                    [pscustomobject]@{ Name = [string]$_.Name; Enabled = ([string]$_.Enabled -eq 'True') }
                })
        }
        Defender = New-Fact {
            $d = Get-MpComputerStatus -ErrorAction Stop
            [pscustomobject]@{
                Mode             = [string]$d.AMRunningMode
                RealTime         = [bool]$d.RealTimeProtectionEnabled
                SignatureAgeDays = [long]$d.AntivirusSignatureAge
                TamperProtected  = [bool]$d.IsTamperProtected
            }
        }
        AutoPlay = New-Fact {
            $p = Get-ItemProperty "HKLM:\$explorerPolicy" -ErrorAction SilentlyContinue
            $set = $null
            if ($p -and $p.PSObject.Properties['NoDriveTypeAutoRun']) { $set = [int]$p.NoDriveTypeAutoRun }
            [pscustomobject]@{ PolicyValue = $set }
        }
        Smb1 = New-Fact {
            [pscustomobject]@{ Enabled = [bool](Get-SmbServerConfiguration -ErrorAction Stop).EnableSMB1Protocol }
        }
        Accounts = New-Fact {
            # Built-in accounts are found by the end of their ID, because names can be changed or translated.
            $users = Get-LocalUser -ErrorAction Stop
            $guest = $users | Where-Object { [string]$_.SID -like '*-501' }
            $admin = $users | Where-Object { [string]$_.SID -like '*-500' }
            if (-not $guest -or -not $admin) { throw 'The built-in accounts were not found.' }
            [pscustomobject]@{ GuestEnabled = [bool]$guest.Enabled; AdministratorEnabled = [bool]$admin.Enabled }
        }
        SecureBoot = New-Fact {
            $s = Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\SecureBoot\State' -ErrorAction Stop
            [pscustomobject]@{ Enabled = ([int]$s.UEFISecureBootEnabled -eq 1) }
        }
        Tpm = New-Fact {
            $found = @(Get-CimInstance -Namespace 'root\cimv2\Security\MicrosoftTpm' -ClassName Win32_Tpm -ErrorAction Stop)
            if ($found.Count -eq 0) { [pscustomobject]@{ Present = $false; Enabled = $false; Spec = '' } }
            else {
                [pscustomobject]@{
                    Present = $true
                    Enabled = [bool]$found[0].IsEnabled_InitialValue
                    Spec    = ([string]$found[0].SpecVersion -split ',')[0].Trim()
                }
            }
        }
        LastUpdate = New-Fact {
            $dates = @(Get-HotFix -ErrorAction Stop | Where-Object { $_.InstalledOn } | ForEach-Object { $_.InstalledOn })
            if ($dates.Count -eq 0) { throw 'No dated updates were listed.' }
            [datetime]($dates | Sort-Object -Descending | Select-Object -First 1)
        }
    }
}

function New-Result {
    param($Id, $Name, $Rule, $Status, $Found, $Why, $Fix)
    [pscustomobject]@{
        Id = $Id; Name = $Name; Rule = $Rule; Status = $Status; Found = $Found; Why = $Why; Fix = $Fix
    }
}

function Test-Baseline {
    # No Windows commands in here: the same facts always give the same results,
    # which is what lets the tests run without a specially set up PC.
    [CmdletBinding()]
    param(
        [Parameter(Mandatory)]$Facts,
        [Parameter(Mandatory)]$SupportedWindows,
        [datetime]$Today = (Get-Date),
        # Monthly updates arrive up to 35 days apart, plus the 2 weeks suggested
        # for high-priority patches in the federal Patch Management Guidance.
        [int]$MaxUpdateAgeDays = 49
    )

    # Each rule's Test returns: pass or not ($true, $false, or $null for unknown), then what was found.
    $rules = @(
        @{ Id = 'BL-01'; Name = 'System drive is encrypted'; Rule = '1.4'; Fact = 'BitLocker'
            Why = 'A stolen laptop''s drive can be read in another computer unless it is encrypted.'
            Fix = 'Turn on BitLocker or Device encryption, and save the recovery key first.'
            Test = { param($f) (($f.Protection -eq 'On') -and ($f.Volume -eq 'FullyEncrypted')); "Protection: $($f.Protection), drive: $($f.Volume)" }
        }
        @{ Id = 'BL-02'; Name = 'Firewall is on for every network type'; Rule = '1.7.2'; Fact = 'Firewall'
            Why = 'The firewall blocks unrequested connections from other devices on the network.'
            Fix = 'Turn on Windows Defender Firewall for the domain, private and public profiles.'
            Test = { param($f)
                $off = @($f | Where-Object { -not $_.Enabled } | ForEach-Object { $_.Name })
                (($off.Count -eq 0) -and (@($f).Count -eq 3))
                if ($off.Count) { "Off for: $($off -join ', ')" } else { "$(@($f).Count) of 3 profiles on" } }
        }
        @{ Id = 'BL-03'; Name = 'Antivirus scans in real time'; Rule = '1.7.3'; Fact = 'Defender'
            Why = 'Real-time scanning stops known malware when a file is opened, not days later.'
            Fix = 'Turn on Real-time protection in Windows Security.'
            Test = { param($f)
                if ($f.Mode -ne 'Normal') { $null; "Defender mode is '$($f.Mode)'. Another antivirus may be in charge; check it by hand." }
                else { $f.RealTime; "Real-time protection on: $($f.RealTime)" } }
        }
        @{ Id = 'BL-04'; Name = 'Antivirus definitions are current'; Rule = '1.7.3.3'; Fact = 'Defender'
            Why = 'Old definitions miss new malware. The federal rule is an update at least daily.'
            Fix = 'Run Windows Update, or check for updates in Windows Security.'
            Test = { param($f)
                if ($f.Mode -ne 'Normal') { $null; "Defender mode is '$($f.Mode)'. Check the other antivirus by hand." }
                else { ($f.SignatureAgeDays -le 1); "Definitions are $($f.SignatureAgeDays) day(s) old" } }
        }
        @{ Id = 'BL-05'; Name = 'Antivirus is protected from tampering'; Rule = '1.8'; Fact = 'Defender'
            Why = 'Malware often tries to switch the antivirus off before doing anything else.'
            Fix = 'Turn on Tamper Protection in Windows Security.'
            Test = { param($f)
                if ($f.Mode -ne 'Normal') { $null; "Defender mode is '$($f.Mode)'. Check the other antivirus by hand." }
                else { $f.TamperProtected; "Tamper Protection on: $($f.TamperProtected)" } }
        }
        @{ Id = 'BL-06'; Name = 'Windows version still gets updates'; Rule = '2.1'; Fact = 'Windows'
            Why = 'After support ends, newly found security holes in that version stay open.'
            Fix = 'Upgrade to a supported Windows 11 version.'
            Test = { param($f)
                $row = $SupportedWindows.builds | Where-Object { $_.build -eq $f.Build }
                $label = "$($f.Name), build $($f.Build)"
                if ($f.Edition -like '*EnterpriseS*') { $null; "$label is a long-term edition with its own dates. Check it by hand." }
                elseif (-not $row) {
                    $newest = ($SupportedWindows.builds | ForEach-Object { $_.build } | Measure-Object -Maximum).Maximum
                    if ($f.Build -gt $newest) { $null; "$label is newer than supported-windows.json. Update that file." }
                    elseif ($f.Build -lt 22000) { $false; "$label is not Windows 11. If this PC is enrolled in Extended Security Updates, this check cannot tell." }
                    else { $false; "$label is not in the supported list" }
                }
                else {
                    $business = $f.Edition -match '^(Enterprise|Education|IoTEnterprise|ServerRdsh)'
                    $end = if ($business) { $row.enterpriseEducation } else { $row.homePro }
                    if (-not $end) { $false; "$label ($($row.version)): support has ended for this edition" }
                    else { ($Today.Date -le ([datetime]$end).Date); "$label ($($row.version)): supported until $(([datetime]$end).ToString('yyyy-MM-dd'))" }
                } }
        }
        @{ Id = 'BL-07'; Name = 'Old SMB 1 file sharing is off'; Rule = '2.2.1'; Fact = 'Smb1'
            Why = 'SMB 1 is an outdated sharing protocol that the WannaCry ransomware used to spread.'
            Fix = 'Remove "SMB 1.0/CIFS File Sharing Support" in Windows Features.'
            Test = { param($f) (-not $f.Enabled); "SMB 1 server on: $($f.Enabled)" }
        }
        @{ Id = 'BL-08'; Name = 'Built-in accounts are disabled'; Rule = '2.2.2'; Fact = 'Accounts'
            Why = 'Attackers try the built-in Guest and Administrator accounts because every PC has them.'
            Fix = 'Disable them, after confirming that another administrator account works.'
            Test = { param($f) (-not $f.GuestEnabled -and -not $f.AdministratorEnabled); "Guest on: $($f.GuestEnabled), Administrator on: $($f.AdministratorEnabled)" }
        }
        @{ Id = 'BL-09'; Name = 'AutoPlay is off for all drives'; Rule = '2.5'; Fact = 'AutoPlay'
            Why = 'A planted USB stick should not be able to start anything by being plugged in.'
            Fix = 'Set the "Turn off Autoplay" policy to Enabled for all drives.'
            Test = { param($f)
                ($f.PolicyValue -eq 255)
                if ($null -eq $f.PolicyValue) { 'The computer-wide policy is not set' } else { "Policy value is $($f.PolicyValue); 255 means all drives" } }
        }
        @{ Id = 'BL-10'; Name = 'Secure Boot is on'; Rule = '2.2 (ITSM.10.090)'; Fact = 'SecureBoot'
            Why = 'Secure Boot refuses startup software that is not signed by a trusted maker.'
            Fix = 'Turn on Secure Boot in the PC''s firmware settings.'
            Test = { param($f) $f.Enabled; "Secure Boot on: $($f.Enabled)" }
        }
        @{ Id = 'BL-11'; Name = 'TPM 2.0 security chip is ready'; Rule = '2.2 (ITSM.10.090)'; Fact = 'Tpm'
            Why = 'The TPM keeps the disk encryption key in hardware, away from Windows and malware.'
            Fix = 'Turn on the TPM (also called fTPM or PTT) in the firmware settings.'
            Test = { param($f)
                ($f.Present -and $f.Enabled -and ($f.Spec -eq '2.0'))
                if ($f.Present) { "TPM $($f.Spec), enabled: $($f.Enabled)" } else { 'No TPM found' } }
        }
        @{ Id = 'BL-12'; Name = 'Windows was updated recently'; Rule = '3.2'; Fact = 'LastUpdate'
            Why = 'Attackers study each month''s fixes and go after PCs that have not installed them.'
            Fix = 'Run Windows Update and restart.'
            Test = { param($f)
                $age = [int]($Today.Date - $f.Date).TotalDays
                ($age -le $MaxUpdateAgeDays); "Last update: $($f.ToString('yyyy-MM-dd')), $age day(s) ago (limit $MaxUpdateAgeDays)" }
        }
    )

    foreach ($r in $rules) {
        $fact = $Facts.($r.Fact)
        if (-not $fact.Ok) {
            $status = 'Unknown'; $found = "Could not read: $($fact.Error)"
        }
        else {
            $answer = @(& $r.Test $fact.Value)
            $found = $answer[1]
            if ($null -eq $answer[0]) { $status = 'Unknown' }
            elseif ($answer[0]) { $status = 'Pass' }
            else { $status = 'Fail' }
        }
        New-Result $r.Id $r.Name $r.Rule $status $found $r.Why $r.Fix
    }
}

function Get-BaselineExitCode {
    # 0 = all passed, 1 = something failed, 2 = nothing failed but something is unknown.
    param([Parameter(Mandatory)][object[]]$Results)
    if (@($Results | Where-Object { $_.Status -eq 'Fail' }).Count) { return 1 }
    if (@($Results | Where-Object { $_.Status -eq 'Unknown' }).Count) { return 2 }
    return 0
}

function ConvertTo-BaselineJson {
    # The saved format that other tools can import. Raise schemaVersion if a field changes.
    param(
        [Parameter(Mandatory)][object[]]$Results,
        [Parameter(Mandatory)]$Facts,
        [Parameter(Mandatory)][datetime]$Created
    )
    $name = $null; $maker = $null; $model = $null
    if ($Facts.Device.Ok) {
        $name = $Facts.Device.Value.Name; $maker = $Facts.Device.Value.Manufacturer; $model = $Facts.Device.Value.Model
    }
    [pscustomobject]@{
        schemaVersion = 1
        computerName  = $name
        manufacturer  = $maker
        model         = $model
        checkedAt     = $Created.ToUniversalTime().ToString("yyyy-MM-dd'T'HH:mm:ss'Z'")
        checks        = @($Results | ForEach-Object {
                [pscustomobject]@{ id = $_.Id; title = $_.Name; result = $_.Status.ToLowerInvariant(); requirement = $_.Rule; found = $_.Found }
            })
    } | ConvertTo-Json -Depth 5
}

function ConvertTo-SafeText {
    param([string]$Text)
    [System.Net.WebUtility]::HtmlEncode($Text)
}

# Where each check sits on the report's circuit board. Row: 0 Windows, 1 Defences, 2 Hardware. Slot: 0 to 3 along the row.
# A check that is not listed here still appears in the report, just not in the picture.
$script:MapPlaces = @{
    'BL-06' = @{ Row = 0; Slot = 0 }
    'BL-12' = @{ Row = 0; Slot = 1 }
    'BL-07' = @{ Row = 0; Slot = 2 }
    'BL-08' = @{ Row = 0; Slot = 3 }
    'BL-03' = @{ Row = 1; Slot = 0 }
    'BL-04' = @{ Row = 1; Slot = 1 }
    'BL-05' = @{ Row = 1; Slot = 2 }
    'BL-02' = @{ Row = 1; Slot = 3 }
    'BL-10' = @{ Row = 2; Slot = 2 }
    'BL-11' = @{ Row = 2; Slot = 1 }
    'BL-01' = @{ Row = 2; Slot = 0 }
    'BL-09' = @{ Row = 2; Slot = 3 }
}
$script:MapRows = 'Windows', 'Defences', 'Hardware'

function Get-ArtData {
    # A picture from report-art, as text that fits inside the page. The report stays one file that opens offline.
    param([Parameter(Mandatory)][string]$Name)
    $file = Join-Path (Join-Path $PSScriptRoot 'report-art') "$Name.webp"
    "data:image/webp;base64,$([Convert]::ToBase64String([System.IO.File]::ReadAllBytes($file)))"
}

function Get-ArtPlaces {
    # Where each picture goes on the board, and the outline that can be clicked.
    [System.IO.File]::ReadAllText((Join-Path (Join-Path $PSScriptRoot 'report-art') 'places.json')) | ConvertFrom-Json
}

function Get-ResultPicture {
    # The check's own tile, shown beside its result. It reuses the picture on the board, so it adds almost nothing to the page.
    param([Parameter(Mandatory)]$Result, [Parameter(Mandatory)]$Art)
    if (-not $script:MapPlaces.ContainsKey($Result.Id)) { return '' }
    $box = $Art."$($Result.Id)-$($Result.Status)"
    $under = if ($Result.Status -eq 'Unknown') { '<use href="#art-board"/>' } else { '' }
    "<svg class=""pic"" viewBox=""$($box.view)"" aria-hidden=""true""><clipPath id=""cut-$($Result.Id)""><path d=""$($box.clip)""/></clipPath><g clip-path=""url(#cut-$($Result.Id))"" filter=""url(#solid)"">$under<use href=""#art-$($Result.Id)""/></g></svg>"
}

function Get-MapSvg {
    # Stacks the pictures from back to front, so nearer tiles cover the ones behind them.
    param([Parameter(Mandatory)][object[]]$Results)
    $art = Get-ArtPlaces
    $board = $art.board
    "<image id=""art-board"" href=""$(Get-ArtData 'board')"" x=""$($board.x)"" y=""$($board.y)"" width=""$($board.w)"" height=""$($board.h)""/>"
    $placed = @($Results | Where-Object { $script:MapPlaces.ContainsKey($_.Id) } |
            Sort-Object { $script:MapPlaces[$_.Id].Row + $script:MapPlaces[$_.Id].Slot }, { $script:MapPlaces[$_.Id].Row })
    foreach ($r in $placed) {
        $key = "$($r.Id)-$($r.Status)"
        $box = $art.$key
        $label = "$(ConvertTo-SafeText $r.Name): $($r.Status)"
        "<a class=""tile $($r.Status)"" href=""#$($r.Id)"" aria-label=""$label""><title>$label</title><g class=""lift""><image id=""art-$($r.Id)"" class=""press"" href=""$(Get-ArtData $key)"" x=""$($box.x)"" y=""$($box.y)"" width=""$($box.w)"" height=""$($box.h)""/></g><path class=""hit"" d=""$($box.hit)""/></a>"
    }
}

function Get-ResultHtml {
    # One result as a list item. Passed checks stay folded until someone opens them.
    param([Parameter(Mandatory)]$Result, $Art)
    $name = ConvertTo-SafeText $Result.Name
    $found = "<p class=""found"">$(ConvertTo-SafeText $Result.Found)</p>"
    $why = "$(ConvertTo-SafeText $Result.Why) Requirement $(ConvertTo-SafeText $Result.Rule)."
    if ($Result.Status -eq 'Pass') {
        # The id sits inside the fold, so a link to it opens the fold.
        return "<li class=""Pass""><details><summary><span>$name</span></summary><div id=""$($Result.Id)"">$found<p class=""why"">$why</p></div></details></li>"
    }
    $do = if ($Result.Status -eq 'Fail') { $Result.Fix } else { 'This one needs a look by hand. If access was refused, run the checker again as administrator.' }
    "<li id=""$($Result.Id)"" class=""$($Result.Status)"">$(Get-ResultPicture $Result $Art)<div><h3>$name</h3>$found</div><div><p class=""do"">$(ConvertTo-SafeText $do)</p><p class=""why"">$why</p></div></li>"
}

function ConvertTo-BaselineHtml {
    # The page design lives in report-template.html. This fills in its {{...}} parts.
    param(
        [Parameter(Mandatory)][object[]]$Results,
        [string]$DeviceText = 'Unknown device',
        [datetime]$Created = (Get-Date)
    )
    $pass = @($Results | Where-Object { $_.Status -eq 'Pass' })
    $fail = @($Results | Where-Object { $_.Status -eq 'Fail' })
    $unknown = @($Results | Where-Object { $_.Status -eq 'Unknown' })

    $headline = if ($fail.Count -eq 1) { '1 setting needs fixing' }
    elseif ($fail.Count) { "$($fail.Count) settings need fixing" }
    elseif ($unknown.Count -eq 1) { '1 check is unknown' }
    elseif ($unknown.Count) { "$($unknown.Count) checks are unknown" }
    else { 'Every check passed' }

    $art = Get-ArtPlaces
    $sections = @(
        if ($fail.Count) { "<section class=""part""><div class=""wrap""><h2>Needs fixing</h2><ul class=""todo"">$(@($fail | ForEach-Object { Get-ResultHtml $_ $art }) -join "`n")</ul></div></section>" }
        if ($unknown.Count) { "<section class=""part""><div class=""wrap""><h2>Could not be read</h2><ul class=""todo"">$(@($unknown | ForEach-Object { Get-ResultHtml $_ $art }) -join "`n")</ul></div></section>" }
        if ($pass.Count) {
            $groups = for ($b = 0; $b -le $script:MapRows.Count; $b++) {
                # The last round collects checks that have no place in the picture.
                $in = @($pass | Where-Object {
                        $place = $script:MapPlaces[$_.Id]
                        if ($place) { $place.Row -eq $b } else { $b -eq $script:MapRows.Count }
                    })
                if (-not $in.Count) { continue }
                $title = if ($b -lt $script:MapRows.Count) { $script:MapRows[$b] } else { 'Other' }
                "<div><h3>$title</h3><ul>$(@($in | ForEach-Object { Get-ResultHtml $_ $art }) -join "`n")</ul></div>"
            }
            "<section class=""part""><div class=""wrap""><h2>Passed</h2><div class=""groups"">$(@($groups) -join "`n")</div></div></section>"
        }
    )

    $parts = @{
        HEADLINE = $headline
        PASSED   = "$($pass.Count)"
        FAILED   = "$($fail.Count)"
        UNKNOWN  = "$($unknown.Count)"
        DEVICE   = ConvertTo-SafeText $DeviceText
        CREATED  = $Created.ToString('yyyy-MM-dd HH:mm')
        KEYPASS  = Get-ArtData 'key-Pass'
        KEYFAIL  = Get-ArtData 'key-Fail'
        KEYNONE  = Get-ArtData 'key-Unknown'
        MAP      = @(Get-MapSvg -Results $Results) -join "`n"
        SECTIONS = $sections -join "`n"
    }
    # One pass over the template, so text from the PC is never read as another {{...}} part.
    $template = [System.IO.File]::ReadAllText((Join-Path $PSScriptRoot 'report-template.html'))
    $fill = [System.Text.RegularExpressions.MatchEvaluator] { param($m) $parts[$m.Groups[1].Value] }
    [regex]::Replace($template, '\{\{(HEADLINE|PASSED|FAILED|UNKNOWN|DEVICE|CREATED|KEYPASS|KEYFAIL|KEYNONE|MAP|SECTIONS)\}\}', $fill)
}

Export-ModuleMember -Function Get-BaselineFacts, Test-Baseline, Get-BaselineExitCode, ConvertTo-BaselineHtml, ConvertTo-BaselineJson
