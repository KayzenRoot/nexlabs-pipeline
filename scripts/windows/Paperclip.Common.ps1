# Shared helpers for the local-first Paperclip deployment.
# Compatible with Windows PowerShell 5.1+. Never prints secret values.
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Get-PaperclipRepositoryRoot {
    param([string]$StartPath = $PSScriptRoot)
    $candidate = [IO.Path]::GetFullPath((Join-Path $StartPath '..\..'))
    if (-not (Test-Path (Join-Path $candidate 'deploy\compose.yaml'))) {
        throw "PAPERCLIP_REPOSITORY_ROOT_NOT_FOUND: expected deploy/compose.yaml under $candidate"
    }
    return $candidate
}

function Get-PaperclipRoot {
    param([string]$Root)
    if ($Root) { return [IO.Path]::GetFullPath($Root) }
    if ($env:NEXLABS_PAPERCLIP_ROOT) { return [IO.Path]::GetFullPath($env:NEXLABS_PAPERCLIP_ROOT) }
    if (Test-Path 'D:\') { return 'D:\NexLabs\Paperclip' }
    return (Join-Path $env:LOCALAPPDATA 'NexLabs\Paperclip')
}

function Get-PaperclipPaths {
    param([string]$Root)
    $rootPath = Get-PaperclipRoot -Root $Root
    return [ordered]@{
        Root       = $rootPath
        Data       = (Join-Path $rootPath 'data')
        Secrets    = (Join-Path $rootPath 'secrets')
        SecretFile = (Join-Path (Join-Path $rootPath 'secrets') 'paperclip.env')
        Backups    = (Join-Path $rootPath 'backups')
    }
}

function New-PaperclipDirectory {
    param([string]$Path)
    if (-not (Test-Path $Path)) {
        New-Item -ItemType Directory -Path $Path -Force | Out-Null
    }
}

function Set-OwnerOnlyAcl {
    param([string]$Path)
    if ($env:OS -ne 'Windows_NT') { return }
    if (-not (Test-Path $Path)) { throw "ACL_TARGET_MISSING: $Path" }
    $user = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
    $item = Get-Item -LiteralPath $Path -Force
    $grant = if ($item.PSIsContainer) { "${user}:(OI)(CI)F" } else { "${user}:F" }
    & icacls $Path /reset 2>&1 | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "ACL_RESET_FAILED: $Path" }
    & icacls $Path /inheritance:r 2>&1 | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "ACL_INHERITANCE_REMOVE_FAILED: $Path" }
    & icacls $Path /grant:r $grant 2>&1 | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "ACL_APPLICATION_FAILED: $Path" }
}

function New-PaperclipSecretHex {
    $bytes = New-Object byte[] 32
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
    return [BitConverter]::ToString($bytes).Replace('-', '').ToLowerInvariant()
}

function Read-PaperclipEnvFile {
    param([string]$Path)
    if (-not (Test-Path $Path)) { throw "SECRETS_FILE_MISSING: $Path" }
    $values = @{}
    foreach ($line in Get-Content -LiteralPath $Path -Encoding UTF8) {
        $trimmed = $line.Trim()
        if (-not $trimmed -or $trimmed.StartsWith('#')) { continue }
        $index = $trimmed.IndexOf('=')
        if ($index -lt 1) { continue }
        $key = $trimmed.Substring(0, $index).Trim()
        $value = $trimmed.Substring($index + 1).Trim()
        $values[$key] = $value
    }
    return $values
}

function Assert-PaperclipSecrets {
    param([hashtable]$Values)
    foreach ($name in @('BETTER_AUTH_SECRET', 'PAPERCLIP_TOOL_ACTION_SIGNING_SECRET')) {
        if (-not $Values.ContainsKey($name)) { throw "SECRET_MISSING: $name" }
        $value = [string]$Values[$name]
        if ($value -notmatch '^[0-9a-fA-F]{64}$') { throw "SECRET_INVALID: $name must be 64 hex characters" }
    }
}

function Write-PaperclipSecrets {
    param(
        [string]$SecretFile,
        [switch]$Rotate
    )
    if (Test-Path $SecretFile) {
        $existing = Read-PaperclipEnvFile -Path $SecretFile
        Assert-PaperclipSecrets -Values $existing
        if (-not $Rotate) { return $false }
    }
    New-PaperclipDirectory -Path (Split-Path -Parent $SecretFile)
    Set-OwnerOnlyAcl -Path (Split-Path -Parent $SecretFile)
    $auth = New-PaperclipSecretHex
    $tool = New-PaperclipSecretHex
    $content = "BETTER_AUTH_SECRET=$auth`nPAPERCLIP_TOOL_ACTION_SIGNING_SECRET=$tool`n"
    $utf8 = New-Object System.Text.UTF8Encoding($false)
    [IO.File]::WriteAllText($SecretFile, $content, $utf8)
    Set-OwnerOnlyAcl -Path $SecretFile
    return $true
}

function Enable-PaperclipDockerCli {
    if (Get-Command docker -ErrorAction SilentlyContinue) { return $true }
    $candidates = @(
        (Join-Path $env:ProgramFiles 'Docker\Docker\resources\bin')
    )
    foreach ($candidate in $candidates) {
        $exe = Join-Path $candidate 'docker.exe'
        if (Test-Path $exe) {
            $env:Path = "$candidate;$env:Path"
            return $true
        }
    }
    return $false
}

function Test-PaperclipDocker {
    if (-not (Enable-PaperclipDockerCli)) { return $false }
    try {
        & docker version --format '{{.Server.Version}}' 2>$null | Out-Null
        return ($LASTEXITCODE -eq 0)
    } catch {
        return $false
    }
}

function Assert-PaperclipDocker {
    if (-not (Enable-PaperclipDockerCli)) {
        throw 'DOCKER_CLI_MISSING: install Docker Desktop with WSL2 backend; this WO will not install it without owner authorization'
    }
    & docker version --format '{{.Server.Version}}' 2>$null | Out-Null
    if ($LASTEXITCODE -ne 0) {
        throw 'DOCKER_DAEMON_UNAVAILABLE: start Docker Desktop with WSL2 backend; this WO will not start/enable it without owner authorization'
    }
}

function Get-PaperclipImageReference {
    param([string]$RepositoryRoot)
    $lockPath = Join-Path $RepositoryRoot 'deploy\image-lock.json'
    $lock = Get-Content -LiteralPath $lockPath -Raw -Encoding UTF8 | ConvertFrom-Json
    if (-not $lock.paperclip.image) { throw 'IMAGE_LOCK_PAPERCLIP_MISSING' }
    return [string]$lock.paperclip.image
}

function Set-PaperclipLocalEnvironment {
    param(
        [string]$RepositoryRoot,
        [string]$DataDir,
        [int]$Port = 3100
    )
    $env:PAPERCLIP_IMAGE = Get-PaperclipImageReference -RepositoryRoot $RepositoryRoot
    $env:PAPERCLIP_DATA_DIR = $DataDir.Replace('\', '/')
    $env:PAPERCLIP_PORT = [string]$Port
    $env:PAPERCLIP_PUBLIC_URL = "http://localhost:$Port"
}

function Get-PaperclipComposeArguments {
    param(
        [string]$RepositoryRoot,
        [string]$SecretFile,
        [string[]]$ComposeCommand
    )
    $commandArgs = @(
        'compose',
        '-p', 'nexlabs-paperclip',
        '--env-file', $SecretFile,
        '-f', (Join-Path $RepositoryRoot 'deploy\compose.yaml'),
        '-f', (Join-Path $RepositoryRoot 'deploy\local\compose.yaml')
    )
    if ($ComposeCommand) { $commandArgs += $ComposeCommand }
    return $commandArgs
}

function Get-PaperclipContainerId {
    param(
        [string]$RepositoryRoot,
        [string]$SecretFile
    )
    if (-not (Enable-PaperclipDockerCli)) { return $null }
    $arguments = Get-PaperclipComposeArguments -RepositoryRoot $RepositoryRoot -SecretFile $SecretFile -ComposeCommand @('ps', '-q', 'paperclip')
    $previousProjectName = $env:COMPOSE_PROJECT_NAME
    $env:COMPOSE_PROJECT_NAME = 'nexlabs-paperclip'
    try {
        $id = & docker @arguments 2>$null | Select-Object -First 1
    } finally {
        if ($null -eq $previousProjectName) {
            Remove-Item Env:COMPOSE_PROJECT_NAME -ErrorAction SilentlyContinue
        } else {
            $env:COMPOSE_PROJECT_NAME = $previousProjectName
        }
    }
    if ([string]::IsNullOrWhiteSpace($id)) { return $null }
    return ([string]$id).Trim()
}

function Assert-PaperclipContainerIdentity {
    param(
        [string]$RepositoryRoot,
        [string]$SecretFile
    )
    $id = Get-PaperclipContainerId -RepositoryRoot $RepositoryRoot -SecretFile $SecretFile
    if (-not $id) { throw 'PAPERCLIP_CONTAINER_NOT_FOUND' }
    $image = ((& docker inspect $id --format '{{.Config.Image}}') -join '').Trim()
    $state = ((& docker inspect $id --format '{{.State.Status}}|{{.State.Health.Status}}') -join '').Trim()
    $expected = Get-PaperclipImageReference -RepositoryRoot $RepositoryRoot
    if ($image -ne $expected) { throw "PAPERCLIP_IMAGE_MISMATCH: $image" }
    if ($state -notmatch '^running\|healthy$') { throw "PAPERCLIP_CONTAINER_NOT_HEALTHY: $state" }
    return [pscustomobject]@{ Id = $id; Image = $image; State = $state }
}

function Invoke-PaperclipCompose {
    param(
        [string]$RepositoryRoot,
        [string]$SecretFile,
        [string[]]$ComposeCommand,
        [switch]$Quiet
    )
    $arguments = Get-PaperclipComposeArguments -RepositoryRoot $RepositoryRoot -SecretFile $SecretFile -ComposeCommand $ComposeCommand
    $previousProjectName = $env:COMPOSE_PROJECT_NAME
    $env:COMPOSE_PROJECT_NAME = 'nexlabs-paperclip'
    try {
        if ($Quiet) {
            & docker @arguments 2>&1 | Out-Null
        } else {
            & docker @arguments
        }
        $exitCode = $LASTEXITCODE
    } finally {
        if ($null -eq $previousProjectName) {
            Remove-Item Env:COMPOSE_PROJECT_NAME -ErrorAction SilentlyContinue
        } else {
            $env:COMPOSE_PROJECT_NAME = $previousProjectName
        }
    }
    if ($exitCode -ne 0) { throw "COMPOSE_COMMAND_FAILED: $($ComposeCommand -join ' ')" }
}

function Get-PaperclipPortState {
    param([int]$Port = 3100)
    $listeners = @()
    if (Get-Command Get-NetTCPConnection -ErrorAction SilentlyContinue) {
        $listeners = @(Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue)
    } else {
        $lines = & netstat -ano 2>$null | Select-String -Pattern "LISTENING\s+\d+$"
        foreach ($line in $lines) {
            $parts = ($line.ToString() -split '\s+') | Where-Object { $_ }
            if ($parts.Count -ge 5 -and $parts[1] -match ":$Port$") {
                $listeners += [pscustomobject]@{ LocalAddress = $parts[1]; OwningProcess = [int]$parts[-1] }
            }
        }
    }
    return [pscustomobject]@{
        InUse          = ($listeners.Count -gt 0)
        ListenerCount  = $listeners.Count
        OwningProcess  = $(if ($listeners.Count -gt 0) { $listeners[0].OwningProcess } else { $null })
    }
}

function Get-PaperclipHealth {
    param([int]$Port = 3100)
    try {
        $response = Invoke-WebRequest -UseBasicParsing -Uri "http://127.0.0.1:$Port/api/health" -TimeoutSec 5
        $body = $response.Content | ConvertFrom-Json
        $ok = (
            $response.StatusCode -eq 200 -and
            $body.status -eq 'ok' -and
            $body.deploymentMode -eq 'authenticated' -and
            $body.deploymentExposure -eq 'private'
        )
        return [pscustomobject]@{
            Ok              = [bool]$ok
            StatusCode      = $response.StatusCode
            Status          = $body.status
            BootstrapStatus = $body.bootstrapStatus
        }
    } catch {
        return [pscustomobject]@{ Ok = $false; StatusCode = 0; Status = $null; BootstrapStatus = $null }
    }
}

function Wait-PaperclipHealth {
    param([int]$Port = 3100, [int]$TimeoutSeconds = 120)
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        $health = Get-PaperclipHealth -Port $Port
        if ($health.Ok) { return $true }
        Start-Sleep -Seconds 3
    }
    return $false
}

function Get-PaperclipBackupVolumeRoot {
    param([string]$BackupDir)
    if ([string]::IsNullOrWhiteSpace($BackupDir)) {
        throw 'BACKUP_TARGET_MISSING'
    }
    $inputVolumeRoot = [IO.Path]::GetPathRoot($BackupDir)
    if ($inputVolumeRoot.Length -ne 3 -or
        -not [char]::IsLetter($inputVolumeRoot[0]) -or
        $inputVolumeRoot[1] -ne ':') {
        throw 'BACKUP_TARGET_LOCAL_DRIVE_REQUIRED'
    }
    try {
        $fullPath = [IO.Path]::GetFullPath($BackupDir)
    } catch {
        throw 'BACKUP_TARGET_PATH_INVALID'
    }
    $volumeRoot = [IO.Path]::GetPathRoot($fullPath)
    if ($volumeRoot -notmatch '^[A-Za-z]:\\$') {
        throw 'BACKUP_TARGET_LOCAL_DRIVE_REQUIRED'
    }
    return $volumeRoot.TrimEnd('\')
}

function Test-PaperclipPathWithin {
    param([string]$Path, [string]$Root)
    $fullPath = [IO.Path]::GetFullPath($Path).TrimEnd([char[]]@('\', '/'))
    $fullRoot = [IO.Path]::GetFullPath($Root).TrimEnd([char[]]@('\', '/'))
    if ([string]::Equals($fullPath, $fullRoot, [StringComparison]::OrdinalIgnoreCase)) {
        return $true
    }
    $rootPrefix = $fullRoot + [IO.Path]::DirectorySeparatorChar
    return $fullPath.StartsWith($rootPrefix, [StringComparison]::OrdinalIgnoreCase)
}

function Test-PaperclipBitLockerVolumeEncrypted {
    param([object]$Volume)
    if ($null -eq $Volume) { return $false }
    return ([string]$Volume.VolumeStatus -eq 'FullyEncrypted' -and
        [string]$Volume.ProtectionStatus -eq 'On')
}

function Assert-PaperclipEncryptedVolumePath {
    param([string]$Path)
    if ($env:OS -ne 'Windows_NT') { throw 'RESTORE_ENCRYPTION_CHECK_UNSUPPORTED' }
    $volumeRoot = Get-PaperclipBackupVolumeRoot -BackupDir $Path
    $fullPath = [IO.Path]::GetFullPath($Path)
    $programFilesX86 = [Environment]::GetEnvironmentVariable('ProgramFiles(x86)')
    $protectedRoots = @($env:SystemRoot, $env:ProgramFiles, $programFilesX86) |
        Where-Object { -not [string]::IsNullOrWhiteSpace($_) }
    foreach ($protectedRoot in $protectedRoots) {
        if (Test-PaperclipPathWithin -Path $fullPath -Root $protectedRoot) {
            throw 'RESTORE_TARGET_PROTECTED_LOCATION'
        }
    }
    Assert-PaperclipBackupTargetAncestors -BackupDir $fullPath -VolumeRoot $volumeRoot -ErrorCode 'RESTORE_TARGET_REPARSE_POINT'
    if (-not (Get-Command Get-BitLockerVolume -ErrorAction SilentlyContinue)) {
        throw 'RESTORE_ENCRYPTION_STATUS_UNAVAILABLE'
    }
    try {
        $volumes = @(Get-BitLockerVolume -MountPoint $volumeRoot -ErrorAction Stop)
    } catch {
        throw 'RESTORE_ENCRYPTION_STATUS_UNAVAILABLE'
    }
    if ($volumes.Count -ne 1 -or
        -not (Test-PaperclipBitLockerVolumeEncrypted -Volume $volumes[0])) {
        throw 'RESTORE_TARGET_ENCRYPTION_REQUIRED'
    }
    return $volumeRoot
}

function Assert-PaperclipBackupTargetAncestors {
    param(
        [string]$BackupDir,
        [string]$VolumeRoot,
        [string]$ErrorCode = 'BACKUP_TARGET_REPARSE_POINT'
    )
    $currentPath = [IO.Path]::GetFullPath($BackupDir)
    while (-not [string]::Equals(
            $currentPath.TrimEnd([char[]]@('\', '/')),
            $VolumeRoot.TrimEnd([char[]]@('\', '/')),
            [StringComparison]::OrdinalIgnoreCase)) {
        if (Test-Path -LiteralPath $currentPath) {
            $item = Get-Item -LiteralPath $currentPath -Force -ErrorAction Stop
            if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
                throw $ErrorCode
            }
        }
        $parent = [IO.Path]::GetDirectoryName($currentPath)
        if ([string]::IsNullOrWhiteSpace($parent) -or
            [string]::Equals($parent, $currentPath, [StringComparison]::OrdinalIgnoreCase)) {
            throw 'BACKUP_TARGET_PATH_INVALID'
        }
        $currentPath = $parent
    }
}

function Test-PaperclipBackupTargetOwnerOnlyAcl {
    param([string]$Path)
    try {
        $acl = Get-Acl -LiteralPath $Path -ErrorAction Stop
        if (-not $acl.AreAccessRulesProtected) { return $false }
        $ownerSid = [Security.Principal.WindowsIdentity]::GetCurrent().User
        if ($null -eq $ownerSid) { return $false }
        $rules = @($acl.GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier]))
        if ($rules.Count -ne 1) { return $false }
        $rule = $rules[0]
        $fullControl = [Security.AccessControl.FileSystemRights]::FullControl
        return (
            $rule.IdentityReference.Value -eq $ownerSid.Value -and
            $rule.AccessControlType -eq [Security.AccessControl.AccessControlType]::Allow -and
            (($rule.FileSystemRights -band $fullControl) -eq $fullControl)
        )
    } catch {
        return $false
    }
}

function Assert-PaperclipBackupTargetOwnerOnlyAcl {
    param([string]$Path)
    if (-not (Test-PaperclipBackupTargetOwnerOnlyAcl -Path $Path)) {
        throw 'BACKUP_TARGET_ACL_NOT_PRIVATE'
    }
}

function Prepare-PaperclipEncryptedBackupTarget {
    param(
        [string]$BackupDir,
        [string[]]$ExcludedPaths = @()
    )
    if ($env:OS -ne 'Windows_NT') { throw 'BACKUP_ENCRYPTION_CHECK_UNSUPPORTED' }
    $volumeRoot = Get-PaperclipBackupVolumeRoot -BackupDir $BackupDir
    $fullPath = [IO.Path]::GetFullPath($BackupDir)
    if ($fullPath -eq [IO.Path]::GetPathRoot($fullPath)) {
        throw "BACKUP_TARGET_CANNOT_BE_VOLUME_ROOT"
    }
    $programFilesX86 = [Environment]::GetEnvironmentVariable('ProgramFiles(x86)')
    $protectedRoots = @($env:SystemRoot, $env:ProgramFiles, $programFilesX86) |
        Where-Object { -not [string]::IsNullOrWhiteSpace($_) }
    foreach ($protectedRoot in $protectedRoots) {
        if (Test-PaperclipPathWithin -Path $fullPath -Root $protectedRoot) {
            throw 'BACKUP_TARGET_PROTECTED_LOCATION'
        }
    }
    foreach ($excludedPath in $ExcludedPaths) {
        if ([string]::IsNullOrWhiteSpace($excludedPath)) { continue }
        if ((Test-PaperclipPathWithin -Path $fullPath -Root $excludedPath) -or
            (Test-PaperclipPathWithin -Path $excludedPath -Root $fullPath)) {
            throw 'BACKUP_TARGET_OVERLAPS_LIVE_DATA'
        }
    }
    Assert-PaperclipBackupTargetAncestors -BackupDir $fullPath -VolumeRoot $volumeRoot

    if (-not (Get-Command Get-BitLockerVolume -ErrorAction SilentlyContinue)) {
        throw 'BACKUP_ENCRYPTION_STATUS_UNAVAILABLE'
    }
    try {
        $volumes = @(Get-BitLockerVolume -MountPoint $volumeRoot -ErrorAction Stop)
    } catch {
        throw 'BACKUP_ENCRYPTION_STATUS_UNAVAILABLE'
    }
    if ($volumes.Count -ne 1 -or
        -not (Test-PaperclipBitLockerVolumeEncrypted -Volume $volumes[0])) {
        throw 'BACKUP_TARGET_ENCRYPTION_REQUIRED'
    }

    if (Test-Path -LiteralPath $fullPath) {
        if (-not (Test-Path -LiteralPath $fullPath -PathType Container)) {
            throw 'BACKUP_TARGET_NOT_DIRECTORY'
        }
        Assert-PaperclipBackupTargetOwnerOnlyAcl -Path $fullPath
    } else {
        New-PaperclipDirectory -Path $fullPath
        Set-OwnerOnlyAcl -Path $fullPath
        Assert-PaperclipBackupTargetOwnerOnlyAcl -Path $fullPath
    }
    Assert-PaperclipBackupTargetAncestors -BackupDir $fullPath -VolumeRoot $volumeRoot
    return $fullPath
}

function New-PaperclipBackupArchive {
    param(
        [string]$DataDir,
        [string]$BackupDir
    )
    if (-not (Test-Path $DataDir)) { throw "DATA_DIR_MISSING: $DataDir" }
    $items = @(Get-ChildItem -LiteralPath $DataDir -Force -Recurse)
    if ($items.Count -eq 0) { throw "DATA_DIR_EMPTY: $DataDir" }
    if (Test-Path -LiteralPath $BackupDir) {
        if (-not (Test-Path -LiteralPath $BackupDir -PathType Container)) {
            throw 'BACKUP_TARGET_NOT_DIRECTORY'
        }
        Assert-PaperclipBackupTargetOwnerOnlyAcl -Path $BackupDir
    } else {
        New-PaperclipDirectory -Path $BackupDir
        Set-OwnerOnlyAcl -Path $BackupDir
        Assert-PaperclipBackupTargetOwnerOnlyAcl -Path $BackupDir
    }
    Add-Type -AssemblyName System.IO.Compression
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $stamp = (Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssZ')
    $suffix = [guid]::NewGuid().ToString('N').Substring(0, 8)
    $archive = Join-Path $BackupDir "paperclip-data-$stamp-$suffix.zip"
    $basePath = [IO.Path]::GetFullPath($DataDir).TrimEnd([char[]]@('\', '/'))
    $zip = [IO.Compression.ZipFile]::Open($archive, [IO.Compression.ZipArchiveMode]::Create)
    try {
        foreach ($item in $items) {
            $relative = $item.FullName.Substring($basePath.Length).TrimStart([char[]]@('\', '/')).Replace('\', '/')
            # Codex CLI recreates root-owned sandbox helper binaries under .codex/tmp.
            # They are ephemeral and unreadable from the Windows host; auth/config stay included.
            if ($relative.ToLowerInvariant().StartsWith('.codex/tmp')) { continue }
            if ($item.PSIsContainer) {
                [void]$zip.CreateEntry($relative + '/')
            } else {
                [void][IO.Compression.ZipFileExtensions]::CreateEntryFromFile(
                    $zip,
                    $item.FullName,
                    $relative,
                    [IO.Compression.CompressionLevel]::Optimal
                )
            }
        }
    } finally {
        $zip.Dispose()
    }
    $hash = (Get-FileHash -Algorithm SHA256 -LiteralPath $archive).Hash.ToLowerInvariant()
    $sidecar = "$archive.sha256"
    $utf8 = New-Object System.Text.UTF8Encoding($false)
    [IO.File]::WriteAllText($sidecar, "$hash  $([IO.Path]::GetFileName($archive))`n", $utf8)
    Set-OwnerOnlyAcl -Path $archive
    Set-OwnerOnlyAcl -Path $sidecar
    return [pscustomobject]@{
        ArchivePath = $archive
        HashPath    = $sidecar
        Sha256      = $hash
    }
}

function Assert-PaperclipIsolatedRestoreTarget {
    param([string]$Root, [string]$TargetDir)
    $rootPath = [IO.Path]::GetFullPath($Root)
    $targetPath = [IO.Path]::GetFullPath($TargetDir)
    $parent = [IO.Path]::GetDirectoryName($targetPath)
    $trim = [char[]]@('\', '/')
    if (-not [string]::Equals($rootPath.TrimEnd($trim), $parent.TrimEnd($trim), [StringComparison]::OrdinalIgnoreCase)) {
        throw 'RESTORE_TARGET_NOT_DIRECT_CHILD'
    }
    if ([IO.Path]::GetFileName($targetPath) -notmatch '^restore-test-[a-zA-Z0-9][a-zA-Z0-9-]{0,80}$') {
        throw 'RESTORE_TARGET_NOT_ISOLATED'
    }
    if (-not (Test-Path -LiteralPath $rootPath -PathType Container)) {
        throw 'RESTORE_ROOT_MISSING'
    }
    # Reject junctions/symlinks in the root and all existing ancestors.
    $ancestor = Get-Item -LiteralPath $rootPath -Force -ErrorAction Stop
    while ($null -ne $ancestor) {
        if (($ancestor.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
            throw 'RESTORE_ROOT_REPARSE_POINT'
        }
        $ancestor = $ancestor.Parent
    }
    if ((Test-Path -LiteralPath $targetPath) -or ($null -ne (Get-Item -LiteralPath $targetPath -Force -ErrorAction SilentlyContinue))) {
        throw 'RESTORE_TARGET_ALREADY_EXISTS'
    }
}

function Expand-PaperclipBackupArchive {
    param(
        [string]$ArchivePath,
        [string]$TargetDir,
        [switch]$Force
    )
    if ($Force) { throw 'RESTORE_FORCE_FORBIDDEN' }
    if (-not (Test-Path $ArchivePath)) { throw "BACKUP_MISSING: $ArchivePath" }
    $sidecar = "$ArchivePath.sha256"
    if (-not (Test-Path $sidecar)) { throw "BACKUP_SIDECAR_MISSING: $ArchivePath" }
    $expected = (Get-Content -LiteralPath $sidecar -TotalCount 1).Split(' ')[0].Trim().ToLowerInvariant()
    if ($expected -notmatch '^[0-9a-f]{64}$') { throw "BACKUP_SIDECAR_INVALID: $ArchivePath" }
    $actual = (Get-FileHash -Algorithm SHA256 -LiteralPath $ArchivePath).Hash.ToLowerInvariant()
    if ($expected -ne $actual) { throw "BACKUP_HASH_MISMATCH: $ArchivePath" }
    if ((Test-Path -LiteralPath $TargetDir) -or ($null -ne (Get-Item -LiteralPath $TargetDir -Force -ErrorAction SilentlyContinue))) {
        throw 'RESTORE_TARGET_ALREADY_EXISTS'
    }
    # No -Force: directory creation must fail if it already exists.
    New-Item -ItemType Directory -Path $TargetDir -ErrorAction Stop | Out-Null
    Set-OwnerOnlyAcl -Path $TargetDir
    Expand-Archive -LiteralPath $ArchivePath -DestinationPath $TargetDir
    return $TargetDir
}

function Get-PaperclipRestorePermissionsDockerArguments {
    param([string]$DataDir, [string]$Image)
    if ([string]::IsNullOrWhiteSpace($DataDir) -or
        [string]::IsNullOrWhiteSpace($Image) -or
        $Image -notmatch '@sha256:[0-9a-f]{64}$') {
        throw 'RESTORE_HELPER_IMAGE_OR_TARGET_INVALID'
    }
    $mount = [IO.Path]::GetFullPath($DataDir).Replace('\', '/')
    $volume = "${mount}:/paperclip"
    $repairCommand = 'chown -R node:node /paperclip/instances/default && chmod 700 /paperclip/instances/default && chmod -R go-rwx /paperclip/instances/default/db'
    return @(
        'run', '--rm', '--pull=never', '--network', 'none', '--read-only',
        '--user', '0:0', '--cap-drop=ALL', '--cap-add=CHOWN',
        '--cap-add=FOWNER', '--cap-add=DAC_OVERRIDE',
        '--security-opt', 'no-new-privileges', '--cpus=1',
        '--memory=512m', '--memory-swap=512m', '--pids-limit=64',
        '--entrypoint', 'sh', '--volume', $volume, $Image, '-c', $repairCommand
    )
}

function Get-PaperclipRestoreStageStatus {
    param([bool]$PermissionsRepaired)
    if ($PermissionsRepaired) { return 'RESTORE_STAGED_VALIDATION_PENDING' }
    return 'RESTORE_EXTRACTED_ONLY_VALIDATION_REQUIRED'
}

function Repair-PaperclipRestoredPermissions {
    param([string]$DataDir)
    if (-not (Enable-PaperclipDockerCli)) { return $false }
    $dbDir = Join-Path $DataDir 'instances\default\db'
    if (-not (Test-Path $dbDir)) { return $false }
    $repositoryRoot = Get-PaperclipRepositoryRoot
    $image = Get-PaperclipImageReference -RepositoryRoot $repositoryRoot
    & docker image inspect $image 2>$null | Out-Null
    if ($LASTEXITCODE -ne 0) { return $false }
    $arguments = Get-PaperclipRestorePermissionsDockerArguments -DataDir $DataDir -Image $image
    & docker @arguments 2>&1 | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'RESTORE_PERMISSION_REPAIR_FAILED' }
    return $true
}
