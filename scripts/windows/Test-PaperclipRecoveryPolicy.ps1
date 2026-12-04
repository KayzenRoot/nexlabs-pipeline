[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
if ($env:OS -ne 'Windows_NT') {
    throw 'WINDOWS_REQUIRED_FOR_SYNTHETIC_ACL_POLICY_TEST'
}

. (Join-Path $PSScriptRoot 'Paperclip.Common.ps1')

$script:PassCount = 0
$script:FailCount = 0
$script:MockBitLockerMode = 'EncryptedOn'
$script:MockBitLockerMountPoint = $null
$script:MockBitLockerCalls = 0
$script:MockPaperclipDriveType = [System.IO.DriveType]::Fixed
$script:PaperclipDriveTypeCalls = 0
$script:ForbiddenCommandCalls = 0
$script:UseSyntheticSafeAcl = $false
$script:UnsafeAclPath = $null
$script:SafeSyntheticAclBytes = $null
$script:ReadOnlyUnprotectedAcl = $null
$dockerEnvironmentNames = @('DOCKER_HOST', 'DOCKER_CONTEXT', 'DOCKER_TLS_VERIFY', 'DOCKER_CERT_PATH')
$originalDockerEnvironment = @{}
foreach ($name in $dockerEnvironmentNames) {
    $originalDockerEnvironment[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
    [Environment]::SetEnvironmentVariable($name, $null, 'Process')
}

function Get-PaperclipDriveType {
    param([string]$DriveRoot)
    $script:PaperclipDriveTypeCalls++
    return $script:MockPaperclipDriveType
}

function Get-BitLockerVolume {
    [CmdletBinding()]
    param([string]$MountPoint)

    $script:MockBitLockerCalls++
    $script:MockBitLockerMountPoint = $MountPoint
    switch ($script:MockBitLockerMode) {
        'EncryptedOn' {
            return [pscustomobject]@{ VolumeStatus = 'FullyEncrypted'; ProtectionStatus = 'On' }
        }
        'EncryptedOff' {
            return [pscustomobject]@{ VolumeStatus = 'FullyEncrypted'; ProtectionStatus = 'Off' }
        }
        'Encrypting' {
            return [pscustomobject]@{ VolumeStatus = 'EncryptionInProgress'; ProtectionStatus = 'On' }
        }
        'Unavailable' { throw 'SYNTHETIC_BITLOCKER_UNAVAILABLE' }
        default { throw 'SYNTHETIC_BITLOCKER_MODE_INVALID' }
    }
}

function docker { $script:ForbiddenCommandCalls++; throw 'FORBIDDEN_DOCKER_CALL' }
function wsl { $script:ForbiddenCommandCalls++; throw 'FORBIDDEN_WSL_CALL' }
function Invoke-WebRequest { $script:ForbiddenCommandCalls++; throw 'FORBIDDEN_NETWORK_CALL' }
function Invoke-RestMethod { $script:ForbiddenCommandCalls++; throw 'FORBIDDEN_NETWORK_CALL' }
function Get-Acl {
    [CmdletBinding()]
    param([string]$Path, [string]$LiteralPath)

    $aclPath = if ($PSBoundParameters.ContainsKey('LiteralPath')) { $LiteralPath } else { $Path }
    if (-not $script:UseSyntheticSafeAcl) {
        return Microsoft.PowerShell.Security\Get-Acl -LiteralPath $aclPath -ErrorAction Stop
    }
    if ($script:UnsafeAclPath -and [string]::Equals([IO.Path]::GetFullPath($aclPath), $script:UnsafeAclPath, [StringComparison]::OrdinalIgnoreCase)) {
        return $script:ReadOnlyUnprotectedAcl
    }
    $acl = New-Object System.Security.AccessControl.DirectorySecurity
    $acl.SetSecurityDescriptorBinaryForm($script:SafeSyntheticAclBytes)
    return $acl
}

function Assert-PolicyCheck {
    param([string]$Name, [bool]$Condition)
    if (-not $Condition) {
        $script:FailCount++
        throw "RECOVERY_POLICY_TEST_FAILED: $Name"
    }
    $script:PassCount++
    Write-Output "PASS $Name"
}

function Assert-PolicyError {
    param([string]$Name, [string]$Expected, [scriptblock]$Action)
    $caught = $false
    try {
        & $Action
    } catch {
        $caught = $true
        if ($_.Exception.Message -ne $Expected) {
            throw "RECOVERY_POLICY_WRONG_ERROR: $Name expected=$Expected actual=$(if ($_.Exception.Message -cmatch '^[A-Z0-9_:-]+$') { $_.Exception.Message } else { 'NON_CANONICAL_ERROR' })"
        }
    }
    Assert-PolicyCheck -Name $Name -Condition $caught
}

function New-PaperclipSyntheticHardLink {
    param([string]$LinkPath, [string]$TargetPath)
    if (-not ('PaperclipSyntheticHardLink' -as [type])) {
        Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;

public static class PaperclipSyntheticHardLink
{
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true, EntryPoint = "CreateHardLinkW")]
    public static extern bool Create(string newFileName, string existingFileName, IntPtr securityAttributes);
}
"@
    }
    return [PaperclipSyntheticHardLink]::Create($LinkPath, $TargetPath, [IntPtr]::Zero)
}

function Test-PaperclipSyntheticTempRootWithinBase {
    param([string]$TempRoot, [string]$TempBase)
    try {
        $rootFull = [IO.Path]::GetFullPath($TempRoot).TrimEnd([char[]]@('\', '/'))
        $baseFull = [IO.Path]::GetFullPath($TempBase).TrimEnd([char[]]@('\', '/'))
        $basePrefix = $baseFull + [IO.Path]::DirectorySeparatorChar
        return $rootFull.StartsWith($basePrefix, [StringComparison]::OrdinalIgnoreCase)
    } catch {
        return $false
    }
}

function Remove-PaperclipSyntheticTempRoot {
    param([string]$TempRoot, [string]$TempBase)
    if (-not (Test-Path -LiteralPath $TempRoot)) { return $true }
    if (-not (Test-PaperclipSyntheticTempRootWithinBase -TempRoot $TempRoot -TempBase $TempBase)) {
        throw 'SYNTHETIC_TEMP_CLEANUP_PATH_INVALID'
    }
    $rootFull = [IO.Path]::GetFullPath($TempRoot)
    Remove-Item -LiteralPath $rootFull -Recurse -Force -ErrorAction Stop
    return -not (Test-Path -LiteralPath $rootFull)
}

$tempBase = if (-not [string]::IsNullOrWhiteSpace($env:RUNNER_TEMP)) {
    $env:RUNNER_TEMP
} else {
    [IO.Path]::GetTempPath()
}
$tempBase = Assert-PaperclipNoShortPathAlias -Path $tempBase -ErrorCode 'TEST_TEMP_SHORT_PATH_UNSUPPORTED'
$tempRoot = Join-Path $tempBase ("nle-paperclip-recovery-policy-" + [guid]::NewGuid().ToString('N'))
$originalOs = $env:OS
$junctionPath = Join-Path $tempRoot 'redirect'

try {
    New-Item -ItemType Directory -Path $tempRoot -ErrorAction Stop | Out-Null
    $volumeRoot = Get-PaperclipBackupVolumeRoot -BackupDir $tempRoot
    $dataDir = Join-Path $tempRoot 'data'
    $secretsDir = Join-Path $tempRoot 'secrets'
    $backupDir = Join-Path $tempRoot 'backups'
    $overlapDir = Join-Path $dataDir 'backups'
    $lockedImage = Get-Content -LiteralPath (Join-Path $PSScriptRoot '..\..\deploy\image-lock.json') -Raw -Encoding UTF8 | ConvertFrom-Json

    $runnerTempFixtureBase = Join-Path $tempRoot 'runner-temp-base'
    $windowsTempFixtureBase = Join-Path $tempRoot 'windows-temp-base'
    $runnerTempFixtureRoot = Join-Path $runnerTempFixtureBase 'cleanup-fixture'
    New-Item -ItemType Directory -Path $runnerTempFixtureRoot -Force -ErrorAction Stop | Out-Null
    $policyTestScript = Get-Content -LiteralPath $PSCommandPath -Raw -Encoding UTF8
    $finallyIndex = $policyTestScript.LastIndexOf('} finally {', [StringComparison]::Ordinal)
    $cleanupBlock = if ($finallyIndex -ge 0) { $policyTestScript.Substring($finallyIndex) } else { '' }
    $runnerTempCleanupPassed = Remove-PaperclipSyntheticTempRoot -TempBase $runnerTempFixtureBase -TempRoot $runnerTempFixtureRoot
    Assert-PolicyCheck 'runner_temp_cleanup_uses_selected_base_when_TEMP_differs' (
        $runnerTempFixtureBase -ne $windowsTempFixtureBase -and
        $runnerTempCleanupPassed -and
        -not (Test-Path -LiteralPath $runnerTempFixtureRoot) -and
        $cleanupBlock.Contains('Remove-PaperclipSyntheticTempRoot -TempRoot $tempRoot -TempBase $tempBase') -and
        -not $cleanupBlock.Contains('[IO.Path]::GetFullPath($env:TEMP)')
    )

    Assert-PolicyCheck 'local_drive_root_resolved' ($volumeRoot -match '^[A-Za-z]:$')
    $localDockerEndpoint = Assert-PaperclipLocalDockerEndpoint -Endpoint 'npipe:////./pipe/docker_engine'
    Assert-PolicyCheck 'local_docker_named_pipe_allowed' ($localDockerEndpoint -eq 'npipe:////./pipe/docker_engine')
    Assert-PolicyError 'multi_digit_short_path_alias_rejected' 'PAPERCLIP_SHORT_PATH_ALIAS_UNSUPPORTED' {
        Assert-PaperclipNoShortPathAlias -Path 'C:\PROGRA~10\NexLabs\Paperclip'
    }
    Assert-PolicyError 'multi_digit_long_short_path_alias_rejected' 'PAPERCLIP_SHORT_PATH_ALIAS_UNSUPPORTED' {
        Assert-PaperclipNoShortPathAlias -Path 'C:\LONGFI~123\NexLabs\Paperclip'
    }
    $mountJson = @([pscustomobject]@{ Type = 'bind'; Source = $dataDir; Destination = '/paperclip' }) | ConvertTo-Json -Compress
    $verifiedMount = Assert-PaperclipDataMountIdentity -MountsJson $mountJson -DataDir $dataDir
    Assert-PolicyCheck 'bind_mount_matches_expected_data_directory' ($verifiedMount.SourceMatchesDataDir)
    $mountPathParts = $dataDir.Substring(0, 1).ToLowerInvariant(), $dataDir.Substring(3).Replace('\', '/')
    $desktopMountSource = '/run/desktop/mnt/host/' + $mountPathParts[0] + '/' + $mountPathParts[1]
    $desktopMountJson = @([pscustomobject]@{ Type = 'bind'; Source = $desktopMountSource; Destination = '/paperclip' }) | ConvertTo-Json -Compress
    $verifiedDesktopMount = Assert-PaperclipDataMountIdentity -MountsJson $desktopMountJson -DataDir $dataDir
    Assert-PolicyCheck 'docker_desktop_wsl_bind_mount_matches_expected_data_directory' ($verifiedDesktopMount.SourceMatchesDataDir)
    $wrongMountJson = @([pscustomobject]@{ Type = 'bind'; Source = (Join-Path $tempRoot 'other-data'); Destination = '/paperclip' }) | ConvertTo-Json -Compress
    Assert-PolicyError 'mismatched_data_bind_mount_rejected' 'PAPERCLIP_DATA_MOUNT_MISMATCH' {
        Assert-PaperclipDataMountIdentity -MountsJson $wrongMountJson -DataDir $dataDir
    }
    $wrongCaseMountJson = @([pscustomobject]@{ Type = 'bind'; Source = $dataDir; Destination = '/PAPERCLIP' }) | ConvertTo-Json -Compress
    Assert-PolicyError 'case_variant_data_mount_destination_rejected' 'PAPERCLIP_DATA_MOUNT_MISMATCH' {
        Assert-PaperclipDataMountIdentity -MountsJson $wrongCaseMountJson -DataDir $dataDir
    }
    $wrongTypeMountJson = @([pscustomobject]@{ Type = 'volume'; Source = 'synthetic-volume'; Destination = '/paperclip' }) | ConvertTo-Json -Compress
    Assert-PolicyError 'non_bind_data_mount_rejected' 'PAPERCLIP_DATA_MOUNT_MISMATCH' {
        Assert-PaperclipDataMountIdentity -MountsJson $wrongTypeMountJson -DataDir $dataDir
    }
    $unknownMountJson = @([pscustomobject]@{ Type = 'bind'; Source = '/var/lib/docker/volumes/synthetic'; Destination = '/paperclip' }) | ConvertTo-Json -Compress
    Assert-PolicyError 'unmapped_data_mount_source_rejected' 'PAPERCLIP_DATA_MOUNT_MISMATCH' {
        Assert-PaperclipDataMountIdentity -MountsJson $unknownMountJson -DataDir $dataDir
    }
    Assert-PolicyError 'remote_docker_endpoint_rejected' 'DOCKER_ENDPOINT_NOT_LOCAL_NAMED_PIPE' {
        Assert-PaperclipLocalDockerEndpoint -Endpoint 'tcp://synthetic.invalid:2376'
    }
    $env:DOCKER_HOST = 'tcp://synthetic.invalid:2376'
    Assert-PolicyError 'docker_host_override_rejected_before_cli' 'DOCKER_ENVIRONMENT_OVERRIDE_FORBIDDEN: DOCKER_HOST' {
        Get-PaperclipLocalDockerHost
    }
    $env:DOCKER_HOST = $null
    $env:DOCKER_CONTEXT = 'synthetic-remote-context'
    Assert-PolicyError 'docker_context_override_rejected_before_cli' 'DOCKER_ENVIRONMENT_OVERRIDE_FORBIDDEN: DOCKER_CONTEXT' {
        Get-PaperclipLocalDockerHost
    }
    $env:DOCKER_CONTEXT = $null
    $env:DOCKER_TLS_VERIFY = '1'
    Assert-PolicyError 'docker_tls_override_rejected_before_cli' 'DOCKER_ENVIRONMENT_OVERRIDE_FORBIDDEN: DOCKER_TLS_VERIFY' {
        Get-PaperclipLocalDockerHost
    }
    $env:DOCKER_TLS_VERIFY = $null
    $env:DOCKER_CERT_PATH = 'C:\synthetic\docker-certs'
    Assert-PolicyError 'docker_certificate_override_rejected_before_cli' 'DOCKER_ENVIRONMENT_OVERRIDE_FORBIDDEN: DOCKER_CERT_PATH' {
        Get-PaperclipLocalDockerHost
    }
    $env:DOCKER_CERT_PATH = $null
    $dockerHostArguments = @(Get-PaperclipDockerHostArguments -DockerHost $localDockerEndpoint)
    Assert-PolicyCheck 'docker_commands_receive_explicit_local_host' ($dockerHostArguments.Count -eq 2 -and $dockerHostArguments[0] -eq '--host' -and $dockerHostArguments[1] -eq $localDockerEndpoint)
    Assert-PolicyError 'backup_short_path_alias_rejected' 'BACKUP_TARGET_SHORT_PATH_UNSUPPORTED' {
        Assert-PaperclipNoShortPathAlias -Path 'C:\PROGRA~1\NexLabs\Paperclip' -ErrorCode 'BACKUP_TARGET_SHORT_PATH_UNSUPPORTED'
    }
    Assert-PolicyError 'secret_recovery_confirmation_required' 'SECRET_RECOVERY_CONFIRMATION_REQUIRED' {
        Assert-PaperclipSecretRecoveryConfirmed -Confirmed $false
    }
    Assert-PolicyCheck 'separate_secret_recovery_can_be_confirmed' (Assert-PaperclipSecretRecoveryConfirmed -Confirmed $true)
    $everyoneSid = [Security.Principal.SecurityIdentifier]::new('S-1-1-0')
    $allow = [Security.AccessControl.AccessControlType]::Allow
    $modifyRule = [Security.AccessControl.FileSystemAccessRule]::new($everyoneSid, [Security.AccessControl.FileSystemRights]::Modify, $allow)
    $readRule = [Security.AccessControl.FileSystemAccessRule]::new($everyoneSid, [Security.AccessControl.FileSystemRights]::ReadAndExecute, $allow)
    $unsafeAcl = [Security.AccessControl.DirectorySecurity]::new()
    [void]$unsafeAcl.AddAccessRule($modifyRule)
    $readOnlyAcl = [Security.AccessControl.DirectorySecurity]::new()
    $readOnlyAcl.SetOwner([Security.Principal.WindowsIdentity]::GetCurrent().User)
    [void]$readOnlyAcl.AddAccessRule($readRule)
    Assert-PolicyCheck 'untrusted_write_acl_rejected' (Test-PaperclipAclAllowsUntrustedWrite -Acl $unsafeAcl)
    Assert-PolicyCheck 'untrusted_read_only_acl_allowed' (-not (Test-PaperclipAclAllowsUntrustedWrite -Acl $readOnlyAcl))
    Assert-PolicyError 'unc_backup_destination_rejected' 'BACKUP_TARGET_LOCAL_DRIVE_REQUIRED' {
        Get-PaperclipBackupVolumeRoot -BackupDir '\\synthetic.invalid\share\backups'
    }
    Assert-PolicyError 'relative_backup_data_root_rejected_before_normalization' 'BACKUP_DATA_LOCAL_PATH_REQUIRED' {
        Assert-PaperclipLocalAbsolutePath -Path 'relative-data-root' -ErrorCode 'BACKUP_DATA_LOCAL_PATH_REQUIRED'
    }
    Assert-PolicyError 'drive_relative_backup_data_root_rejected_before_normalization' 'BACKUP_DATA_LOCAL_PATH_REQUIRED' {
        Assert-PaperclipLocalAbsolutePath -Path 'C:relative-data-root' -ErrorCode 'BACKUP_DATA_LOCAL_PATH_REQUIRED'
    }
    $script:MockPaperclipDriveType = [System.IO.DriveType]::Network
    try {
        Assert-PolicyError 'mapped_network_drive_rejected_before_file_probe' 'BACKUP_DATA_LOCAL_PATH_REQUIRED' {
            Assert-PaperclipLocalAbsolutePath -Path 'Z:\synthetic\backup.zip' -ErrorCode 'BACKUP_DATA_LOCAL_PATH_REQUIRED'
        }
    } finally {
        $script:MockPaperclipDriveType = [System.IO.DriveType]::Fixed
    }
    Assert-PolicyError 'relative_backup_destination_rejected_before_normalization' 'BACKUP_TARGET_LOCAL_DRIVE_REQUIRED' {
        Prepare-PaperclipEncryptedBackupTarget -BackupDir 'backups' -ExcludedPaths @()
    }
    Assert-PolicyError 'drive_relative_backup_destination_rejected_before_normalization' 'BACKUP_TARGET_LOCAL_DRIVE_REQUIRED' {
        Prepare-PaperclipEncryptedBackupTarget -BackupDir 'C:relative-backups' -ExcludedPaths @()
    }
    Assert-PolicyError 'volume_root_destination_rejected' 'BACKUP_TARGET_CANNOT_BE_VOLUME_ROOT' {
        Prepare-PaperclipEncryptedBackupTarget -BackupDir ($volumeRoot + '\') -ExcludedPaths @()
    }
    if (-not [string]::IsNullOrWhiteSpace($env:SystemRoot)) {
        Assert-PolicyError 'windows_system_destination_rejected' 'BACKUP_TARGET_PROTECTED_LOCATION' {
            Prepare-PaperclipEncryptedBackupTarget -BackupDir (Join-Path $env:SystemRoot 'backups') -ExcludedPaths @()
        }
    }
    Assert-PolicyError 'live_data_overlap_rejected' 'BACKUP_TARGET_OVERLAPS_LIVE_DATA' {
        Prepare-PaperclipEncryptedBackupTarget -BackupDir $overlapDir -ExcludedPaths @($dataDir, $secretsDir)
    }

    $script:MockBitLockerMode = 'EncryptedOn'
    $unsafeExisting = Join-Path $tempRoot 'inherited-acl'
    New-Item -ItemType Directory -Path $unsafeExisting -ErrorAction Stop | Out-Null
    $unsafeAclBefore = (Microsoft.PowerShell.Security\Get-Acl -LiteralPath $unsafeExisting).Sddl
    $script:UnsafeAclPath = [IO.Path]::GetFullPath($unsafeExisting)
    $script:ReadOnlyUnprotectedAcl = $readOnlyAcl
    $safeSyntheticAcl = [Security.AccessControl.DirectorySecurity]::new()
    $testOwnerSid = [Security.Principal.WindowsIdentity]::GetCurrent().User
    $safeSyntheticAcl.SetOwner($testOwnerSid)
    $ownerFullControl = [Security.AccessControl.FileSystemAccessRule]::new($testOwnerSid, [Security.AccessControl.FileSystemRights]::FullControl, $allow)
    [void]$safeSyntheticAcl.AddAccessRule($ownerFullControl)
    $safeSyntheticAcl.SetAccessRuleProtection($true, $false)
    $script:SafeSyntheticAclBytes = $safeSyntheticAcl.GetSecurityDescriptorBinaryForm()
    $script:UseSyntheticSafeAcl = $true
    $foreignOwnerAcl = [Security.AccessControl.DirectorySecurity]::new()
    $foreignOwnerSid = [Security.Principal.SecurityIdentifier]::new('S-1-5-21-12345-12345-12345-1001')
    $foreignOwnerAcl.SetOwner($foreignOwnerSid)
    [void]$foreignOwnerAcl.AddAccessRule($ownerFullControl)
    $foreignOwnerAcl.SetAccessRuleProtection($true, $false)
    $script:ReadOnlyUnprotectedAcl = $foreignOwnerAcl
    Assert-PolicyCheck 'untrusted_acl_owner_rejected' (Test-PaperclipAclAllowsUntrustedWrite -Acl $foreignOwnerAcl)
    Assert-PolicyCheck 'backup_target_owner_must_match_current_user' (-not (Test-PaperclipBackupTargetOwnerOnlyAcl -Path $unsafeExisting))
    $script:ReadOnlyUnprotectedAcl = $readOnlyAcl
    $prepared = Prepare-PaperclipEncryptedBackupTarget -BackupDir $backupDir -ExcludedPaths @($dataDir, $secretsDir)
    Assert-PolicyCheck 'encrypted_target_prepared_in_synthetic_temp' ($prepared -eq [IO.Path]::GetFullPath($backupDir))
    Assert-PolicyCheck 'bitlocker_checked_using_only_volume_root' ($script:MockBitLockerMountPoint -eq $volumeRoot)
    Assert-PolicyCheck 'new_backup_target_acl_owner_only' (Test-PaperclipBackupTargetOwnerOnlyAcl -Path $backupDir)

    $archiveDataDir = Join-Path $tempRoot 'archive-data'
    $excludedTmpDir = Join-Path $archiveDataDir '.codex\tmp'
    $retainedTmpExtraDir = Join-Path $archiveDataDir '.codex\tmp-extra'
    New-Item -ItemType Directory -Path $excludedTmpDir -Force -ErrorAction Stop | Out-Null
    New-Item -ItemType Directory -Path $retainedTmpExtraDir -Force -ErrorAction Stop | Out-Null
    [IO.File]::WriteAllText((Join-Path $excludedTmpDir 'excluded.txt'), 'synthetic excluded')
    [IO.File]::WriteAllText((Join-Path $retainedTmpExtraDir 'retained.txt'), 'synthetic retained')
    New-Item -ItemType Directory -Path $secretsDir -Force -ErrorAction Stop | Out-Null
    $secretFixture = Join-Path $secretsDir 'paperclip.env'
    [IO.File]::WriteAllText($secretFixture, 'SYNTHETIC_FIXTURE_ONLY=never-archive')
    $archiveResult = New-PaperclipBackupArchive -DataDir $archiveDataDir -BackupDir (Join-Path $tempRoot 'archive-output') -ExcludedPaths @($secretsDir)
    $archiveReader = [IO.Compression.ZipFile]::OpenRead($archiveResult.ArchivePath)
    try {
        $archiveEntries = @($archiveReader.Entries | ForEach-Object { [string]$_.FullName })
    } finally {
        $archiveReader.Dispose()
    }
    Assert-PolicyCheck 'archive_excludes_only_codex_tmp_subtree' (-not ($archiveEntries | Where-Object { $_ -match '^\.codex/tmp(?:/|$)' }))
    Assert-PolicyCheck 'archive_retains_codex_tmp_extra' ($archiveEntries -contains '.codex/tmp-extra/retained.txt')
    Assert-PolicyCheck 'archive_does_not_include_paperclip_env' (-not ($archiveEntries | Where-Object { $_ -match '(^|/)paperclip\.env$' }))
    Assert-PolicyCheck 'synthetic_single_link_file_count_is_one' ((Get-PaperclipFileLinkCount -Path $secretFixture) -eq 1)
    Assert-PolicyError 'unavailable_file_link_metadata_fails_closed' 'BACKUP_SOURCE_LINK_COUNT_UNAVAILABLE' {
        Assert-PaperclipFileHasSingleLink -Path (Join-Path $tempRoot 'missing-link-metadata')
    }
    $hardLinkFixture = Join-Path $archiveDataDir 'synthetic-secret-link.bin'
    if (-not (New-PaperclipSyntheticHardLink -LinkPath $hardLinkFixture -TargetPath $secretFixture)) {
        throw 'SYNTHETIC_HARDLINK_FIXTURE_UNAVAILABLE'
    }
    $hardLinkOutput = Join-Path $tempRoot 'hardlink-output'
    Assert-PolicyError 'hardlinked_secret_fixture_rejected_before_archive_creation' 'BACKUP_SOURCE_HARDLINK_UNSUPPORTED' {
        New-PaperclipBackupArchive -DataDir $archiveDataDir -BackupDir $hardLinkOutput -ExcludedPaths @($secretsDir)
    }
    Assert-PolicyCheck 'hardlink_rejection_creates_no_archive_target' (-not (Test-Path -LiteralPath $hardLinkOutput))
    $onlyExcludedDataDir = Join-Path $tempRoot 'only-excluded-data'
    $onlyExcludedTmpDir = Join-Path $onlyExcludedDataDir '.codex\tmp'
    New-Item -ItemType Directory -Path $onlyExcludedTmpDir -Force -ErrorAction Stop | Out-Null
    [IO.File]::WriteAllText((Join-Path $onlyExcludedTmpDir 'only.txt'), 'synthetic excluded only')
    $noEligibleArchiveTarget = Join-Path $tempRoot 'no-eligible-archive-output'
    Assert-PolicyError 'archive_without_eligible_files_fails_closed' 'BACKUP_ARCHIVE_NO_DATA_FILES' {
        New-PaperclipBackupArchive -DataDir $onlyExcludedDataDir -BackupDir $noEligibleArchiveTarget -ExcludedPaths @($secretsDir)
    }
    Assert-PolicyCheck 'empty_archive_failure_creates_no_target' (-not (Test-Path -LiteralPath $noEligibleArchiveTarget))

    Assert-PolicyError 'existing_inherited_acl_rejected_without_reset' 'BACKUP_TARGET_ACL_NOT_PRIVATE' {
        Prepare-PaperclipEncryptedBackupTarget -BackupDir $unsafeExisting -ExcludedPaths @()
    }
    $unsafeAclAfter = (Microsoft.PowerShell.Security\Get-Acl -LiteralPath $unsafeExisting).Sddl
    Assert-PolicyCheck 'unsafe_existing_acl_left_unchanged' ($unsafeAclAfter -eq $unsafeAclBefore)

    $notEncryptedDir = Join-Path $tempRoot 'not-encrypted'
    $script:MockBitLockerMode = 'EncryptedOff'
    Assert-PolicyError 'protection_off_rejected' 'BACKUP_TARGET_ENCRYPTION_REQUIRED' {
        Prepare-PaperclipEncryptedBackupTarget -BackupDir $notEncryptedDir -ExcludedPaths @()
    }
    Assert-PolicyCheck 'protection_failure_created_no_target' (-not (Test-Path -LiteralPath $notEncryptedDir))

    $encryptingDir = Join-Path $tempRoot 'encrypting'
    $script:MockBitLockerMode = 'Encrypting'
    Assert-PolicyError 'partial_encryption_rejected' 'BACKUP_TARGET_ENCRYPTION_REQUIRED' {
        Prepare-PaperclipEncryptedBackupTarget -BackupDir $encryptingDir -ExcludedPaths @()
    }
    Assert-PolicyCheck 'partial_encryption_created_no_target' (-not (Test-Path -LiteralPath $encryptingDir))

    $unavailableDir = Join-Path $tempRoot 'unavailable'
    $script:MockBitLockerMode = 'Unavailable'
    Assert-PolicyError 'bitlocker_unavailable_rejected' 'BACKUP_ENCRYPTION_STATUS_UNAVAILABLE' {
        Prepare-PaperclipEncryptedBackupTarget -BackupDir $unavailableDir -ExcludedPaths @()
    }
    Assert-PolicyCheck 'bitlocker_unavailable_created_no_target' (-not (Test-Path -LiteralPath $unavailableDir))

    $anchor = Join-Path $tempRoot 'junction-target'
    New-Item -ItemType Directory -Path $anchor -ErrorAction Stop | Out-Null
    New-Item -ItemType Junction -Path $junctionPath -Target $anchor -ErrorAction Stop | Out-Null
    Assert-PolicyError 'reparse_ancestor_rejected' 'BACKUP_TARGET_REPARSE_POINT' {
        Assert-PaperclipBackupTargetAncestors -BackupDir (Join-Path $junctionPath 'backups') -VolumeRoot $volumeRoot
    }
    Assert-PolicyError 'restore_archive_reparse_ancestor_rejected_before_file_probe' 'RESTORE_BACKUP_LOCAL_PATH_REQUIRED' {
        Expand-PaperclipBackupArchive -ArchivePath (Join-Path $junctionPath 'synthetic.zip') -TargetDir (Join-Path $tempRoot 'restore-test-reparse')
    }
    $sourceTree = Join-Path $tempRoot 'source-tree'
    New-Item -ItemType Directory -Path $sourceTree -ErrorAction Stop | Out-Null
    $sourceTreeJunction = Join-Path $sourceTree 'redirect'
    New-Item -ItemType Junction -Path $sourceTreeJunction -Target $anchor -ErrorAction Stop | Out-Null
    Assert-PolicyError 'backup_source_tree_reparse_rejected_without_recursion' 'BACKUP_SOURCE_REPARSE_POINT' {
        Get-PaperclipBackupSourceItems -DataDir $sourceTree
    }

    $commonScript = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'Paperclip.Common.ps1') -Raw -Encoding UTF8
    $rootFunctionStart = $commonScript.IndexOf('function Get-PaperclipRoot', [StringComparison]::Ordinal)
    $rootFunctionEnd = $commonScript.IndexOf('function Get-PaperclipPaths', $rootFunctionStart, [StringComparison]::Ordinal)
    $rootFunction = $commonScript.Substring($rootFunctionStart, $rootFunctionEnd - $rootFunctionStart)
    Assert-PolicyCheck 'default_root_uses_drive_metadata_without_probing_d' ($rootFunction.Contains("Get-PaperclipDriveType -DriveRoot 'D:\'") -and -not $rootFunction.Contains("Test-Path 'D:\'"))
    Assert-PolicyCheck 'offline_drive_type_provider_is_synthetic' ($script:PaperclipDriveTypeCalls -gt 0 -and $policyTestScript.Contains('$script:MockPaperclipDriveType'))
    $backupScriptPath = Join-Path $PSScriptRoot 'Backup-Paperclip.ps1'
    $backupScript = Get-Content -LiteralPath $backupScriptPath -Raw -Encoding UTF8
    $prepareIndex = $backupScript.IndexOf('Prepare-PaperclipEncryptedBackupTarget', [StringComparison]::Ordinal)
    $stopIndex = $backupScript.IndexOf("@('stop')", [StringComparison]::Ordinal)
    Assert-PolicyCheck 'backup_target_preflight_precedes_service_stop' ($prepareIndex -ge 0 -and $stopIndex -gt $prepareIndex)
    Assert-PolicyCheck 'backup_skip_stop_option_removed' ($backupScript -notmatch 'SkipServiceStop')
    Assert-PolicyCheck 'backup_requires_post_start_health_and_readback' ($backupScript.Contains('Wait-PaperclipHealth') -and $backupScript.Contains('BootstrapStatus'))
    Assert-PolicyCheck 'backup_requires_initial_health' ($backupScript.Contains('PAPERCLIP_NOT_HEALTHY_BEFORE_BACKUP') -and $backupScript.IndexOf('Get-PaperclipHealth', [StringComparison]::Ordinal) -lt $stopIndex)
    Assert-PolicyCheck 'backup_attempts_start_after_any_stop_attempt' ($backupScript.Contains('$stopAttempted = $true') -and $backupScript.Contains('if ($stopAttempted)'))
    $secretConfirmationIndex = $backupScript.IndexOf('Assert-PaperclipSecretRecoveryConfirmed', [StringComparison]::Ordinal)
    Assert-PolicyCheck 'secret_recovery_confirmation_precedes_path_and_runtime_access' ($secretConfirmationIndex -ge 0 -and $secretConfirmationIndex -lt $backupScript.IndexOf('Get-PaperclipRepositoryRoot', [StringComparison]::Ordinal) -and $secretConfirmationIndex -lt $backupScript.IndexOf('Get-PaperclipLocalDockerHost', [StringComparison]::Ordinal))
    $rootValidationIndex = $backupScript.IndexOf('Assert-PaperclipLocalAbsolutePath -Path $Root', [StringComparison]::Ordinal)
    $dataPathResolutionIndex = $backupScript.IndexOf('Get-PaperclipPaths -Root $Root', [StringComparison]::Ordinal)
    $dataPathValidationIndex = $backupScript.IndexOf('Assert-PaperclipLocalSourcePath -Path $paths.Data', [StringComparison]::Ordinal)
    $localEnvironmentIndex = $backupScript.IndexOf('Set-PaperclipLocalEnvironment', [StringComparison]::Ordinal)
    Assert-PolicyCheck 'backup_root_input_validated_before_path_resolution' ($rootValidationIndex -ge 0 -and $dataPathResolutionIndex -gt $rootValidationIndex)
    $identityIndex = $backupScript.IndexOf('Assert-PaperclipContainerIdentity', [StringComparison]::Ordinal)
    Assert-PolicyCheck 'backup_data_path_validated_before_runtime_and_stop' ($dataPathValidationIndex -ge 0 -and $stopIndex -gt $dataPathValidationIndex)
    Assert-PolicyCheck 'compose_data_environment_precedes_container_lookup' ($identityIndex -gt $localEnvironmentIndex -and $localEnvironmentIndex -gt $dataPathValidationIndex)
    Assert-PolicyCheck 'container_identity_and_data_bind_checked_before_service_stop' ($identityIndex -lt $stopIndex -and $backupScript.Contains('-DataDir $dataDir'))
    Assert-PolicyCheck 'backup_identity_helper_checks_live_mount_metadata' ($commonScript.Contains('if (-not [string]::IsNullOrWhiteSpace($DataDir))') -and $commonScript.Contains('inspect $id --format ''{{json .Mounts}}''') -and $commonScript.Contains('Assert-PaperclipDataMountIdentity'))
    Assert-PolicyCheck 'failed_start_still_runs_wait_and_readback' ($backupScript.Contains('Invoke-PaperclipBackupRestartValidation') -and $backupScript.Contains('ReadbackAction'))

    $restoreScript = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'Restore-Paperclip.ps1') -Raw -Encoding UTF8
    Assert-PolicyCheck 'restore_never_claims_complete_recovery' ($restoreScript -notmatch 'RESTORE_OK')
    Assert-PolicyCheck 'restore_reports_extraction_only_on_helper_failure' ($restoreScript.Contains('Invoke-PaperclipRestorePermissionsStage') -and $commonScript.Contains('RESTORE_EXTRACTED_ONLY_VALIDATION_REQUIRED'))
    Assert-PolicyCheck 'restore_reports_staged_validation_pending' ($restoreScript.Contains('$stage.Status') -and $commonScript.Contains('RESTORE_STAGED_VALIDATION_PENDING'))
    Assert-PolicyCheck 'restore_permission_failure_exits_nonzero' ($restoreScript.Contains('exit $stage.ExitCode') -and $commonScript.Contains('FailureCode = ''RESTORE_PERMISSION_REPAIR_FAILED'''))
    Assert-PolicyCheck 'restore_encryption_preflight_precedes_extraction' ($restoreScript.IndexOf('Assert-PaperclipEncryptedVolumePath', [StringComparison]::Ordinal) -lt $restoreScript.IndexOf('Expand-PaperclipBackupArchive', [StringComparison]::Ordinal))
    $restoreTargetValidationIndex = $restoreScript.IndexOf('Assert-PaperclipLocalAbsolutePath -Path $TargetDataDir', [StringComparison]::Ordinal)
    $restoreTargetNormalizationIndex = $restoreScript.IndexOf('Assert-PaperclipNoShortPathAlias -Path $TargetDataDir', [StringComparison]::Ordinal)
    Assert-PolicyCheck 'restore_target_input_validated_before_normalization' ($restoreTargetValidationIndex -ge 0 -and $restoreTargetNormalizationIndex -gt $restoreTargetValidationIndex)
    $restoreBackupValidationIndex = $restoreScript.IndexOf('Assert-PaperclipLocalSourcePath -Path $BackupPath', [StringComparison]::Ordinal)
    $restorePathResolutionIndex = $restoreScript.IndexOf('Get-PaperclipPaths -Root $Root', [StringComparison]::Ordinal)
    Assert-PolicyCheck 'restore_archive_local_and_short_path_guards_precede_root_resolution' ($restoreBackupValidationIndex -ge 0 -and $restorePathResolutionIndex -gt $restoreBackupValidationIndex -and $restoreScript.Contains("-ShortPathErrorCode 'RESTORE_BACKUP_SHORT_PATH_UNSUPPORTED'"))

    $runtimeDockerLines = @($commonScript -split "`r?`n" | Where-Object { $_ -match '& docker ' -and $_ -notmatch 'docker context (show|inspect)' })
    Assert-PolicyCheck 'every_runtime_docker_call_is_pinned_to_explicit_host' ($runtimeDockerLines.Count -ge 6 -and @($runtimeDockerLines | Where-Object { $_ -notmatch '@dockerHostArguments' }).Count -eq 0)
    $archiveFunctionStart = $commonScript.IndexOf('function New-PaperclipBackupArchive', [StringComparison]::Ordinal)
    $archiveFunctionEnd = $commonScript.IndexOf('function Assert-PaperclipIsolatedRestoreTarget', $archiveFunctionStart, [StringComparison]::Ordinal)
    $archiveFunction = $commonScript.Substring($archiveFunctionStart, $archiveFunctionEnd - $archiveFunctionStart)
    Assert-PolicyCheck 'archive_target_revalidated_before_zip_creation' ($archiveFunction.LastIndexOf('Prepare-PaperclipEncryptedBackupTarget', [StringComparison]::Ordinal) -lt $archiveFunction.IndexOf('[IO.Compression.ZipFile]::Open', [StringComparison]::Ordinal))
    $expandFunctionStart = $commonScript.IndexOf('function Expand-PaperclipBackupArchive', [StringComparison]::Ordinal)
    $expandFunctionEnd = $commonScript.IndexOf('function Get-PaperclipRestorePermissionsDockerArguments', $expandFunctionStart, [StringComparison]::Ordinal)
    $expandFunction = $commonScript.Substring($expandFunctionStart, $expandFunctionEnd - $expandFunctionStart)
    $expandArchiveSourceValidationIndex = $expandFunction.IndexOf('Assert-PaperclipLocalSourcePath -Path $ArchivePath', [StringComparison]::Ordinal)
    $expandArchiveReadIndex = $expandFunction.IndexOf('Test-Path $ArchivePath', [StringComparison]::Ordinal)
    Assert-PolicyCheck 'restore_helper_rejects_nonlocal_archive_before_read' ($expandArchiveSourceValidationIndex -ge 0 -and $expandArchiveReadIndex -gt $expandArchiveSourceValidationIndex)
    $expandSidecarValidationIndex = $expandFunction.IndexOf('Assert-PaperclipLocalSourcePath -Path $sidecar', [StringComparison]::Ordinal)
    $expandSidecarReadIndex = $expandFunction.IndexOf('Get-Content -LiteralPath $sidecar', [StringComparison]::Ordinal)
    Assert-PolicyCheck 'restore_helper_rejects_nonlocal_sidecar_before_read' ($expandSidecarValidationIndex -ge 0 -and $expandSidecarReadIndex -gt $expandSidecarValidationIndex)
    $backupSourceEnumeratorIndex = $archiveFunction.IndexOf('Get-PaperclipBackupSourceItems -DataDir', [StringComparison]::Ordinal)
    Assert-PolicyCheck 'backup_enumeration_does_not_recurse_through_reparse_points' ($backupSourceEnumeratorIndex -ge 0 -and -not $archiveFunction.Contains('Get-ChildItem -LiteralPath $dataPath -Force -Recurse'))
    Assert-PolicyCheck 'restore_target_revalidated_after_extraction' ($expandFunction.LastIndexOf('Assert-PaperclipEncryptedVolumePath', [StringComparison]::Ordinal) -gt $expandFunction.IndexOf('Expand-Archive', [StringComparison]::Ordinal))

    $restoreTarget = Join-Path $tempRoot 'restore-test-candidate'
    $script:MockBitLockerMode = 'EncryptedOn'
    Assert-PolicyError 'unc_restore_archive_rejected_before_read' 'RESTORE_BACKUP_LOCAL_PATH_REQUIRED' {
        Expand-PaperclipBackupArchive -ArchivePath '\\synthetic-host\share\backup.zip' -TargetDir $restoreTarget
    }
    Assert-PolicyError 'relative_restore_archive_rejected_before_normalization' 'RESTORE_BACKUP_LOCAL_PATH_REQUIRED' {
        Expand-PaperclipBackupArchive -ArchivePath 'relative\backup.zip' -TargetDir $restoreTarget
    }
    Assert-PolicyError 'drive_relative_restore_archive_rejected_before_normalization' 'RESTORE_BACKUP_LOCAL_PATH_REQUIRED' {
        Expand-PaperclipBackupArchive -ArchivePath 'C:backup.zip' -TargetDir $restoreTarget
    }
    Assert-PolicyError 'relative_restore_target_rejected_before_normalization' 'RESTORE_TARGET_LOCAL_PATH_REQUIRED' {
        Assert-PaperclipIsolatedRestoreTarget -Root $dataDir -TargetDir 'relative\restore-test-candidate'
    }
    Assert-PolicyError 'drive_relative_restore_target_rejected_before_normalization' 'RESTORE_TARGET_LOCAL_PATH_REQUIRED' {
        Assert-PaperclipIsolatedRestoreTarget -Root $dataDir -TargetDir 'C:restore-test-candidate'
    }
    $restoreVolumeRoot = Assert-PaperclipEncryptedVolumePath -Path $restoreTarget
    Assert-PolicyCheck 'restore_target_requires_encrypted_volume' ($restoreVolumeRoot -eq $volumeRoot)
    $unencryptedRestoreTarget = Join-Path $tempRoot 'restore-test-unencrypted'
    $script:MockBitLockerMode = 'EncryptedOff'
    Assert-PolicyError 'restore_target_rejects_unprotected_volume' 'RESTORE_TARGET_ENCRYPTION_REQUIRED' {
        Assert-PaperclipEncryptedVolumePath -Path $unencryptedRestoreTarget
    }
    Assert-PolicyCheck 'restore_encryption_failure_created_no_target' (-not (Test-Path -LiteralPath $unencryptedRestoreTarget))
    $script:MockBitLockerMode = 'EncryptedOn'
    if (-not [string]::IsNullOrWhiteSpace($env:SystemRoot)) {
        Assert-PolicyError 'restore_system_directory_rejected' 'RESTORE_TARGET_PROTECTED_LOCATION' {
            Assert-PaperclipEncryptedVolumePath -Path (Join-Path $env:SystemRoot 'restore-test-candidate')
        }
    }
    Assert-PolicyError 'restore_reparse_ancestor_rejected' 'RESTORE_TARGET_REPARSE_POINT' {
        Assert-PaperclipEncryptedVolumePath -Path (Join-Path $junctionPath 'restore-test-candidate')
    }
    $restoreArgs = @(Get-PaperclipRestorePermissionsDockerArguments -DataDir $restoreTarget -Image ([string]$lockedImage.paperclip.image))
    $volumeIndexes = @()
    for ($index = 0; $index -lt $restoreArgs.Count; $index++) {
        if ($restoreArgs[$index] -eq '--volume') { $volumeIndexes += $index }
    }
    $expectedMount = [IO.Path]::GetFullPath($restoreTarget).Replace('\', '/') + ':/paperclip'
    $safeFlags = @(
        '--rm', '--pull=never', '--network', 'none', '--read-only',
        '--cap-drop=ALL', '--cap-add=CHOWN', '--cap-add=FOWNER',
        '--cap-add=DAC_OVERRIDE', '--security-opt', 'no-new-privileges',
        '--cpus=1', '--memory=512m', '--memory-swap=512m', '--pids-limit=64'
    )
    $flagsPresent = $true
    foreach ($flag in $safeFlags) {
        if ($restoreArgs -notcontains $flag) { $flagsPresent = $false }
    }
    Assert-PolicyCheck 'restore_helper_uses_locked_digest_image' ($restoreArgs -contains [string]$lockedImage.paperclip.image)
    Assert-PolicyCheck 'restore_helper_uses_offline_isolated_bounded_flags' $flagsPresent
    Assert-PolicyCheck 'restore_helper_mounts_only_candidate_target' ($volumeIndexes.Count -eq 1 -and $restoreArgs[$volumeIndexes[0] + 1] -eq $expectedMount)
    Assert-PolicyCheck 'restore_helper_has_no_privileged_or_published_ports' ($restoreArgs -notcontains '--privileged' -and $restoreArgs -notcontains '-p' -and $restoreArgs -notcontains '--publish')
    Assert-PolicyError 'unpinned_restore_helper_image_rejected' 'RESTORE_HELPER_IMAGE_OR_TARGET_INVALID' {
        Get-PaperclipRestorePermissionsDockerArguments -DataDir $restoreTarget -Image 'paperclip:test'
    }
    $script:waitCalls = 0
    $script:readbackCalls = 0
    $restartAfterStartFailure = Invoke-PaperclipBackupRestartValidation -StartAction { throw 'synthetic start failure' } -WaitAction { $script:waitCalls++; $true } -ReadbackAction {
        $script:readbackCalls++
        [pscustomobject]@{ Ok = $true; BootstrapStatus = 'ready' }
    }
    Assert-PolicyCheck 'restart_wait_runs_even_when_start_throws' ($restartAfterStartFailure.StartSucceeded -eq $false -and $restartAfterStartFailure.WaitSucceeded -and $script:waitCalls -eq 1)
    Assert-PolicyCheck 'restart_health_and_bootstrap_readback_run_after_start_throw' ($restartAfterStartFailure.HealthSucceeded -and $restartAfterStartFailure.BootstrapReady -and $script:readbackCalls -eq 1)
    Assert-PolicyCheck 'restart_start_failure_remains_reported' ($restartAfterStartFailure.Failures -contains 'PAPERCLIP_START_FAILED')
    $failedRestoreStage = Invoke-PaperclipRestorePermissionsStage -RepairAction { throw 'synthetic repair failure' }
    Assert-PolicyCheck 'restore_helper_exception_becomes_extraction_only_nonzero' ($failedRestoreStage.Status -eq 'RESTORE_EXTRACTED_ONLY_VALIDATION_REQUIRED' -and $failedRestoreStage.ExitCode -eq 2 -and $failedRestoreStage.FailureCode -eq 'RESTORE_PERMISSION_REPAIR_FAILED')
    Assert-PolicyCheck 'restore_stage_success_is_not_recovery_approval' ((Get-PaperclipRestoreStageStatus -PermissionsRepaired $true) -eq 'RESTORE_STAGED_VALIDATION_PENDING')
    Assert-PolicyCheck 'restore_stage_failure_requires_validation' ((Get-PaperclipRestoreStageStatus -PermissionsRepaired $false) -eq 'RESTORE_EXTRACTED_ONLY_VALIDATION_REQUIRED')
    Assert-PolicyCheck 'bitlocker_mock_was_used' ($script:MockBitLockerCalls -ge 6)
    Assert-PolicyCheck 'no_docker_wsl_or_network_calls' ($script:ForbiddenCommandCalls -eq 0)

    if ($script:FailCount -gt 0) { throw "RECOVERY_POLICY_TESTS_FAILED: $($script:FailCount)" }
    Write-Output "RECOVERY_POLICY_TESTS_PASSED count=$($script:PassCount)"
} finally {
    if (Test-Path -LiteralPath $junctionPath) {
        Remove-Item -LiteralPath $junctionPath -Force -ErrorAction SilentlyContinue
    }
    if (Test-Path -LiteralPath $tempRoot) {
        [void](Remove-PaperclipSyntheticTempRoot -TempRoot $tempRoot -TempBase $tempBase)
    }
    foreach ($name in $dockerEnvironmentNames) {
        [Environment]::SetEnvironmentVariable($name, $originalDockerEnvironment[$name], 'Process')
    }
    $env:OS = $originalOs
}
