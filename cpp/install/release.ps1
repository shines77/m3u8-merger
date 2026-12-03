param(
    [Parameter(Mandatory)] [string] $FfmpegBin,
    [Parameter(Mandatory)] [string] $FfmpegLicense,
    [Parameter(Mandatory)] [string] $FfmpegSource,
    [Parameter(Mandatory)] [string] $Iscc,
    [string] $Application = (Join-Path $PSScriptRoot '../build/x64/Release/M3U8Merger.exe'),
    [string] $Version = '1.0.0'
)

$ErrorActionPreference = 'Stop'

function Assert-X64Executable([string] $Path) {
    $stream = [IO.File]::OpenRead($Path)
    try {
        $reader = [IO.BinaryReader]::new($stream)
        if ($reader.ReadUInt16() -ne 0x5A4D) { throw "Not a PE executable: $Path" }
        $stream.Position = 0x3C
        $stream.Position = $reader.ReadUInt32()
        if ($reader.ReadUInt32() -ne 0x4550 -or $reader.ReadUInt16() -ne 0x8664) {
            throw "The installer requires an x64 executable: $Path"
        }
    } finally {
        $stream.Dispose()
    }
}

$appExe = (Resolve-Path -LiteralPath $Application).Path
$bin = (Resolve-Path -LiteralPath $FfmpegBin).Path
$license = (Resolve-Path -LiteralPath $FfmpegLicense).Path
$compiler = (Resolve-Path -LiteralPath $Iscc).Path
foreach ($file in @($appExe, (Join-Path $bin 'ffmpeg.exe'), (Join-Path $bin 'ffprobe.exe'))) {
    Assert-X64Executable $file
}
$project = Split-Path -Parent $PSScriptRoot
$appLicense = (Resolve-Path -LiteralPath (Join-Path $project '../LICENSE')).Path
$dist = Join-Path $project 'dist'
$work = Join-Path $project ('.build/release-' + [Guid]::NewGuid().ToString('N'))
[IO.Directory]::CreateDirectory($dist) | Out-Null
[IO.Directory]::CreateDirectory($work) | Out-Null
$notice = Join-Path $work 'ffmpeg-source.txt'
$stagedExe = Join-Path $work 'M3U8Merger.exe'
Copy-Item -LiteralPath $appExe -Destination $stagedExe
[IO.File]::WriteAllLines($notice, @(
    'FFmpeg and FFprobe are separate command-line programs.',
    'Corresponding source and build information:',
    $FfmpegSource
))

$installer = Join-Path $PSScriptRoot 'setup.iss'
$buildArgs = @(
    "/DAppVersion=$Version", "/DAppExe=$stagedExe", "/DFFmpegBin=$bin", "/DFFmpegLicense=$license",
    "/DFFmpegNotice=$notice", "/DAppLicense=$appLicense", "/DDistribution=$dist", $installer
)
& $compiler @buildArgs
if ($LASTEXITCODE -ne 0) { throw "Inno Setup compilation failed with exit code $LASTEXITCODE" }

Get-FileHash -LiteralPath $stagedExe, (Join-Path $dist 'M3U8Merger-Setup-x64.exe')
