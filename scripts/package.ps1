# package.ps1 — build the Rust core and stage artifacts into dist/packages/.
#
#   ./scripts/package.ps1
#
# Windows twin of package.sh (see that file for the step list).

$ErrorActionPreference = "Stop"

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$TargetDir = Join-Path $RepoRoot "target\release"
$PackagesDir = Join-Path $RepoRoot "dist\packages"
$LibDir = Join-Path $PackagesDir "lib"
$IncludeDir = Join-Path $PackagesDir "include"

Write-Host "[package] repo root:    $RepoRoot"
Write-Host "[package] packages dir: $PackagesDir"

# 1) Build.
Write-Host "[package] Building core (cargo build --release)"
cargo build --release --manifest-path (Join-Path $RepoRoot "Cargo.toml")
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

# 2) Stage into dist/packages/{lib,include}.
Write-Host "[package] Staging artifacts into $PackagesDir"
if (Test-Path $PackagesDir) { Remove-Item -Recurse -Force $PackagesDir }
New-Item -ItemType Directory -Force -Path $LibDir, $IncludeDir | Out-Null

$libNames = @("libkylinmask.so", "libkylinmask.dylib", "libkylinmask.a",
              "kylinmask.dll", "kylinmask.lib")
foreach ($name in $libNames) {
    $src = Join-Path $TargetDir $name
    if (Test-Path $src) { Copy-Item $src $LibDir }
}

Copy-Item (Join-Path $RepoRoot "core\include\kylinmask.h") $IncludeDir
# C++ wrapper header — C++ consumers (e.g. KylinOCR's unified logger) include
# <kylinmask.hpp>, so the artifact must ship it alongside the C header.
Copy-Item (Join-Path $RepoRoot "wrappers\cpp\include\kylinmask.hpp") $IncludeDir

# 3) Summary.
Write-Host ""
Write-Host "[package] Summary"
Write-Host "  libraries (dist/packages/lib):"
Get-ChildItem $LibDir | ForEach-Object { Write-Host "    $($_.FullName)" }
Write-Host "  headers (dist/packages/include):"
Get-ChildItem $IncludeDir | ForEach-Object { Write-Host "    $($_.FullName)" }
Write-Host "[package] Done."
