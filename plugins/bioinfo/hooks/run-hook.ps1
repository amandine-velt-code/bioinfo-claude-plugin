# Runs a bioinfo hook with a working Python >= 3.9 from PowerShell: the launcher for native
# Windows WITHOUT Git Bash (not wired yet: see docs/windows-without-git-bash.md). Same behaviour as
# run-hook.sh:
#   powershell -NoProfile -NonInteractive -InputFormat None -ExecutionPolicy Bypass -File run-hook.ps1 <session|prompt|pre-write|pre-bash|stop>
# The event JSON is passed byte for byte on stdin; hooks.py writes to the inherited stdout and
# stderr. Exit code 2 (block) only ever comes from hooks.py: when no usable Python is found, or
# anything goes wrong here, the hook does nothing and the action proceeds.
# Keep this file ASCII: Windows PowerShell 5.1 reads BOM-less scripts in the ANSI code page.
param([string]$Handler = '')
$ErrorActionPreference = 'Continue'

try {
    $hooks = Join-Path $PSScriptRoot '..\skills\bioinfo\scripts\hooks.py'

    # Read the event first, as bytes: nothing may re-encode it.
    $stdin = [Console]::OpenStandardInput()
    $buffer = New-Object System.IO.MemoryStream
    $stdin.CopyTo($buffer)
    $event = $buffer.ToArray()

    $cache = $null
    if ($env:CLAUDE_PLUGIN_DATA) { $cache = Join-Path $env:CLAUDE_PLUGIN_DATA 'python-path' }

    $python = $null
    if ($cache -and (Test-Path -LiteralPath $cache)) {
        $line = Get-Content -LiteralPath $cache -TotalCount 1 -ErrorAction SilentlyContinue
        if ($line -and (Test-Path -LiteralPath $line)) { $python = $line }
    }

    if (-not $python) {
        # python3 may be the Windows Store alias (exits 9009): every candidate is probed.
        $probe = 'import sys; sys.exit(1) if sys.version_info < (3, 9) else sys.stdout.write(sys.executable)'
        foreach ($cand in @('python3', 'python', 'py')) {
            if (-not (Get-Command $cand -CommandType Application -ErrorAction SilentlyContinue)) {
                continue
            }
            $found = & $cand -c $probe 2>$null
            if ($LASTEXITCODE -eq 0 -and $found) {
                $python = ("$found").Trim()
                break
            }
        }
        if ($python -and $cache) {
            try {
                New-Item -ItemType Directory -Force -Path $env:CLAUDE_PLUGIN_DATA | Out-Null
                $utf8 = New-Object System.Text.UTF8Encoding $false
                [System.IO.File]::WriteAllText($cache, $python + "`n", $utf8)
            } catch { }
        }
    }

    if (-not $python) {
        if ($Handler -eq 'session') {
            [Console]::Out.Write('{"systemMessage": "bioinfo plugin: no Python 3.9 or newer was found on PATH (tried python3, python and py), so the bioinfo mode guardrails are OFF in this session. Install Python 3.9+ or fix PATH, then start a new session."}' + "`n")
        }
        [Console]::Error.WriteLine('bioinfo plugin: no Python >= 3.9 found (python3, python, py); hook skipped.')
        exit 0
    }

    # .NET writes the redirected stdin with the console input encoding: with a UTF-8 code page
    # that adds a BOM. Ask for UTF-8 without BOM (hooks.py also tolerates one).
    try { [Console]::InputEncoding = New-Object System.Text.UTF8Encoding $false } catch { }
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $python
    $psi.Arguments = '-I -X utf8 "' + $hooks + '" ' + $Handler
    $psi.UseShellExecute = $false
    $psi.RedirectStandardInput = $true
    $proc = [System.Diagnostics.Process]::Start($psi)
    $proc.StandardInput.BaseStream.Write($event, 0, $event.Length)
    $proc.StandardInput.Close()
    $proc.WaitForExit()
    exit $proc.ExitCode
} catch {
    [Console]::Error.WriteLine('bioinfo plugin: PowerShell launcher error; hook skipped: ' + $_)
    exit 0
}
