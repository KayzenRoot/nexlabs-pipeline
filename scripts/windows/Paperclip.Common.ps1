# Shared helpers for the local-first Paperclip deployment.
# Compatible with Windows PowerShell 5.1+. Never prints secret values.
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Assert-PaperclipNoShortPathAlias {
    param([string]$Path, [string]$ErrorCode = 'PAPERCLIP_SHORT_PATH_ALIAS_UNSUPPORTED')
    foreach ($segment in ($Path -split '[\\/]')) {
        if ($segment -match '^[^\\/.]{1,6}~[0-9]+(?:\.[^\\/.]{0,3})?$') {
            throw $ErrorCode
        }
    }
    $fullPath = [IO.Path]::GetFullPath($Path)
    return $fullPath
}

function Get-PaperclipDriveType {
    param([string]$DriveRoot)
    try {
        return ([System.IO.DriveInfo]::new($DriveRoot)).DriveType
    } catch {
        return [System.IO.DriveType]::Unknown
    }
}

function Assert-PaperclipLocalAbsolutePath {
    param([string]$Path, [string]$ErrorCode = 'BACKUP_TARGET_LOCAL_DRIVE_REQUIRED')
    if ([string]::IsNullOrWhiteSpace($Path) -or $Path -notmatch '^[A-Za-z]:[\\/]') {
        throw $ErrorCode
    }
    $driveRoot = [IO.Path]::GetPathRoot($Path)
    $driveType = Get-PaperclipDriveType -DriveRoot $driveRoot
    if ($driveType -notin @([System.IO.DriveType]::Fixed, [System.IO.DriveType]::Removable)) {
        throw $ErrorCode
    }
    return $Path
}

function Assert-PaperclipLocalPathNoReparse {
    param(
        [string]$Path,
        [string]$ErrorCode = 'PAPERCLIP_PATH_REPARSE_POINT',
        [switch]$AllowMissingPath
    )
    if ([string]::IsNullOrWhiteSpace($Path) -or $Path -notmatch '^[A-Za-z]:[\\/]') {
        throw $ErrorCode
    }
    try {
        $fullPath = [IO.Path]::GetFullPath($Path)
        $volumeRoot = [IO.Path]::GetPathRoot($fullPath)
    } catch {
        throw $ErrorCode
    }
    if ($volumeRoot -notmatch '^[A-Za-z]:\\$') {
        throw $ErrorCode
    }
    $currentPath = $volumeRoot
    $segments = @($fullPath.Substring($volumeRoot.Length) -split '[\\/]' | Where-Object { -not [string]::IsNullOrWhiteSpace($_) })
    foreach ($segment in $segments) {
        $currentPath = Join-Path -Path $currentPath -ChildPath $segment
        try {
            $attributes = [IO.File]::GetAttributes($currentPath)
        } catch [IO.FileNotFoundException] {
            if ($AllowMissingPath) { break }
            throw $ErrorCode
        } catch [IO.DirectoryNotFoundException] {
            if ($AllowMissingPath) { break }
            throw $ErrorCode
        } catch {
            throw $ErrorCode
        }
        if (($attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
            throw $ErrorCode
        }
    }
    return $fullPath
}

function Assert-PaperclipLocalSourcePath {
    param(
        [string]$Path,
        [string]$ErrorCode = 'PAPERCLIP_SOURCE_LOCAL_PATH_REQUIRED',
        [string]$ShortPathErrorCode = 'PAPERCLIP_SHORT_PATH_ALIAS_UNSUPPORTED',
        [switch]$AllowMissingPath
    )
    $absolutePath = Assert-PaperclipLocalAbsolutePath -Path $Path -ErrorCode $ErrorCode
    $fullPath = Assert-PaperclipNoShortPathAlias -Path $absolutePath -ErrorCode $ShortPathErrorCode
    return Assert-PaperclipLocalPathNoReparse -Path $fullPath -ErrorCode $ErrorCode -AllowMissingPath:$AllowMissingPath
}

function ConvertTo-PaperclipComparableMountSource {
    param([string]$Source)
    if ([string]::IsNullOrWhiteSpace($Source)) { return $null }
    if ($Source -match '^([A-Za-z]):[\\/]') {
        $windowsPath = $Source
    } elseif ($Source -match '^/run/desktop/mnt/host/([A-Za-z])/(.+)$') {
        $windowsPath = ('{0}:\{1}' -f $Matches[1], $Matches[2].Replace('/', '\'))
    } else {
        return $null
    }
    return [IO.Path]::GetFullPath($windowsPath).TrimEnd([char[]]@('\', '/'))
}

function Assert-PaperclipDataMountIdentity {
    param(
        [string]$MountsJson,
        [string]$DataDir
    )
    try {
        $mounts = @(ConvertFrom-Json -InputObject $MountsJson -ErrorAction Stop)
    } catch {
        throw 'PAPERCLIP_DATA_MOUNT_UNVERIFIABLE'
    }
    $dataMounts = @($mounts | Where-Object {
        $_ -and [string]::Equals([string]$_.Destination, '/paperclip', [StringComparison]::Ordinal)
    })
    if ($dataMounts.Count -ne 1 -or [string]$dataMounts[0].Type -ne 'bind') {
        throw 'PAPERCLIP_DATA_MOUNT_MISMATCH'
    }
    try {
        $expectedSource = Assert-PaperclipNoShortPathAlias -Path (Assert-PaperclipLocalAbsolutePath -Path $DataDir -ErrorCode 'PAPERCLIP_DATA_PATH_UNSUPPORTED') -ErrorCode 'PAPERCLIP_DATA_SHORT_PATH_UNSUPPORTED'
        $actualSource = ConvertTo-PaperclipComparableMountSource -Source ([string]$dataMounts[0].Source)
    } catch {
        throw 'PAPERCLIP_DATA_MOUNT_UNVERIFIABLE'
    }
    if ([string]::IsNullOrWhiteSpace($actualSource) -or
        -not [string]::Equals(
            $actualSource,
            $expectedSource.TrimEnd([char[]]@('\', '/')),
            [StringComparison]::OrdinalIgnoreCase
        )) {
        throw 'PAPERCLIP_DATA_MOUNT_MISMATCH'
    }
    return [pscustomobject]@{ Type = 'bind'; Destination = '/paperclip'; SourceMatchesDataDir = $true }
}

function Assert-PaperclipDockerEnvironment {
    foreach ($name in @('DOCKER_HOST', 'DOCKER_CONTEXT', 'DOCKER_TLS_VERIFY', 'DOCKER_CERT_PATH')) {
        if (-not [string]::IsNullOrWhiteSpace([Environment]::GetEnvironmentVariable($name))) {
            throw "DOCKER_ENVIRONMENT_OVERRIDE_FORBIDDEN: $name"
        }
    }
}

function Assert-PaperclipLocalDockerEndpoint {
    param([string]$Endpoint)
    Assert-PaperclipDockerEnvironment
    if ($Endpoint -notmatch '^npipe:/{2,4}\./pipe/[A-Za-z0-9._-]+$') {
        throw 'DOCKER_ENDPOINT_NOT_LOCAL_NAMED_PIPE'
    }
    return $Endpoint
}

function Get-PaperclipLocalDockerHost {
    Assert-PaperclipDockerEnvironment
    if (-not (Enable-PaperclipDockerCli)) { throw 'DOCKER_CLI_MISSING' }
    $context = ((& docker context show 2>$null | Select-Object -First 1) -join '').Trim()
    if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($context)) {
        throw 'DOCKER_CONTEXT_UNAVAILABLE'
    }
    $endpoint = ((& docker context inspect $context --format '{{.Endpoints.docker.Host}}' 2>$null | Select-Object -First 1) -join '').Trim()
    if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($endpoint)) {
        throw 'DOCKER_CONTEXT_ENDPOINT_UNAVAILABLE'
    }
    return Assert-PaperclipLocalDockerEndpoint -Endpoint $endpoint
}

function Get-PaperclipDockerHostArguments {
    param([string]$DockerHost)
    Assert-PaperclipDockerEnvironment
    $endpoint = Assert-PaperclipLocalDockerEndpoint -Endpoint $DockerHost
    return @('--host', $endpoint)
}

function Test-PaperclipAclAllowsUntrustedWrite {
    param([object]$Acl)
    try {
        $ownerSid = [Security.Principal.WindowsIdentity]::GetCurrent().User
        if ($null -eq $ownerSid) { return $true }
        $trusted = @($ownerSid.Value, 'S-1-5-18', 'S-1-5-32-544', 'S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464')
        $aclOwner = $Acl.GetOwner([Security.Principal.SecurityIdentifier])
        if ($null -eq $aclOwner -or $trusted -notcontains $aclOwner.Value) { return $true }
        $unsafe = [Security.AccessControl.FileSystemRights]::Write -bor
            [Security.AccessControl.FileSystemRights]::Delete -bor
            [Security.AccessControl.FileSystemRights]::DeleteSubdirectoriesAndFiles -bor
            [Security.AccessControl.FileSystemRights]::ChangePermissions -bor
            [Security.AccessControl.FileSystemRights]::TakeOwnership
        foreach ($rule in @($Acl.GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier]))) {
            if ($rule.AccessControlType -ne [Security.AccessControl.AccessControlType]::Allow) { continue }
            if ($trusted -contains $rule.IdentityReference.Value) { continue }
            if (($rule.FileSystemRights -band $unsafe) -ne 0) { return $true }
        }
        return $false
    } catch {
        return $true
    }
}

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
    if ((Get-PaperclipDriveType -DriveRoot 'D:\') -eq [System.IO.DriveType]::Fixed) { return 'D:\NexLabs\Paperclip' }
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
        $dockerHost = Get-PaperclipLocalDockerHost
        $dockerHostArguments = @(Get-PaperclipDockerHostArguments -DockerHost $dockerHost)
        & docker @dockerHostArguments version --format '{{.Server.Version}}' 2>$null | Out-Null
        return ($LASTEXITCODE -eq 0)
    } catch {
        return $false
    }
}

function Assert-PaperclipDocker {
    param([string]$DockerHost)
    if (-not (Enable-PaperclipDockerCli)) {
        throw 'DOCKER_CLI_MISSING: install Docker Desktop with WSL2 backend; this WO will not install it without owner authorization'
    }
    if ([string]::IsNullOrWhiteSpace($DockerHost)) {
        $DockerHost = Get-PaperclipLocalDockerHost
    }
    $dockerHostArguments = @(Get-PaperclipDockerHostArguments -DockerHost $DockerHost)
    & docker @dockerHostArguments version --format '{{.Server.Version}}' 2>$null | Out-Null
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
        [string]$SecretFile,
        [string]$DockerHost
    )
    if (-not (Enable-PaperclipDockerCli)) { return $null }
    if ([string]::IsNullOrWhiteSpace($DockerHost)) {
        $DockerHost = Get-PaperclipLocalDockerHost
    }
    $dockerHostArguments = @(Get-PaperclipDockerHostArguments -DockerHost $DockerHost)
    $arguments = Get-PaperclipComposeArguments -RepositoryRoot $RepositoryRoot -SecretFile $SecretFile -ComposeCommand @('ps', '-q', 'paperclip')
    $previousProjectName = $env:COMPOSE_PROJECT_NAME
    $env:COMPOSE_PROJECT_NAME = 'nexlabs-paperclip'
    try {
        $id = & docker @dockerHostArguments @arguments 2>$null | Select-Object -First 1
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
        [string]$SecretFile,
        [string]$DockerHost,
        [string]$DataDir
    )
    if ([string]::IsNullOrWhiteSpace($DockerHost)) {
        $DockerHost = Get-PaperclipLocalDockerHost
    }
    $dockerHostArguments = @(Get-PaperclipDockerHostArguments -DockerHost $DockerHost)
    $id = Get-PaperclipContainerId -RepositoryRoot $RepositoryRoot -SecretFile $SecretFile -DockerHost $DockerHost
    if (-not $id) { throw 'PAPERCLIP_CONTAINER_NOT_FOUND' }
    $image = ((& docker @dockerHostArguments inspect $id --format '{{.Config.Image}}') -join '').Trim()
    $state = ((& docker @dockerHostArguments inspect $id --format '{{.State.Status}}|{{.State.Health.Status}}') -join '').Trim()
    if ($LASTEXITCODE -ne 0) { throw 'PAPERCLIP_CONTAINER_INSPECT_FAILED' }
    $expected = Get-PaperclipImageReference -RepositoryRoot $RepositoryRoot
    if ($image -ne $expected) { throw "PAPERCLIP_IMAGE_MISMATCH: $image" }
    if ($state -notmatch '^running\|healthy$') { throw "PAPERCLIP_CONTAINER_NOT_HEALTHY: $state" }
    $dataMountVerified = $false
    if (-not [string]::IsNullOrWhiteSpace($DataDir)) {
        $mountsJson = ((& docker @dockerHostArguments inspect $id --format '{{json .Mounts}}') -join '').Trim()
        if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($mountsJson)) {
            throw 'PAPERCLIP_DATA_MOUNT_UNAVAILABLE'
        }
        $mount = Assert-PaperclipDataMountIdentity -MountsJson $mountsJson -DataDir $DataDir
        $dataMountVerified = $mount.SourceMatchesDataDir
    }
    return [pscustomobject]@{ Id = $id; Image = $image; State = $state; DataMountVerified = $dataMountVerified }
}

function Invoke-PaperclipCompose {
    param(
        [string]$RepositoryRoot,
        [string]$SecretFile,
        [string[]]$ComposeCommand,
        [string]$DockerHost,
        [switch]$Quiet
    )
    if ([string]::IsNullOrWhiteSpace($DockerHost)) {
        $DockerHost = Get-PaperclipLocalDockerHost
    }
    $dockerHostArguments = @(Get-PaperclipDockerHostArguments -DockerHost $DockerHost)
    $arguments = Get-PaperclipComposeArguments -RepositoryRoot $RepositoryRoot -SecretFile $SecretFile -ComposeCommand $ComposeCommand
    $previousProjectName = $env:COMPOSE_PROJECT_NAME
    $env:COMPOSE_PROJECT_NAME = 'nexlabs-paperclip'
    try {
        if ($Quiet) {
            & docker @dockerHostArguments @arguments 2>&1 | Out-Null
        } else {
            & docker @dockerHostArguments @arguments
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
    $absolutePath = Assert-PaperclipLocalAbsolutePath -Path $Path -ErrorCode 'RESTORE_TARGET_LOCAL_PATH_REQUIRED'
    $fullPath = Assert-PaperclipNoShortPathAlias -Path $absolutePath -ErrorCode 'RESTORE_TARGET_SHORT_PATH_UNSUPPORTED'
    $fullPath = Assert-PaperclipLocalPathNoReparse -Path $fullPath -ErrorCode 'RESTORE_TARGET_REPARSE_POINT' -AllowMissingPath
    $volumeRoot = Get-PaperclipBackupVolumeRoot -BackupDir $fullPath
    $programFilesX86 = [Environment]::GetEnvironmentVariable('ProgramFiles(x86)')
    $protectedRoots = @($env:SystemRoot, $env:ProgramFiles, $programFilesX86) |
        Where-Object { -not [string]::IsNullOrWhiteSpace($_) }
    foreach ($protectedRoot in $protectedRoots) {
        if (Test-PaperclipPathWithin -Path $fullPath -Root $protectedRoot) {
            throw 'RESTORE_TARGET_PROTECTED_LOCATION'
        }
    }
    Assert-PaperclipBackupTargetAncestors -BackupDir $fullPath -VolumeRoot $volumeRoot -ErrorCode 'RESTORE_TARGET_REPARSE_POINT' -AclErrorCode 'RESTORE_TARGET_PARENT_ACL_UNSAFE'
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
        [string]$ErrorCode = 'BACKUP_TARGET_REPARSE_POINT',
        [string]$AclErrorCode = 'BACKUP_TARGET_PARENT_ACL_UNSAFE'
    )
    $currentPath = [IO.Path]::GetFullPath($BackupDir)
    $rootPath = $VolumeRoot.TrimEnd([char[]]@('\', '/'))
    while ($true) {
        if (Test-Path -LiteralPath $currentPath) {
            $item = Get-Item -LiteralPath $currentPath -Force -ErrorAction Stop
            if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
                throw $ErrorCode
            }
            $acl = Get-Acl -LiteralPath $currentPath -ErrorAction Stop
            if (Test-PaperclipAclAllowsUntrustedWrite -Acl $acl) {
                throw $AclErrorCode
            }
        }
        if ([string]::Equals(
                $currentPath.TrimEnd([char[]]@('\', '/')),
                $rootPath,
                [StringComparison]::OrdinalIgnoreCase)) { break }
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
        $aclOwner = $acl.GetOwner([Security.Principal.SecurityIdentifier])
        if ($null -eq $aclOwner -or $aclOwner.Value -ne $ownerSid.Value) { return $false }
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

function Assert-PaperclipSecretRecoveryConfirmed {
    param([bool]$Confirmed)
    if (-not $Confirmed) { throw 'SECRET_RECOVERY_CONFIRMATION_REQUIRED' }
    return $true
}

function Prepare-PaperclipEncryptedBackupTarget {
    param(
        [string]$BackupDir,
        [string[]]$ExcludedPaths = @()
    )
    if ($env:OS -ne 'Windows_NT') { throw 'BACKUP_ENCRYPTION_CHECK_UNSUPPORTED' }
    $absolutePath = Assert-PaperclipLocalAbsolutePath -Path $BackupDir -ErrorCode 'BACKUP_TARGET_LOCAL_DRIVE_REQUIRED'
    $fullPath = Assert-PaperclipNoShortPathAlias -Path $absolutePath -ErrorCode 'BACKUP_TARGET_SHORT_PATH_UNSUPPORTED'
    $fullPath = Assert-PaperclipLocalPathNoReparse -Path $fullPath -ErrorCode 'BACKUP_TARGET_REPARSE_POINT' -AllowMissingPath
    $volumeRoot = Get-PaperclipBackupVolumeRoot -BackupDir $fullPath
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

function Get-PaperclipRelativeArchivePath {
    param([string]$DataDir, [string]$ItemPath)
    $separators = [char[]]@([IO.Path]::DirectorySeparatorChar, [IO.Path]::AltDirectorySeparatorChar)
    $basePath = [IO.Path]::GetFullPath($DataDir).TrimEnd($separators)
    return $ItemPath.Substring($basePath.Length).TrimStart($separators).
        Replace([IO.Path]::DirectorySeparatorChar, '/').
        Replace([IO.Path]::AltDirectorySeparatorChar, '/')
}

function Test-PaperclipExcludedArchivePath {
    param([string]$RelativePath)
    $normalized = $RelativePath.Replace([IO.Path]::DirectorySeparatorChar, '/').
        Replace([IO.Path]::AltDirectorySeparatorChar, '/').TrimStart([char]'/')
    return ([string]::Equals($normalized, '.codex/tmp', [StringComparison]::OrdinalIgnoreCase) -or
        $normalized.StartsWith('.codex/tmp/', [StringComparison]::OrdinalIgnoreCase))
}

function Get-PaperclipFileLinkCount {
    param([string]$Path)
    if ($env:OS -ne 'Windows_NT') { throw 'BACKUP_SOURCE_LINK_COUNT_UNAVAILABLE' }
    $stream = $null
    try {
        if (-not ('PaperclipNativeFileIdentity' -as [type])) {
            Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
using Microsoft.Win32.SafeHandles;

[StructLayout(LayoutKind.Sequential)]
public struct PaperclipByHandleFileInformation
{
    public UInt32 FileAttributes;
    public System.Runtime.InteropServices.ComTypes.FILETIME CreationTime;
    public System.Runtime.InteropServices.ComTypes.FILETIME LastAccessTime;
    public System.Runtime.InteropServices.ComTypes.FILETIME LastWriteTime;
    public UInt32 VolumeSerialNumber;
    public UInt32 FileSizeHigh;
    public UInt32 FileSizeLow;
    public UInt32 NumberOfLinks;
    public UInt32 FileIndexHigh;
    public UInt32 FileIndexLow;
}

public static class PaperclipNativeFileIdentity
{
    [DllImport("kernel32.dll", SetLastError = true)]
    public static extern bool GetFileInformationByHandle(SafeFileHandle handle, out PaperclipByHandleFileInformation info);

}
"@
        }
        $stream = [IO.File]::Open(
            $Path,
            [IO.FileMode]::Open,
            [IO.FileAccess]::Read,
            ([IO.FileShare]::ReadWrite -bor [IO.FileShare]::Delete)
        )
        $information = New-Object PaperclipByHandleFileInformation
        if (-not [PaperclipNativeFileIdentity]::GetFileInformationByHandle($stream.SafeFileHandle, [ref]$information)) {
            throw 'BACKUP_SOURCE_LINK_COUNT_UNAVAILABLE'
        }
        return [uint32]$information.NumberOfLinks
    } catch {
        throw 'BACKUP_SOURCE_LINK_COUNT_UNAVAILABLE'
    } finally {
        if ($null -ne $stream) { $stream.Dispose() }
    }
}

function Assert-PaperclipFileHasSingleLink {
    param([string]$Path)
    if ((Get-PaperclipFileLinkCount -Path $Path) -ne 1) {
        throw 'BACKUP_SOURCE_HARDLINK_UNSUPPORTED'
    }
}

function Get-PaperclipBackupSourceItems {
    param([string]$DataDir)
    $dataPath = Assert-PaperclipLocalSourcePath -Path $DataDir -ErrorCode 'BACKUP_SOURCE_REPARSE_POINT' -ShortPathErrorCode 'BACKUP_DATA_SHORT_PATH_UNSUPPORTED'
    $pendingDirectories = New-Object 'System.Collections.Generic.Stack[string]'
    $items = New-Object 'System.Collections.Generic.List[System.IO.FileSystemInfo]'
    $pendingDirectories.Push($dataPath)
    while ($pendingDirectories.Count -gt 0) {
        $currentDirectory = $pendingDirectories.Pop()
        foreach ($item in @(Get-ChildItem -LiteralPath $currentDirectory -Force -ErrorAction Stop)) {
            if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
                throw 'BACKUP_SOURCE_REPARSE_POINT'
            }
            [void]$items.Add($item)
            if ($item.PSIsContainer) {
                $pendingDirectories.Push($item.FullName)
            }
        }
    }
    return $items.ToArray()
}

function New-PaperclipBackupArchive {
    param(
        [string]$DataDir,
        [string]$BackupDir,
        [string[]]$ExcludedPaths = @()
    )
    $dataPath = Assert-PaperclipLocalSourcePath -Path $DataDir -ErrorCode 'BACKUP_DATA_LOCAL_PATH_REQUIRED' -ShortPathErrorCode 'BACKUP_DATA_SHORT_PATH_UNSUPPORTED' -AllowMissingPath
    if (-not (Test-Path -LiteralPath $dataPath -PathType Container)) { throw 'DATA_DIR_MISSING' }
    foreach ($excludedPath in $ExcludedPaths) {
        if ([string]::IsNullOrWhiteSpace($excludedPath)) { continue }
        if ((Test-PaperclipPathWithin -Path $dataPath -Root $excludedPath) -or
            (Test-PaperclipPathWithin -Path $excludedPath -Root $dataPath)) {
            throw 'BACKUP_DATA_EXCLUDED_PATH_OVERLAP'
        }
    }
    $dataVolumeRoot = Get-PaperclipBackupVolumeRoot -BackupDir $dataPath
    Assert-PaperclipBackupTargetAncestors -BackupDir $dataPath -VolumeRoot $dataVolumeRoot -ErrorCode 'BACKUP_SOURCE_REPARSE_POINT' -AclErrorCode 'BACKUP_SOURCE_PARENT_ACL_UNSAFE'
    $items = @(Get-PaperclipBackupSourceItems -DataDir $dataPath)
    if ($items.Count -eq 0) { throw 'DATA_DIR_EMPTY' }
    $fileCount = 0
    foreach ($item in $items) {
        if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
            throw 'BACKUP_SOURCE_REPARSE_POINT'
        }
        $relative = Get-PaperclipRelativeArchivePath -DataDir $dataPath -ItemPath $item.FullName
        if (Test-PaperclipExcludedArchivePath -RelativePath $relative) { continue }
        if (-not $item.PSIsContainer) {
            Assert-PaperclipFileHasSingleLink -Path $item.FullName
            $fileCount++
        }
    }
    if ($fileCount -eq 0) { throw 'BACKUP_ARCHIVE_NO_DATA_FILES' }
    $allExcludedPaths = @($dataPath) + @($ExcludedPaths)
    $BackupDir = Prepare-PaperclipEncryptedBackupTarget -BackupDir $BackupDir -ExcludedPaths $allExcludedPaths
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
    $BackupDir = Prepare-PaperclipEncryptedBackupTarget -BackupDir $BackupDir -ExcludedPaths $allExcludedPaths
    $basePath = [IO.Path]::GetFullPath($dataPath).TrimEnd([char[]]@('\', '/'))
    $zip = [IO.Compression.ZipFile]::Open($archive, [IO.Compression.ZipArchiveMode]::Create)
    try {
        foreach ($item in $items) {
            $relative = Get-PaperclipRelativeArchivePath -DataDir $dataPath -ItemPath $item.FullName
            if (Test-PaperclipExcludedArchivePath -RelativePath $relative) { continue }
            if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
                throw 'BACKUP_SOURCE_REPARSE_POINT'
            }
            if ($item.PSIsContainer) {
                [void]$zip.CreateEntry($relative + '/')
            } else {
                Assert-PaperclipFileHasSingleLink -Path $item.FullName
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
    $targetAbsolutePath = Assert-PaperclipLocalAbsolutePath -Path $TargetDir -ErrorCode 'RESTORE_TARGET_LOCAL_PATH_REQUIRED'
    $targetPath = Assert-PaperclipNoShortPathAlias -Path $targetAbsolutePath -ErrorCode 'RESTORE_TARGET_SHORT_PATH_UNSUPPORTED'
    $targetPath = Assert-PaperclipLocalPathNoReparse -Path $targetPath -ErrorCode 'RESTORE_TARGET_REPARSE_POINT' -AllowMissingPath
    $rootAbsolutePath = Assert-PaperclipLocalAbsolutePath -Path $Root -ErrorCode 'RESTORE_ROOT_LOCAL_PATH_REQUIRED'
    $rootPath = Assert-PaperclipNoShortPathAlias -Path $rootAbsolutePath -ErrorCode 'RESTORE_ROOT_SHORT_PATH_UNSUPPORTED'
    $rootPath = Assert-PaperclipLocalPathNoReparse -Path $rootPath -ErrorCode 'RESTORE_ROOT_REPARSE_POINT'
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
    $rootVolumeRoot = Get-PaperclipBackupVolumeRoot -BackupDir $rootPath
    Assert-PaperclipBackupTargetAncestors -BackupDir $rootPath -VolumeRoot $rootVolumeRoot -ErrorCode 'RESTORE_ROOT_REPARSE_POINT' -AclErrorCode 'RESTORE_ROOT_PARENT_ACL_UNSAFE'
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
    $ArchivePath = Assert-PaperclipLocalSourcePath -Path $ArchivePath -ErrorCode 'RESTORE_BACKUP_LOCAL_PATH_REQUIRED' -ShortPathErrorCode 'RESTORE_BACKUP_SHORT_PATH_UNSUPPORTED' -AllowMissingPath
    $TargetDir = Assert-PaperclipNoShortPathAlias -Path $TargetDir -ErrorCode 'RESTORE_TARGET_SHORT_PATH_UNSUPPORTED'
    Assert-PaperclipEncryptedVolumePath -Path $TargetDir | Out-Null
    if (-not (Test-Path $ArchivePath)) { throw "BACKUP_MISSING: $ArchivePath" }
    $sidecar = "$ArchivePath.sha256"
    $sidecar = Assert-PaperclipLocalSourcePath -Path $sidecar -ErrorCode 'RESTORE_BACKUP_LOCAL_PATH_REQUIRED' -ShortPathErrorCode 'RESTORE_BACKUP_SHORT_PATH_UNSUPPORTED' -AllowMissingPath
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
    Assert-PaperclipEncryptedVolumePath -Path $TargetDir | Out-Null
    Expand-Archive -LiteralPath $ArchivePath -DestinationPath $TargetDir
    Assert-PaperclipEncryptedVolumePath -Path $TargetDir | Out-Null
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

function Invoke-PaperclipRestorePermissionsStage {
    param([scriptblock]$RepairAction)
    try {
        $repaired = [bool](& $RepairAction)
        return [pscustomobject]@{
            PermissionsRepaired = $repaired
            Status = Get-PaperclipRestoreStageStatus -PermissionsRepaired $repaired
            FailureCode = $null
            ExitCode = $(if ($repaired) { 0 } else { 2 })
        }
    } catch {
        return [pscustomobject]@{
            PermissionsRepaired = $false
            Status = 'RESTORE_EXTRACTED_ONLY_VALIDATION_REQUIRED'
            FailureCode = 'RESTORE_PERMISSION_REPAIR_FAILED'
            ExitCode = 2
        }
    }
}

function Invoke-PaperclipBackupRestartValidation {
    param(
        [scriptblock]$StartAction,
        [scriptblock]$WaitAction,
        [scriptblock]$ReadbackAction
    )
    $startSucceeded = $false
    $waitSucceeded = $false
    $healthSucceeded = $false
    $bootstrapReady = $false
    $failures = @()
    try {
        & $StartAction
        $startSucceeded = $true
    } catch {
        $failures += 'PAPERCLIP_START_FAILED'
    }
    try {
        $waitSucceeded = [bool](& $WaitAction)
        if (-not $waitSucceeded) { $failures += 'PAPERCLIP_HEALTH_WAIT_FAILED' }
    } catch {
        $failures += 'PAPERCLIP_HEALTH_WAIT_FAILED'
    }
    try {
        $health = & $ReadbackAction
        $healthSucceeded = ($null -ne $health -and [bool]$health.Ok)
        $bootstrapReady = ($null -ne $health -and [string]$health.BootstrapStatus -eq 'ready')
        if (-not $healthSucceeded) { $failures += 'PAPERCLIP_HEALTH_READBACK_FAILED' }
        if (-not $bootstrapReady) { $failures += 'PAPERCLIP_BOOTSTRAP_READBACK_FAILED' }
    } catch {
        $failures += 'PAPERCLIP_HEALTH_READBACK_FAILED'
    }
    return [pscustomobject]@{
        StartSucceeded = $startSucceeded
        WaitSucceeded = $waitSucceeded
        HealthSucceeded = $healthSucceeded
        BootstrapReady = $bootstrapReady
        ReadbackAttempted = $true
        Failures = @($failures | Select-Object -Unique)
    }
}

function Repair-PaperclipRestoredPermissions {
    param([string]$DataDir)
    if (-not (Enable-PaperclipDockerCli)) { return $false }
    $dbDir = Join-Path $DataDir 'instances\default\db'
    if (-not (Test-Path $dbDir)) { return $false }
    $repositoryRoot = Get-PaperclipRepositoryRoot
    $image = Get-PaperclipImageReference -RepositoryRoot $repositoryRoot
    $dockerHost = Get-PaperclipLocalDockerHost
    $dockerHostArguments = @(Get-PaperclipDockerHostArguments -DockerHost $dockerHost)
    & docker @dockerHostArguments image inspect $image 2>$null | Out-Null
    if ($LASTEXITCODE -ne 0) { return $false }
    $arguments = Get-PaperclipRestorePermissionsDockerArguments -DataDir $DataDir -Image $image
    & docker @dockerHostArguments @arguments 2>&1 | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'RESTORE_PERMISSION_REPAIR_FAILED' }
    return $true
}
