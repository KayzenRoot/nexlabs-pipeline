[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$BackupPath,
    [string]$TargetDataDir,
    [string]$Root,
    [switch]$Force
)

. (Join-Path $PSScriptRoot 'Paperclip.Common.ps1')

try {
    if ($Force) { throw 'RESTORE_FORCE_FORBIDDEN' }
    $BackupPath = Assert-PaperclipLocalAbsolutePath -Path $BackupPath -ErrorCode 'RESTORE_BACKUP_LOCAL_PATH_REQUIRED'
    $archive = Assert-PaperclipNoShortPathAlias -Path $BackupPath -ErrorCode 'RESTORE_BACKUP_SHORT_PATH_UNSUPPORTED'
    $paths = Get-PaperclipPaths -Root $Root
    if (-not $TargetDataDir) {
        $stamp = (Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssZ')
        $suffix = [guid]::NewGuid().ToString("N")
        $TargetDataDir = Join-Path $paths.Root "restore-test-$stamp-$suffix"
    }
    $TargetDataDir = Assert-PaperclipLocalAbsolutePath -Path $TargetDataDir -ErrorCode 'RESTORE_TARGET_LOCAL_PATH_REQUIRED'
    $target = Assert-PaperclipNoShortPathAlias -Path $TargetDataDir -ErrorCode 'RESTORE_TARGET_SHORT_PATH_UNSUPPORTED'
    Assert-PaperclipIsolatedRestoreTarget -Root $paths.Root -TargetDir $target
    Assert-PaperclipEncryptedVolumePath -Path $target | Out-Null
    Expand-PaperclipBackupArchive -ArchivePath $archive -TargetDir $target
    $entries = @(Get-ChildItem -LiteralPath $target -Force)
    if ($entries.Count -eq 0) { throw 'RESTORE_EMPTY_TARGET' }
    $stage = Invoke-PaperclipRestorePermissionsStage -RepairAction {
        Repair-PaperclipRestoredPermissions -DataDir $target
    }
    if ($stage.ExitCode -ne 0) {
        Write-Output $stage.Status
        if ($stage.FailureCode) {
            Write-Output $stage.FailureCode
        } else {
            Write-Output 'RESTORE_PERMISSIONS_NOT_REPAIRED_DOCKER_OR_IMAGE_UNAVAILABLE'
        }
        Write-Output 'LIVE_DATA_NOT_REPLACED: validate the isolated restore before any manual swap'
        exit $stage.ExitCode
    }
    Write-Output 'RESTORE_PERMISSIONS_REPAIRED'
    Write-Output "$($stage.Status) target=$target entries=$($entries.Count)"
    Write-Output 'LIVE_DATA_NOT_REPLACED: validate the isolated restore before any manual swap'
    exit 0
} catch {
    Write-Error $_.Exception.Message
    exit 1
}
