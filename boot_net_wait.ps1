# boot_net_wait.ps1 - wait until the machine is online, then trigger the GitHub
# "Daily Data Update" workflow and hand the run over to boot_ci_poll.ps1.
#
# Launched detached by boot_run.ps1 when the network was not up at logon, so the
# boot task itself does not sit there waiting for Wi-Fi / VPN.
#
# NOTE: pure ASCII on purpose (Windows PowerShell 5.1 reads BOM-less files as ANSI).

param(
    [Parameter(Mandatory = $true)][string]$Record,
    [int]$MaxHours = 6,
    [int]$PollSeconds = 30
)

$ErrorActionPreference = 'Continue'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path

function Now { (Get-Date).ToString('yyyy-MM-dd HH:mm:ss') }
function Log([string]$s) { Add-Content -Path $Record -Value ("[{0}] {1}" -f (Now), $s) -Encoding UTF8 }

function Test-Online {
    foreach ($h in @('api.github.com', 'community-api.coinmetrics.io')) {
        try {
            $c = New-Object System.Net.Sockets.TcpClient
            $iar = $c.BeginConnect($h, 443, $null, $null)
            if ($iar.AsyncWaitHandle.WaitOne(4000, $false) -and $c.Connected) { $c.Close(); return $true }
            $c.Close()
        } catch { }
    }
    return $false
}

function Get-GitHubToken {
    # Same approach as boot_run.ps1: feed the request from a temp file, because
    # piping through PowerShell can break git's stdin parsing after chcp 65001.
    $req = Join-Path $env:TEMP ('cred_req_' + [guid]::NewGuid().ToString('N') + '.txt')
    try {
        [IO.File]::WriteAllText($req, "protocol=https`r`nhost=github.com`r`n`r`n")
        $out = cmd /c "git credential fill < `"$req`"" 2>&1
        foreach ($c in $out) {
            $s = [string]$c
            if ($s.StartsWith('password=')) { return $s.Substring(9).Trim() }
        }
        $out2 = "protocol=https`r`nhost=github.com`r`n`r`n" | & git credential fill 2>&1
        foreach ($c in $out2) {
            $s = [string]$c
            if ($s.StartsWith('password=')) { return $s.Substring(9).Trim() }
        }
    } catch { } finally {
        Remove-Item $req -ErrorAction SilentlyContinue
    }
    return ''
}

$start = Get-Date
Log ''
Log ("--- NET-WATCH started (waiting up to {0}h for the network) ---" -f $MaxHours)

$deadline = $start.AddHours($MaxHours)
$online = $false
while ((Get-Date) -lt $deadline) {
    if (Test-Online) { $online = $true; break }
    Start-Sleep -Seconds $PollSeconds
}

$waited = ((Get-Date) - $start).TotalMinutes
if (-not $online) {
    Log ("NET-WATCH: still offline after {0:N0} min, giving up. GitHub was NOT triggered." -f $waited)
    exit 2
}
Log ("NET-WATCH: network is up after {0:N1} min" -f $waited)

$token = Get-GitHubToken
if (-not $token) { Log 'NET-WATCH: no GitHub token in the credential manager -> cannot trigger'; exit 1 }
Log ("NET-WATCH: token found (len={0}, value not logged)" -f $token.Length)

$headers = @{
    Authorization          = "Bearer $token"
    Accept                 = 'application/vnd.github+json'
    'X-GitHub-Api-Version' = '2022-11-28'
}

$triggerAt = (Get-Date).ToUniversalTime()
$code = 0
try {
    $resp = Invoke-WebRequest -Method Post -Uri 'https://api.github.com/repos/bobdx-sun/Crypto-Indicators/actions/workflows/daily_update.yml/dispatches' -Headers $headers -Body '{"ref":"main"}' -ContentType 'application/json' -UseBasicParsing -TimeoutSec 30
    $code = $resp.StatusCode
} catch {
    if ($_.Exception.Response) { $code = [int]$_.Exception.Response.StatusCode } else { $code = -1 }
    Log ("NET-WATCH: dispatch error: {0}" -f $_.Exception.Message)
}
Log ("NET-WATCH: POST .../dispatches (ref=main) -> {0}  (204 = accepted)" -f $code)
if ($code -ne 204 -and $code -ne 201) { exit 1 }

$runId = 0
for ($try = 1; $try -le 6; $try++) {
    Start-Sleep -Seconds 10
    try {
        $runs = Invoke-RestMethod -Uri 'https://api.github.com/repos/bobdx-sun/Crypto-Indicators/actions/workflows/daily_update.yml/runs?per_page=5&event=workflow_dispatch' -Headers $headers -TimeoutSec 30
        $cand = $runs.workflow_runs | Where-Object { [datetime]$_.created_at -ge $triggerAt.AddSeconds(-5) } | Select-Object -First 1
        if ($cand) {
            $runId = $cand.id
            Log ("NET-WATCH: run queued id={0} number=#{1} status={2} url={3}" -f $cand.id, $cand.run_number, $cand.status, $cand.html_url)
            break
        }
        Log ("NET-WATCH:   attempt {0}: run not visible yet" -f $try)
    } catch { Log ("NET-WATCH:   attempt {0}: {1}" -f $try, $_.Exception.Message) }
}

$poll = Join-Path $root 'boot_ci_poll.ps1'
if ($runId -and (Test-Path $poll)) {
    Start-Process -FilePath 'powershell' -ArgumentList @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-WindowStyle', 'Hidden', '-File', "`"$poll`"", '-RunId', "$runId", '-Record', "`"$Record`"") -WindowStyle Hidden | Out-Null
    Log 'NET-WATCH: started boot_ci_poll.ps1 to record the CI result'
} elseif (-not $runId) {
    Log 'NET-WATCH: run id not found, CI result will not be recorded'
}
Log 'NET-WATCH: done'
exit 0
