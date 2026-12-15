# boot_run.ps1 - full boot sequence for the crypto indicator dashboard.
#
#   1. ETL      : run local_daily_update.bat (BTC + ETH) and parse its result
#   2. SERVER   : run start_server.bat, then health-check http://127.0.0.1:8000
#   3. GITHUB   : trigger the "Daily Data Update" workflow (workflow_dispatch)
#   4. RECORD   : write one detailed block to logs\boot_run.log
#
# Invoked by the scheduled task "CryptoIndicatorsServer" at logon (via boot_run.bat),
# or manually:  powershell -NoProfile -ExecutionPolicy Bypass -File boot_run.ps1
#
# NOTE: this file is deliberately pure ASCII. Windows PowerShell 5.1 reads .ps1
# files without a BOM as ANSI, so non-ASCII bytes would be garbled.
#
# Env overrides:
#   BOOT_ETL_MODE   auto (default) | incr | full   -> passed to the ETL
#   BOOT_SKIP_GH    1 = do not touch GitHub

param(
    [switch]$SkipDelay
)

$ErrorActionPreference = 'Continue'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

$rec = Join-Path $root 'logs\boot_run.log'
if (-not (Test-Path (Join-Path $root 'logs'))) { New-Item -ItemType Directory -Path (Join-Path $root 'logs') | Out-Null }

function Now { (Get-Date).ToString('yyyy-MM-dd HH:mm:ss') }
function Log([string]$s) { Add-Content -Path $rec -Value ("[{0}] {1}" -f (Now), $s) -Encoding UTF8 }
function Raw([string]$s) { Add-Content -Path $rec -Value $s -Encoding UTF8 }

$bootStart = Get-Date
$steps = @()

# Single instance only: two overlapping logon triggers would run the ETL twice
# and dispatch the GitHub workflow twice.
$mutex = New-Object System.Threading.Mutex($false, 'Local\CryptoIndicatorsBootRun')
if (-not $mutex.WaitOne(0)) {
    Add-Content -Path $rec -Value ("[{0}] another boot run is already in progress, exiting" -f (Get-Date).ToString('yyyy-MM-dd HH:mm:ss')) -Encoding UTF8
    exit 0
}

# ---------------------------------------------------------------- header
Raw ''
Raw '================================================================================'
Log  '===== boot run start ====='
try {
    $os = Get-CimInstance Win32_OperatingSystem
    $lastBoot = $os.LastBootUpTime
    Log ("host={0}  user={1}" -f $env:COMPUTERNAME, $env:USERNAME)
    Log ("os={0}" -f $os.Caption)
    Log ("last_os_boot={0}  uptime_at_start={1:N1} min" -f $lastBoot, ((Get-Date) - $lastBoot).TotalMinutes)
} catch { Log ("host info unavailable: {0}" -f $_.Exception.Message) }

$py = $env:PYTHON_EXE
if (-not $py) { $py = 'C:\Users\bobdx\AppData\Local\Programs\Python\Python311\python.exe' }
if (Test-Path $py) {
    $pv = & $py --version 2>&1
    Log ("python={0} ({1})" -f $py, $pv)
} else {
    Log ("python={0} (NOT FOUND, will fall back to PATH)" -f $py)
}

try {
    $head = (& git rev-parse --short HEAD 2>&1)
    $dirty = ((& git status --porcelain 2>&1) | Measure-Object).Count
    Log ("git_head={0}  uncommitted_files={1}" -f $head, $dirty)
} catch { Log 'git info unavailable' }

foreach ($db in @('data\btc_indicators.db', 'data\eth_indicators.db')) {
    $p = Join-Path $root $db
    if (Test-Path $p) { Log ("db {0} = {1:N1} MB, modified {2}" -f $db, ((Get-Item $p).Length / 1MB), (Get-Item $p).LastWriteTime) }
    else { Log ("db {0} MISSING" -f $db) }
}

# ---------------------------------------------------------------- 0. NETWORK
# Everything except the local server needs the internet: the ETL fetches from
# Coin Metrics and the GitHub trigger is an API call. At logon the network is
# often not up yet, so wait for it. If it never comes, hand the GitHub trigger
# to a background watcher instead of failing - and still start the local server.
Log ''
Log '--- STEP 0  NETWORK ---'

function Test-Online {
    # BOOT_FORCE_OFFLINE=1 is a test switch: lets you rehearse the "no network at
    # logon" path without unplugging anything. boot_net_wait.ps1 ignores it, so
    # the watcher still fires for real.
    if ($env:BOOT_FORCE_OFFLINE -eq '1') { return $false }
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

$netWaitMin = 3
if ($env:BOOT_NET_WAIT_MIN) { $netWaitMin = [int]$env:BOOT_NET_WAIT_MIN }
$netStart = Get-Date
$online = Test-Online
$tries = 1
while (-not $online -and ((Get-Date) - $netStart).TotalMinutes -lt $netWaitMin) {
    Log ("  offline (attempt {0}), waiting 15s ..." -f $tries)
    Start-Sleep -Seconds 15
    $online = Test-Online
    $tries++
}
$netSec = ((Get-Date) - $netStart).TotalSeconds
Log ("network_online={0}  waited={1:N0}s  attempts={2}  wait_limit={3} min" -f $online, $netSec, $tries, $netWaitMin)

$watcherStarted = $false
if (-not $online) {
    $watcher = Join-Path $root 'boot_net_wait.ps1'
    if (Test-Path $watcher) {
        Start-Process -FilePath 'powershell' -ArgumentList @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-WindowStyle', 'Hidden', '-File', "`"$watcher`"", '-Record', "`"$rec`"") -WindowStyle Hidden | Out-Null
        $watcherStarted = $true
        Log '  started background watcher boot_net_wait.ps1 -> it triggers GitHub as soon as the network is up'
    } else {
        Log '  boot_net_wait.ps1 not found -> GitHub will NOT be triggered later'
    }
}
$netDetail = if ($online) { "online after $([int]$netSec)s" } else { "offline after $([int]$netSec)s" }
if ($watcherStarted) { $netDetail += ', watcher running' }
$steps += [pscustomobject]@{ Step = 'NETWORK'; Ok = $online; Detail = $netDetail }

# ---------------------------------------------------------------- 1. ETL
if (-not $online) {
    Log ''
    Log '--- STEP 1/3  ETL ---'
    Log '  SKIPPED: no network (ETL needs community-api.coinmetrics.io)'
    $steps += [pscustomobject]@{ Step = 'ETL'; Ok = $true; Detail = 'SKIPPED (no network)' }
} else {
$etlMode = $env:BOOT_ETL_MODE
if (-not $etlMode) { $etlMode = 'auto' }
Log ''
Log ("--- STEP 1/3  ETL (mode={0}) ---" -f $etlMode)
$etlStart = Get-Date
$env:ETL_MODE = $etlMode
$etlOut = & cmd /c "local_daily_update.bat" 2>&1
$etlCode = $LASTEXITCODE
$etlSec = ((Get-Date) - $etlStart).TotalSeconds
Log ("local_daily_update.bat exit={0}  wall={1:N1}s" -f $etlCode, $etlSec)

# Parse the tail of logs\local_etl.log (last run only).
$etlLog = Join-Path $root 'logs\local_etl.log'
$etlOk = $false
if (Test-Path $etlLog) {
    # The ETL log is written as UTF-8; PowerShell 5.1 would otherwise read it as ANSI.
    $lines = Get-Content $etlLog -Encoding UTF8
    $startIdx = -1
    for ($i = $lines.Count - 1; $i -ge 0; $i--) {
        if ($lines[$i] -like '*===== start*') { $startIdx = $i; break }
    }
    if ($startIdx -ge 0) {
        $seg = $lines[$startIdx..($lines.Count - 1)]
        Log ("parsed last run from logs\local_etl.log: {0} lines" -f $seg.Count)
        $asset = ''
        foreach ($l in $seg) {
            if ($l -match '--- (btc|eth) ---') { $asset = $matches[1].ToUpper(); Log ("  [{0}]" -f $asset) }
            # The log lines are Chinese, but this script must stay pure ASCII
            # (PowerShell 5.1 reads BOM-less .ps1 as ANSI). .NET regex understands
            # \uXXXX, so match the Chinese keywords by code point instead.
            #   mode=       \u6A21\u5F0F
            #   wide table  \u5BBD\u8868        rows  \u884C
            #   derived     \u6D3E\u751F\u6307\u6807\u5199\u5165
            #   done        \u5B8C\u6210\uFF0C\u7528\u65F6
            #   fetched     \u62C9\u53D6        atomic \u5199\u5165\u539F\u5B50
            elseif ($l -match '^\[etl\] \u6A21\u5F0F=(\S+)') { Log ("    mode={0}" -f $matches[1]) }
            elseif ($l -match '^\[calc\] \u5BBD\u8868 ([\d,]+) \u884C') { Log ("    wide_table_rows={0}" -f $matches[1]) }
            elseif ($l -match '(\d{4}-\d{2}-\d{2}) ~ (\d{4}-\d{2}-\d{2})\)') { Log ("    data_range={0} ~ {1}  (latest={2})" -f $matches[1], $matches[2], $matches[2]) }
            elseif ($l -match '\u6D3E\u751F\u6307\u6807\u5199\u5165 ([\d,]+) \u884C') { Log ("    derived_rows_written={0}" -f $matches[1]) }
            elseif ($l -match '\u5B8C\u6210\uFF0C\u7528\u65F6 ([\d.]+)s\uFF0C\u62C9\u53D6 (\d+) \u884C\uFF0C\u5199\u5165\u539F\u5B50 (\d+) \u884C') {
                Log ("    done: elapsed={0}s  fetched={1}  atomic_written={2}" -f $matches[1], $matches[2], $matches[3])
                $etlOk = $true
            }
            elseif ($l -match 'FAILED|Traceback|Error|error') { Log ("    !! {0}" -f $l.Trim()) }
        }
        $last = $seg[-1]
        if ($last -like '*===== done*') { Log '  result=DONE' }
        elseif ($last -like '*end with error*') { Log ("  result=ERROR -> {0}" -f $last.Trim()) }
        else { Log ("  result=INCOMPLETE (log ends with: {0})" -f $last.Trim()) }
    } else { Log '  could not find a "===== start" marker in logs\local_etl.log' }
} else { Log '  logs\local_etl.log not found' }

$etlPass = ($etlCode -eq 0) -and $etlOk
$steps += [pscustomobject]@{ Step = 'ETL'; Ok = $etlPass; Detail = ("exit={0}, {1:N1}s, mode={2}" -f $etlCode, $etlSec, $etlMode) }
} # end of "if online" block for the ETL step

# ---------------------------------------------------------------- 2. SERVER
Log ''
Log '--- STEP 2/3  SERVER ---'
$srvStart = Get-Date
$env:SKIP_DELAY = '1'

# Do NOT call start_server.bat with "& cmd /c": the uvicorn process it detaches
# keeps the stdout pipe open, so PowerShell would block on it for a minute and
# the server would be torn down with the pipeline. Launch it detached and poll
# the port instead.
$srvProc = Start-Process -FilePath 'cmd.exe' -ArgumentList '/c', 'start_server.bat' -WorkingDirectory $root -WindowStyle Hidden -PassThru

$health = 'n/a'
$healthMs = 0
$deadline = (Get-Date).AddSeconds(90)
while ((Get-Date) -lt $deadline) {
    try {
        $sw = [Diagnostics.Stopwatch]::StartNew()
        $r = Invoke-WebRequest -Uri 'http://127.0.0.1:8000/' -UseBasicParsing -TimeoutSec 5
        $sw.Stop()
        if ($r.StatusCode -eq 200) {
            $health = [string]$r.StatusCode
            $healthMs = $sw.ElapsedMilliseconds
            break
        }
    } catch { }
    Start-Sleep -Seconds 3
}
$srvSec = ((Get-Date) - $srvStart).TotalSeconds
$batExited = $srvProc.HasExited
$srvCode = if ($batExited) { $srvProc.ExitCode } else { 'still-running' }
Log ("start_server.bat exited={0} exit={1}  wall={2:N1}s" -f $batExited, $srvCode, $srvSec)
if ($health -eq '200') { Log ("GET / -> 200  ({0} ms)" -f $healthMs) } else { Log 'GET / did not answer 200 within 90s' }

try {
    $sw2 = [Diagnostics.Stopwatch]::StartNew()
    $sum = Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/summary?asset=btc' -TimeoutSec 30
    $sw2.Stop()
    # /api/summary is an object: { date, price_usd, count, indicators[], bottom_score{}, top_score{} }
    Log ("GET /api/summary?asset=btc -> ok, indicators={0}, data_date={1}, price_usd={2}, bottom_score={3}/{4}, top_score={5}/{6} ({7} ms)" -f `
        $sum.count, $sum.date, [math]::Round([double]$sum.price_usd, 2), `
        $sum.bottom_score.score, $sum.bottom_score.max_score, $sum.top_score.score, $sum.top_score.max_score, $sw2.ElapsedMilliseconds)
} catch { Log ("GET /api/summary FAILED: {0}" -f $_.Exception.Message) }

try {
    $conn = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction Stop | Select-Object -First 1
    $proc = Get-Process -Id $conn.OwningProcess -ErrorAction SilentlyContinue
    Log ("listening on 8000: pid={0} name={1}" -f $conn.OwningProcess, $proc.ProcessName)
} catch { Log 'port 8000 is NOT listening' }

$srvPass = ($health -eq '200')
$steps += [pscustomobject]@{ Step = 'SERVER'; Ok = $srvPass; Detail = ("exit={0}, http={1}, {2:N1}s" -f $srvCode, $health, $srvSec) }

# ---------------------------------------------------------------- 3. GITHUB
Log ''
Log '--- STEP 3/3  GITHUB ACTIONS ---'
$ghPass = $false
$ghDetail = 'skipped'
if (-not $online) {
    Log '  SKIPPED for now: no network.'
    if ($watcherStarted) { Log '  boot_net_wait.ps1 will trigger the workflow once the network is up.' }
    $ghDetail = 'SKIPPED (no network)' + $(if ($watcherStarted) { ', watcher will retry' } else { '' })
} elseif ($env:BOOT_SKIP_GH -eq '1') {
    Log 'BOOT_SKIP_GH=1, not touching GitHub'
} else {
function Get-GitHubToken {
    # Piping the request through PowerShell can break git's stdin parsing
    # (boot_run.bat runs chcp 65001), so feed it from a temp file first and
    # only fall back to the pipeline. Never log the token itself.
    $script:credDiag = ''
    $req = Join-Path $env:TEMP ('cred_req_' + [guid]::NewGuid().ToString('N') + '.txt')
    try {
        [IO.File]::WriteAllText($req, "protocol=https`r`nhost=github.com`r`n`r`n")
        $out = cmd /c "git credential fill < `"$req`"" 2>&1
        $script:credDiag = "file-mode lines=$((@($out) | Measure-Object).Count)"
        foreach ($c in $out) {
            $s = [string]$c
            if ($s.StartsWith('password=')) { return $s.Substring(9).Trim() }
            if ($s -and -not $s.StartsWith('password=')) { $script:credDiag += " | " + $s.Substring(0, [Math]::Min(60, $s.Length)) }
        }
        $out2 = "protocol=https`r`nhost=github.com`r`n`r`n" | & git credential fill 2>&1
        $script:credDiag += " ; pipe-mode lines=$((@($out2) | Measure-Object).Count)"
        foreach ($c in $out2) {
            $s = [string]$c
            if ($s.StartsWith('password=')) { return $s.Substring(9).Trim() }
        }
    } catch {
        $script:credDiag = "exception: " + $_.Exception.Message
    } finally {
        Remove-Item $req -ErrorAction SilentlyContinue
    }
    return ''
}

$token = Get-GitHubToken
if (-not $token) {
    Log ("token lookup failed: {0}" -f $script:credDiag)
    $ghDetail = 'no token'
} else {
        Log ("token found in git credential manager (len={0}, value not logged)" -f $token.Length)
        $headers = @{
            Authorization        = "Bearer $token"
            Accept               = 'application/vnd.github+json'
            'X-GitHub-Api-Version' = '2022-11-28'
        }
        $triggerAt = (Get-Date).ToUniversalTime()
        $code = 0
        try {
            $body = '{"ref":"main"}'
            $resp = Invoke-WebRequest -Method Post -Uri 'https://api.github.com/repos/bobdx-sun/Crypto-Indicators/actions/workflows/daily_update.yml/dispatches' -Headers $headers -Body $body -ContentType 'application/json' -UseBasicParsing -TimeoutSec 30
            $code = $resp.StatusCode
        } catch {
            if ($_.Exception.Response) { $code = [int]$_.Exception.Response.StatusCode } else { $code = -1 }
            Log ("dispatch error: {0}" -f $_.Exception.Message)
        }
        Log ("POST .../dispatches (ref=main) -> {0}  (204 = accepted)" -f $code)
        if ($code -eq 204 -or $code -eq 201) {
            $ghPass = $true
            $runId = 0
            $runUrl = ''
            for ($try = 1; $try -le 6; $try++) {
                Start-Sleep -Seconds 10
                try {
                    $runs = Invoke-RestMethod -Uri 'https://api.github.com/repos/bobdx-sun/Crypto-Indicators/actions/workflows/daily_update.yml/runs?per_page=5&event=workflow_dispatch' -Headers $headers -TimeoutSec 30
                    $cand = $runs.workflow_runs | Where-Object { [datetime]$_.created_at -ge $triggerAt.AddSeconds(-5) } | Select-Object -First 1
                    if ($cand) {
                        $runId = $cand.id
                        $runUrl = $cand.html_url
                        Log ("run queued: id={0} number=#{1} status={2} created={3}" -f $cand.id, $cand.run_number, $cand.status, $cand.created_at)
                        Log ("run url: {0}" -f $runUrl)
                        break
                    } else { Log ("  attempt {0}: run not visible yet" -f $try) }
                } catch { Log ("  attempt {0}: {1}" -f $try, $_.Exception.Message) }
            }
            $ghDetail = if ($runId) { "dispatched, run $runId" } else { 'dispatched, run id not found yet' }
            if ($runId) {
                # The CI run takes minutes; poll it in a detached process so this
                # boot task does not block the logon, and the record still gets the result.
                $poll = Join-Path $root 'boot_ci_poll.ps1'
                if (Test-Path $poll) {
                    Start-Process -FilePath 'powershell' -ArgumentList @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-WindowStyle', 'Hidden', '-File', "`"$poll`"", '-RunId', "$runId", '-Record', "`"$rec`"") -WindowStyle Hidden | Out-Null
                    Log 'started background poller boot_ci_poll.ps1 (result will be appended below)'
                } else { Log 'boot_ci_poll.ps1 not found, CI result will not be recorded' }
            }
        } else {
            $ghDetail = "dispatch failed (http $code)"
        }
    }
}
$steps += [pscustomobject]@{ Step = 'GITHUB'; Ok = $ghPass; Detail = $ghDetail }

# ---------------------------------------------------------------- summary
$total = ((Get-Date) - $bootStart).TotalSeconds
Log ''
Log '--- SUMMARY ---'
foreach ($s in $steps) {
    Log ("{0,-8} {1,-5} {2}" -f $s.Step, $(if ($s.Ok) { 'OK' } else { 'FAIL' }), $s.Detail)
}
Log ("total_wall={0:N1}s" -f $total)
$allOk = -not ($steps | Where-Object { -not $_.Ok })
Log ("===== boot run end ({0}) =====" -f $(if ($allOk) { 'ALL OK' } else { 'WITH FAILURES' }))
Raw '================================================================================'
