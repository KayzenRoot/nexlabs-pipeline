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
$script:ForbiddenCommandCalls = 0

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
            throw "RECOVERY_POLICY_WRONG_ERROR: $Name"
        }
    }
    Assert-PolicyCheck -Name $Name -Condition $caught
}

$tempRoot = Join-Path $env:TEMP ("nle-paperclip-recovery-policy-" + [guid]::NewGuid().ToString('N'))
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

    Assert-PolicyCheck 'local_drive_root_resolved' ($volumeRoot -match '^[A-Za-z]:$')
    Assert-PolicyError 'unc_backup_destination_rejected' 'BACKUP_TARGET_LOCAL_DRIVE_REQUIRED' {
        Get-PaperclipBackupVolumeRoot -BackupDir '\\synthetic.invalid\share\backups'
    }
    Assert-PolicyError 'relative_backup_destination_rejected' 'BACKUP_TARGET_LOCAL_DRIVE_REQUIRED' {
        Get-PaperclipBackupVolumeRoot -BackupDir 'backups'
    }
    Assert-PolicyError 'drive_relative_backup_destination_rejected' 'BACKUP_TARGET_LOCAL_DRIVE_REQUIRED' {
        Get-PaperclipBackupVolumeRoot -BackupDir 'C:relative-backups'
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
    $prepared = Prepare-PaperclipEncryptedBackupTarget -BackupDir $backupDir -ExcludedPaths @($dataDir, $secretsDir)
    Assert-PolicyCheck 'encrypted_target_prepared_in_synthetic_temp' ($prepared -eq [IO.Path]::GetFullPath($backupDir))
    Assert-PolicyCheck 'bitlocker_checked_using_only_volume_root' ($script:MockBitLockerMountPoint -eq $volumeRoot)
    Assert-PolicyCheck 'new_backup_target_acl_owner_only' (Test-PaperclipBackupTargetOwnerOnlyAcl -Path $backupDir)

    $unsafeExisting = Join-Path $tempRoot 'inherited-acl'
    New-Item -ItemType Directory -Path $unsafeExisting -ErrorAction Stop | Out-Null
    Assert-PolicyError 'existing_inherited_acl_rejected_without_reset' 'BACKUP_TARGET_ACL_NOT_PRIVATE' {
        Prepare-PaperclipEncryptedBackupTarget -BackupDir $unsafeExisting -ExcludedPaths @()
    }
    Assert-PolicyCheck 'unsafe_existing_acl_left_inherited' (-not (Get-Acl -LiteralPath $unsafeExisting).AreAccessRulesProtected)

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

    $backupScriptPath = Join-Path $PSScriptRoot 'Backup-Paperclip.ps1'
    $backupScript = Get-Content -LiteralPath $backupScriptPath -Raw -Encoding UTF8
    $prepareIndex = $backupScript.IndexOf('Prepare-PaperclipEncryptedBackupTarget', [StringComparison]::Ordinal)
    $stopIndex = $backupScript.IndexOf("@('stop')", [StringComparison]::Ordinal)
    Assert-PolicyCheck 'backup_target_preflight_precedes_service_stop' ($prepareIndex -ge 0 -and $stopIndex -gt $prepareIndex)
    Assert-PolicyCheck 'backup_skip_stop_option_removed' ($backupScript -notmatch 'SkipServiceStop')
    Assert-PolicyCheck 'backup_requires_post_start_health_and_readback' ($backupScript.Contains('Wait-PaperclipHealth') -and $backupScript.Contains('BootstrapStatus'))
    Assert-PolicyCheck 'backup_requires_initial_health' ($backupScript.Contains('PAPERCLIP_NOT_HEALTHY_BEFORE_BACKUP') -and $backupScript.IndexOf('Get-PaperclipHealth', [StringComparison]::Ordinal) -lt $stopIndex)
    Assert-PolicyCheck 'backup_attempts_start_after_any_stop_attempt' ($backupScript.Contains('$stopAttempted = $true') -and $backupScript.Contains('if ($stopAttempted)'))

    $restoreScript = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'Restore-Paperclip.ps1') -Raw -Encoding UTF8
    $commonScript = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'Paperclip.Common.ps1') -Raw -Encoding UTF8
    Assert-PolicyCheck 'restore_never_claims_complete_recovery' ($restoreScript -notmatch 'RESTORE_OK')
    Assert-PolicyCheck 'restore_reports_extraction_only_on_helper_failure' ($restoreScript.Contains('Get-PaperclipRestoreStageStatus') -and $commonScript.Contains('RESTORE_EXTRACTED_ONLY_VALIDATION_REQUIRED'))
    Assert-PolicyCheck 'restore_reports_staged_validation_pending' ($restoreScript.Contains('Get-PaperclipRestoreStageStatus') -and $commonScript.Contains('RESTORE_STAGED_VALIDATION_PENDING'))
    Assert-PolicyCheck 'restore_encryption_preflight_precedes_extraction' ($restoreScript.IndexOf('Assert-PaperclipEncryptedVolumePath', [StringComparison]::Ordinal) -lt $restoreScript.IndexOf('Expand-PaperclipBackupArchive', [StringComparison]::Ordinal))

    $restoreTarget = Join-Path $tempRoot 'restore-test-candidate'
    $script:MockBitLockerMode = 'EncryptedOn'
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
        $tempBase = [IO.Path]::GetFullPath($env:TEMP).TrimEnd([char[]]@('\', '/')) + [IO.Path]::DirectorySeparatorChar
        $tempFull = [IO.Path]::GetFullPath($tempRoot)
        if (-not $tempFull.StartsWith($tempBase, [StringComparison]::OrdinalIgnoreCase)) {
            throw 'SYNTHETIC_TEMP_CLEANUP_PATH_INVALID'
        }
        Remove-Item -LiteralPath $tempFull -Recurse -Force
    }
    $env:OS = $originalOs
}
