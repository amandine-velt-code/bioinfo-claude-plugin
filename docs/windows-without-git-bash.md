# Windows without Git Bash: status of the PowerShell launcher

**For users:** on Windows, the bioinfo guardrails need **Git for Windows** (Git Bash). Without
it, Claude Code runs hook commands in PowerShell, where `sh` does not exist: the hooks fail
without blocking anything, so bioinfo mode is not enforced. Install
[Git for Windows](https://git-scm.com/download/win) and start a new session.

**For developers:** `plugins/bioinfo/hooks/run-hook.ps1` is a PowerShell twin of
`run-hook.sh`, ready for the day the plugin can select it:

- same behaviour: probes `python3`, `python`, `py` (skipping the Microsoft Store alias, exit
  9009), caches the interpreter in `$CLAUDE_PLUGIN_DATA/python-path`, never blocks when no
  Python ≥ 3.9 is found and says so at session start;
- passes the event JSON to `hooks.py` byte for byte and lets it write to the inherited stdout
  and stderr, so nothing is re-encoded by Windows PowerShell 5.1;
- any error in the launcher itself lets the action proceed (exit 0);
- writes the event without a UTF-8 BOM (.NET adds one under a UTF-8 code page; `hooks.py`
  reads past it anyway: a BOM once made every event unreadable, so every action went through);
- must be started with `-InputFormat None`: otherwise PowerShell reads the redirected stdin
  itself, races with the launcher, and the hook may receive no event (it then lets every
  action through);
- ASCII only, because Windows PowerShell 5.1 reads BOM-less scripts in the ANSI code page.

It is tested on native Windows by `tests/test_launcher_ps1.py`, run as Claude Code would:

```powershell
powershell -NoProfile -NonInteractive -InputFormat None -ExecutionPolicy Bypass -File plugins/bioinfo/hooks/run-hook.ps1 pre-write
```

## Why `hooks.json` does not use it yet

Claude Code picks the hook shell per hook (`"shell": "bash"` or `"powershell"`; default Git
Bash on Windows, PowerShell when Git Bash is missing), but `hooks.json` has no per-OS
condition. The options considered:

| Option | Problem |
|---|---|
| Two entries per event, one per shell | Both run where both shells exist (keywords recorded twice, duplicate messages), and the PowerShell entry errors on macOS and Linux. |
| Exec form (`command` + `args`, no shell) | Needs a fixed interpreter name: `python3` is the Store alias on many Windows machines, `py` does not exist elsewhere. |
| One command string that both `sh` and PowerShell accept | Not found yet in a form that works in Windows PowerShell 5.1 and PowerShell 7 and keeps exit code 2. |

Switch when one of these becomes possible, and test it on a Windows machine **without** Git
for Windows (the guardrails must block in phase 0: see the "Checks" section of `CLAUDE.md`).
