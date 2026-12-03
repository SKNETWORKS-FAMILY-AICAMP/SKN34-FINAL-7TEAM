# Dump the local CAIFE PostgreSQL database to backups\caife_<timestamp>.dump.
# Run from the repository root while `docker compose up` is running.
$ErrorActionPreference = 'Stop'
Set-Location (Resolve-Path "$PSScriptRoot\..\..")

New-Item -ItemType Directory -Force -Path backups | Out-Null
$stamp = Get-Date -Format 'yyyyMMdd_HHmm'
$target = "backups\caife_$stamp.dump"

# Dump inside the container: PowerShell redirection would corrupt the binary file.
docker compose exec -T postgres pg_dump -U caife -d caife -Fc --no-owner --no-acl -f /tmp/caife.dump
if ($LASTEXITCODE -ne 0) { throw 'pg_dump failed. Is the postgres service running?' }
docker compose cp postgres:/tmp/caife.dump $target
if ($LASTEXITCODE -ne 0) { throw 'Copying the dump out of the container failed.' }
docker compose exec -T postgres rm -f /tmp/caife.dump | Out-Null

$size = [math]::Round((Get-Item $target).Length / 1MB, 2)
Write-Host "Saved $target ($size MB)"
