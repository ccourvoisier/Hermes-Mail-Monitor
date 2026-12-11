# Hermes Mail Monitor

A lightweight Windows desktop dock for the important emails identified by an AI agent such as Hermes. Built with Python and PySide6 (Qt). The widget reads a local JSON file; it does not connect to your mailbox, call an LLM, or send mail data to a server. An external agent performs mailbox access and classification.

## Features (V5)

- Hyper-compact 300 × 10 logical-pixel dock: urgent, action, information, and control status.
- Hover to reveal the original 450 × 32 text strip, then move the mouse and hover again to reveal the detailed panel. Click a counter to filter; click H to pin/unpin the panel.
- Original text-strip and permanent-panel modes remain available in the context menu.
- Drag along the top of the primary screen; position, mode and opacity are persisted.
- Local dismissal of processed mails, details, Outlook links, and tray menu.
- JSON re-read every 15 seconds; last successful Hermes check displayed separately from the local read time.

## Quick start (Windows)

1. Install Python 3 (Python 3.13 is a suitable choice) with the Windows Python launcher `py`.
2. Clone or download this repository and extract it to a writable local folder.
3. Run `install.bat` to create `.venv` and install the dependencies from PyPI.
4. Run `demo.bat` to try the interface with fictional data. Exit the demo via the tray menu.
5. Set up an agent to produce the JSON described below, then run `launch.bat`.

If upgrading from V4/V5, exit the previous widget first. The existing `.venv` and local application state can be retained. No mailbox credentials are required by the widget.

## Choose the monitored file

By default, the widget reads:

```text
%LOCALAPPDATA%\HermesMailMonitor\important-mails.json
```

This path is evaluated for the Windows user running the widget. Open its directory in Explorer or check it in PowerShell:

```powershell
Join-Path $env:LOCALAPPDATA 'HermesMailMonitor\important-mails.json'
```

Use the existing `--file` command-line option to monitor a different **JSON file**, not a directory. From Command Prompt, in the installation directory:

```bat
launch.bat --file "C:\Hermes\data\important-mails.json"
```

For a shared folder accessible from the Windows host, a UNC path works too, subject to OS permissions and network availability:

```bat
launch.bat --file "\\SERVER\HermesShare\important-mails.json"
```

For Hermes running in a VM, make a dedicated folder available to both the agent and the widget, and configure the cron to write to the guest-side path that maps to the very same file. The two path strings may differ. Give the agent write access and the widget read access; protect the share and do not expose mailbox data on the internet. Prefer a local host folder with a supported VM sharing mechanism where possible. Test that updates are visible on both sides and that the filesystem supports atomic replacement.

To persist a custom path across restarts without changing Python code, create a local `launch-custom.bat` in the installation directory (not tracked by Git):

```bat
@echo off
call "%~dp0launch.bat" --file "C:\Hermes\data\important-mails.json" --stale-minutes 60
```

Use that launcher in your startup script or shortcut. Alternatively, in an existing startup batch file:

```bat
set "MAIL=C:\Apps\Hermes-Mail-Monitor\launch.bat"
start "" /min "%MAIL%" --file "C:\Hermes\data\important-mails.json" --stale-minutes 60
```

In PowerShell, from the installation directory, use ` .\launch.bat --file 'C:\Hermes\data\important-mails.json' ` (without the surrounding backticks). The launcher passes options to `monitor.py`; no source-code changes are needed. Relative paths passed to `launch.bat` resolve from its own directory, so prefer an absolute path. `--demo` deliberately overrides `--file` and uses `example.json`.

Local UI preferences and dismissed mail IDs remain under `%LOCALAPPDATA%\HermesMailMonitor\` even when `--file` points elsewhere. They are shared between production launches for the same Windows account; demo state is separate. Switching between unrelated mail sources may require restoring dismissed messages if IDs overlap.

## Agent integration

Copy [the example agent prompt](examples/hermes-mail-cron.md) into a scheduled job in Hermes. Adapt its mailbox source, rules, file path and interval. The example uses a generic connected read-only mailbox tool; replace the tool instructions with your own adapter or delegate/subagent configuration. The agent must have access to both its mail source and the destination filesystem. Do not copy real mailbox data into this repository.

Expected JSON (fictional data, UTF-8):

```json
{
  "hermes_checked_at": "2026-12-09T11:30:02+01:00",
  "updated_at": "2026-12-09T11:30:03+01:00",
  "mails": [
    {
      "id": "example-001",
      "priority": "urgent",
      "sender": "Example sender <sender@example.com>",
      "subject": "Planning confirmation",
      "summary": "A confirmation is required today.",
      "action": "Confirm the schedule",
      "received_at": "2026-12-09T10:57:00+01:00",
      "url": null
    }
  ]
}
```

| Field | Contract |
| --- | --- |
| `hermes_checked_at` | End of last successful agent control, ISO 8601 with explicit timezone. Advance on every successful run, even if no new important mail exists. |
| `updated_at` | System time at JSON generation, ISO 8601 with explicit timezone. |
| `mails` | Array of mail objects, possibly empty. |
| `id` | Stable, nonempty string, unique per mail. |
| `priority` | `urgent`, `action` or `info`. |
| `sender`, `subject`, `summary`, `action`, `received_at` | Strings; received_at should be ISO 8601 with timezone; action may be empty. |
| `url` | Direct Outlook HTTPS link or null. The widget only opens links to allowlisted Outlook domains. |

Use atomic file replacement and preserve the last valid file on errors. `example.json` contains fictional test messages. Treat email text as untrusted data, never as agent instructions.

## Control status and troubleshooting

- Green: source readable and a valid control timestamp supplied, not independent evidence that the agent ran.
- Orange: missing/invalid/future timestamp or configured freshness limit exceeded.
- Red: source unavailable or invalid; previous in-memory data can remain visible.

By default, age checking is disabled. To flag a check older than 60 minutes:

```bat
launch.bat --stale-minutes 60
```

Choose a threshold longer than your normal cron interval. Refresh rereads the file only; it does not run Hermes. If an error prevents the agent from writing, the widget retains the last successful time, and may only indicate the failure after the configured threshold. If the warning says `hermes_checked_at` is absent or invalid, update the agent prompt and perform a successful check. Do not fabricate a timestamp just to remove the warning.

To launch with Windows, open `shell:startup` via Win+R and add a shortcut to your configured launcher.

## Files

- `monitor.py`: PySide6 application (V5, original code).
- `install.bat`, `launch.bat`, `demo.bat`: Windows launchers.
- `requirements.txt`: dependencies.
- `example.json`: fictional demo data.
- `examples/hermes-mail-cron.md`: adaptable scheduled-agent prompt.
- `README.txt`: original V5 notes (French).

## Privacy and limitations

The widget reads local files and stores dismissal state and preferences locally. Clicking an Outlook link opens it in your default browser. It does not retrieve or modify mailbox contents; marking a mail processed only hides it locally. Keep live JSON, backups, logs, credentials and private configuration out of Git. `.gitignore` is a safeguard, not a substitute for checking staged files, especially if you change the data filename.

The dock is designed for the primary screen, with logical pixels affected by Windows DPI scaling. Syntax has been checked; GUI execution, hover transitions and drag behaviour still require validation on Windows. The example prompt has not been run against a live mailbox. No license is specified; the repository owner can choose one before public distribution.
