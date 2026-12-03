[CmdletBinding()]
param(
    [string]$Root,
    [string]$BackupDir
)

. (Join-Path $PSScriptRoot 'Paperclip.Common.ps1')

try {
    $repositoryRoot = Get-PaperclipRepositoryRoot
    $paths = Get-PaperclipPaths -Root $Root
    $targetBackupDir = if ($BackupDir) { $BackupDir } else { $paths.Backups }
    $secretFile = $paths.SecretFile

    $targetBackupDir = Prepare-PaperclipEncryptedBackupTarget -BackupDir $targetBackupDir -ExcludedPaths @($paths.Data, $paths.Secrets)
    Assert-PaperclipDocker
    if (-not (Test-Path $secretFile)) { throw 'SECRETS_FILE_MISSING: cannot stop the service safely' }
    $secrets = Read-PaperclipEnvFile -Path $secretFile
    Assert-PaperclipSecrets -Values $secrets
    $beforeHealth = Get-PaperclipHealth -Port 3100
    if (-not $beforeHealth.Ok -or $beforeHealth.BootstrapStatus -ne 'ready') {
        throw 'PAPERCLIP_NOT_HEALTHY_BEFORE_BACKUP'
    }
    Set-PaperclipLocalEnvironment -RepositoryRoot $repositoryRoot -DataDir $paths.Data
    $stopAttempted = $false
    try {
        $stopAttempted = $true
        Invoke-PaperclipCompose -RepositoryRoot $repositoryRoot -SecretFile $secretFile -ComposeCommand @('stop')
        $backup = New-PaperclipBackupArchive -DataDir $paths.Data -BackupDir $targetBackupDir
    } finally {
        if ($stopAttempted) {
            Set-PaperclipLocalEnvironment -RepositoryRoot $repositoryRoot -DataDir $paths.Data
            Invoke-PaperclipCompose -RepositoryRoot $repositoryRoot -SecretFile $secretFile -ComposeCommand @('start')
            if (-not (Wait-PaperclipHealth -Port 3100 -TimeoutSeconds 120)) {
                throw 'PAPERCLIP_HEALTH_FAILED_AFTER_BACKUP'
            }
            $health = Get-PaperclipHealth -Port 3100
            if ($health.BootstrapStatus -ne 'ready') {
                throw 'PAPERCLIP_BOOTSTRAP_READINESS_FAILED_AFTER_BACKUP'
            }
        }
    }

    Write-Output "BACKUP_ARCHIVE_CREATED_AND_SOURCE_HEALTHY path=$($backup.ArchivePath) sha256=$($backup.Sha256)"
    if ($stopAttempted) { Write-Output 'PAPERCLIP_RESTARTED_HEALTHY_AFTER_BACKUP' }
    exit 0
} catch {
    Write-Error $_.Exception.Message
    exit 1
}
