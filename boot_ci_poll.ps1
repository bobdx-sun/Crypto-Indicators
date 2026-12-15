# boot_ci_poll.ps1 - wait for a GitHub Actions run to finish and append the result
# to the boot record. Launched detached by boot_run.ps1, never run by hand.
#
# NOTE: pure ASCII on purpose (Windows PowerShell 5.1 reads BOM-less files as ANSI).

param(
    [Parameter(Mandatory = $true)][long]$RunId,
    [Parameter(Mandatory = $true)][string]$Record,
    [int]$TimeoutMinutes = 30
)

$ErrorActionPreference = 'Continue'

function Now { (Get-Date).ToString('yyyy-MM-dd HH:mm:ss') }
function Log([string]$s) { Add-Content -Path $Record -Value ("[{0}] {1}" -f (Now), $s) -Encoding UTF8 }

$token = ''
$req = Join-Path $env:TEMP ('cred_req_' + [guid]::NewGuid().ToString('N') + '.txt')
try {
    [IO.File]::WriteAllText($req, "protocol=https`r`nhost=github.com`r`n`r`n")
    $out = cmd /c "git credential fill < `"$req`"" 2>&1
    foreach ($c in $out) {
        $s = [string]$c
        if ($s.StartsWith('password=')) { $token = $s.Substring(9).Trim(); break }
    }
    if (-not $token) {
        $out2 = "protocol=https`r`nhost=github.com`r`n`r`n" | & git credential fill 2>&1
        foreach ($c in $out2) {
            $s = [string]$c
            if ($s.StartsWith('password=')) { $token = $s.Substring(9).Trim(); break }
        }
    }
} catch { } finally {
    Remove-Item $req -ErrorAction SilentlyContinue
}

if (-not $token) { Log 'CI-POLL: no token, giving up'; exit 1 }

$headers = @{
    Authorization          = "Bearer $token"
    Accept                 = 'application/vnd.github+json'
    'X-GitHub-Api-Version' = '2022-11-28'
}

$api = "https://api.github.com/repos/bobdx-sun/Crypto-Indicators/actions/runs/$RunId"
$deadline = (Get-Date).AddMinutes($TimeoutMinutes)
$run = $null
$lastStatus = ''

Log ''
Log ("--- CI-POLL run {0} ---" -f $RunId)

while ((Get-Date) -lt $deadline) {
    try { $run = Invoke-RestMethod -Uri $api -Headers $headers -TimeoutSec 30 } catch { $run = $null }
    if ($run) {
        if ($run.status -ne $lastStatus) {
            Log ("status={0} conclusion={1}" -f $run.status, $run.conclusion)
            $lastStatus = $run.status
        }
        if ($run.status -eq 'completed') { break }
    }
    Start-Sleep -Seconds 20
}

if (-not $run) { Log 'CI-POLL: could not read the run'; exit 1 }

if ($run.status -ne 'completed') {
    Log ("CI-POLL: timed out after {0} min, status={1}" -f $TimeoutMinutes, $run.status)
    exit 2
}

$started = [datetime]$run.run_started_at
$updated = [datetime]$run.updated_at
Log ("conclusion={0}  duration={1:N0}s  url={2}" -f $run.conclusion, ($updated - $started).TotalSeconds, $run.html_url)

if ($run.conclusion -ne 'success') {
    try {
        $jobs = Invoke-RestMethod -Uri "$api/jobs" -Headers $headers -TimeoutSec 30
        foreach ($j in $jobs.jobs) {
            Log ("  job '{0}' -> {1}" -f $j.name, $j.conclusion)
            foreach ($st in $j.steps) {
                if ($st.conclusion -eq 'failure') { Log ("    FAILED STEP: {0}" -f $st.name) }
            }
        }
    } catch { Log ("  could not read jobs: {0}" -f $_.Exception.Message) }
} else {
    Log '  all jobs succeeded -> static site https://bobdx-sun.github.io/Crypto-Indicators/ updated'
}

Log 'CI-POLL: done'
exit 0
