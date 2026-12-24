<#
.SYNOPSIS
    Moves large academic benchmark datasets (data/ ~432 MB) and research artifacts (research/ ~22 MB)
    out of the main Ordivanta app repository into an external directory so the production checkout stays under 15 MB.
#>
param(
    [string]$TargetDir = "..\ordivanta-benchmarks"
)

New-Item -ItemType Directory -Force -Path $TargetDir | Out-Null

foreach ($folder in @("data", "research")) {
    if (Test-Path $folder) {
        $dest = Join-Path $TargetDir $folder
        Write-Host "Moving $folder -> $dest ..."
        Move-Item -Path $folder -Destination $dest -Force
    }
}

Write-Host "Done. Commit the git removal in the main repo and push $TargetDir to its own benchmark repository."
