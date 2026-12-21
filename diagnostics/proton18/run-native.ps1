$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$out = New-Item -ItemType Directory -Force -Path 'diagnostic-output'
$source = Join-Path $PSScriptRoot 'pipe-close-probe.c'
$expected = '9077caa2f7febfa5f6a86c1a946605a56b872b256602633b2056eaf8ae1588aa'
$sourceHash = (Get-FileHash -Algorithm SHA256 $source).Hash.ToLowerInvariant()
if ($sourceHash -ne $expected) { throw "Unexpected probe source hash: $sourceHash" }

$os = Get-CimInstance Win32_OperatingSystem
$provenance = [ordered]@{
    os = $os.Caption; osVersion = $os.Version; osBuild = $os.BuildNumber
    hostArchitecture = [string][System.Runtime.InteropServices.RuntimeInformation]::OSArchitecture
    imageOS = $env:ImageOS; imageVersion = $env:ImageVersion
    revision = $env:GITHUB_SHA; sourceSha256 = $sourceHash
}
$provenance | ConvertTo-Json | Set-Content (Join-Path $out 'provenance.json')
if ($provenance.hostArchitecture -ne 'X64') { throw 'Expected an x64 reference host' }
$vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio/Installer/vswhere.exe'
$vs = & $vswhere -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
if ($LASTEXITCODE -ne 0 -or -not $vs) { throw 'MSVC toolchain not found' }
$setup = Join-Path $vs 'Common7/Tools/VsDevCmd.bat'

$results = foreach ($job in @(
    @{ Arch='x86'; Machine=0x014c; Variant='PE32 / WOW64' },
    @{ Arch='x64'; Machine=0x8664; Variant='PE32+ / native x64' }
)) {
    $arch = $job.Arch
    $exe = Join-Path $out "probe-$arch.exe"
    $row = [ordered]@{
        arch=$arch; variant=$job.Variant; compileExit=$null; machine=$null; exeSha256=$null
        rawExit=$null; marker=$false; outcome='not run'
    }
    try {
        $build = 'call "{0}" -no_logo -arch={1} -host_arch=x64 && cl /nologo /std:c11 /W4 "/Fo{2}" "/Fe{3}" "{4}"' -f
            $setup, $arch, (Join-Path $out "probe-$arch.obj"), $exe, $source
        & cmd.exe /d /c $build *> (Join-Path $out "$arch-build.txt")
        $row.compileExit = $LASTEXITCODE
        if ($row.compileExit -ne 0) { throw 'probe compile failed' }
        $bytes = [IO.File]::ReadAllBytes($exe)
        $pe = [BitConverter]::ToInt32($bytes, 0x3c)
        $machine = [BitConverter]::ToUInt16($bytes, $pe + 4)
        if ([BitConverter]::ToUInt32($bytes, $pe) -ne 0x4550 -or $machine -ne $job.Machine) {
            throw 'unexpected PE machine'
        }
        $row.machine = ('0x{0:x4}' -f $machine)
        $row.exeSha256 = (Get-FileHash -Algorithm SHA256 $exe).Hash.ToLowerInvariant()
        $stdout = Join-Path $out "$arch-stdout.txt"
        $stderr = Join-Path $out "$arch-stderr.txt"
        $process = Start-Process -FilePath $exe -NoNewWindow -PassThru -RedirectStandardOutput $stdout -RedirectStandardError $stderr
        if (-not $process.WaitForExit(45000)) {
            try { $process.Kill($true) } catch { Write-Warning "Probe process tree kill failed: $_" }
            throw 'probe timed out'
        }
        $row.rawExit = $process.ExitCode
        $row.marker = [bool](Select-String -Path $stdout -Pattern '^alias_gate=[012] ownership_observation=[02]$' -Quiet)
        if (-not $row.marker -or $row.rawExit -notin 0,1) { $row.outcome = 'inconclusive' }
        elseif ($row.rawExit -eq 1) { $row.outcome = 'alias continuation mismatch' }
        else { $row.outcome = 'alias gate passed; ownership observed' }
    } catch {
        $row.outcome = "inconclusive: $($_.Exception.Message)"
    }
    $row | ConvertTo-Json | Set-Content (Join-Path $out "$arch-result.json")
    if ($row.compileExit -ne 0 -and (Test-Path (Join-Path $out "$arch-build.txt"))) {
        Get-Content (Join-Path $out "$arch-build.txt") | ForEach-Object { Write-Host $_ }
    }
    if (Test-Path (Join-Path $out "$arch-stdout.txt")) {
        Get-Content (Join-Path $out "$arch-stdout.txt") | ForEach-Object { Write-Host "$arch $_" }
    }
    [PSCustomObject]$row
}
$results | ConvertTo-Json | Tee-Object -FilePath (Join-Path $out 'results.json')
if (@($results).Count -ne 2 -or @($results | Where-Object { -not $_.marker -or $_.rawExit -ne 0 }).Count) { exit 1 }
exit 0
