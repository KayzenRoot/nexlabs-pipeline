[CmdletBinding()]
param(
    [string]$Root,
    [string]$BackupDir,
    [switch]$SecretRecoveryConfirmed
)

. (Join-Path $PSScriptRoot 'Paperclip.Common.ps1')

try {
    Assert-PaperclipSecretRecoveryConfirmed -Confirmed $SecretRecoveryConfirmed | Out-Null
    $repositoryRoot = Get-PaperclipRepositoryRoot
    if (-not [string]::IsNullOrWhiteSpace($Root)) {
        $Root = Assert-PaperclipLocalAbsolutePath -Path $Root -ErrorCode 'BACKUP_DATA_LOCAL_PATH_REQUIRED'
    } elseif (-not [string]::IsNullOrWhiteSpace($env:NEXLABS_PAPERCLIP_ROOT)) {
        $Root = Assert-PaperclipLocalAbsolutePath -Path $env:NEXLABS_PAPERCLIP_ROOT -ErrorCode 'BACKUP_DATA_LOCAL_PATH_REQUIRED'
    }
    $paths = Get-PaperclipPaths -Root $Root
    $dataDir = Assert-PaperclipLocalSourcePath -Path $paths.Data -ErrorCode 'BACKUP_DATA_LOCAL_PATH_REQUIRED' -ShortPathErrorCode 'BACKUP_DATA_SHORT_PATH_UNSUPPORTED' -AllowMissingPath
    if (-not (Test-Path -LiteralPath $dataDir -PathType Container)) { throw 'DATA_DIR_MISSING' }
    $targetBackupDir = if ($BackupDir) { $BackupDir } else { $paths.Backups }
    $secretFile = $paths.SecretFile

    $targetBackupDir = Prepare-PaperclipEncryptedBackupTarget -BackupDir $targetBackupDir -ExcludedPaths @($dataDir, $paths.Secrets)
    Set-PaperclipLocalEnvironment -RepositoryRoot $repositoryRoot -DataDir $dataDir
    $dockerHost = Get-PaperclipLocalDockerHost
    Assert-PaperclipDocker -DockerHost $dockerHost
    if (-not (Test-Path $secretFile)) { throw 'SECRETS_FILE_MISSING: cannot stop the service safely' }
    $secrets = Read-PaperclipEnvFile -Path $secretFile
    Assert-PaperclipSecrets -Values $secrets
    $container = Assert-PaperclipContainerIdentity -RepositoryRoot $repositoryRoot -SecretFile $secretFile -DockerHost $dockerHost -DataDir $dataDir
    $beforeHealth = Get-PaperclipHealth -Port 3100
    if (-not $beforeHealth.Ok -or $beforeHealth.BootstrapStatus -ne 'ready') {
        throw 'PAPERCLIP_NOT_HEALTHY_BEFORE_BACKUP'
    }
    $stopAttempted = $false
    $operationFailure = $null
    $restart = $null
    try {
        $stopAttempted = $true
        Invoke-PaperclipCompose -RepositoryRoot $repositoryRoot -SecretFile $secretFile -ComposeCommand @('stop') -DockerHost $dockerHost
        $backup = New-PaperclipBackupArchive -DataDir $dataDir -BackupDir $targetBackupDir -ExcludedPaths @($paths.Secrets)
    } catch {
        $operationFailure = $_.Exception.Message
    } finally {
        if ($stopAttempted) {
            $restart = Invoke-PaperclipBackupRestartValidation -StartAction {
                Set-PaperclipLocalEnvironment -RepositoryRoot $repositoryRoot -DataDir $dataDir
                Invoke-PaperclipCompose -RepositoryRoot $repositoryRoot -SecretFile $secretFile -ComposeCommand @('start') -DockerHost $dockerHost
            } -WaitAction {
                Wait-PaperclipHealth -Port 3100 -TimeoutSeconds 120
            } -ReadbackAction {
                Get-PaperclipHealth -Port 3100
            }
            Write-Output ("PAPERCLIP_RESTART_READBACK start={0} wait={1} health={2} bootstrap={3}" -f
                $(if ($restart.StartSucceeded) { 'pass' } else { 'fail' }),
                $(if ($restart.WaitSucceeded) { 'pass' } else { 'fail' }),
                $(if ($restart.HealthSucceeded) { 'pass' } else { 'fail' }),
                $(if ($restart.BootstrapReady) { 'ready' } else { 'unknown' }))
        }
    }

    if ($operationFailure) {
        if ($restart -and $restart.Failures.Count -gt 0) {
            throw "BACKUP_FAILED_AND_RESTART_READBACK_INCOMPLETE: $operationFailure; $($restart.Failures -join ',')"
        }
        throw "BACKUP_FAILED: $operationFailure"
    }
    if ($restart -and $restart.Failures.Count -gt 0) {
        throw "BACKUP_RESTART_READBACK_INCOMPLETE: $($restart.Failures -join ',')"
    }
    Write-Output "BACKUP_ARCHIVE_CREATED_AND_SOURCE_HEALTHY path=$($backup.ArchivePath) sha256=$($backup.Sha256)"
    if ($stopAttempted) { Write-Output 'PAPERCLIP_RESTARTED_HEALTHY_AFTER_BACKUP' }
    exit 0
} catch {
    Write-Error $_.Exception.Message
    exit 1
}
