# Collectors

The CPCB real-time feed and the FIRMS near-real-time files keep no free history, so the 2026 season has to be recorded as it happens. Two small scripts save snapshots on a schedule until the end of the season (30 Nov).

| Script | Schedule | Source | Output (under `data/collected/`) |
|---|---|---|---|
| `cpcb_hourly.py` | every hour, at :20 | CPCB station readings via data.gov.in (needs `DATA_GOV_IN_KEY`) | `cpcb/YYYY/MM/cpcb_YYYYMMDDTHHZ.csv` |
| `firms_daily.py` | once a day | FIRMS 7-day NRT files: NOAA-20, NOAA-21, MODIS | `firms/<source>/firms_<source>_YYYYMMDD.csv` |

Both scripts:
- keep only rows inside the study bbox (72-78°E, 27-33°N);
- store times in UTC (CPCB `last_update` is IST and is converted);
- skip a slot that is already saved (use `--force` to overwrite);
- retry network errors, HTTP 429 and 5xx three times;
- write through a temporary file so a crash never leaves a half-written snapshot;
- append to `data/collected/logs/<name>.log`.

The FIRMS files cover seven days, so one missed day loses nothing. A missed CPCB hour is lost for good, so check the status now and then:

```bash
python -m collectors.status            # snapshots per day for the last week
```

## Running by hand

From the repository root, with `.env` filled in:

```bash
python -m collectors.cpcb_hourly
python -m collectors.firms_daily
```

## Scheduling

The machine has to be on for the snapshots to run, so use a laptop that stays on and plugged in.

### Linux / macOS (cron)

`crontab -e`, then add (adjust the paths):

```cron
20 * * * *  cd /path/to/smoketrace && .venv/bin/python -m collectors.cpcb_hourly
40 6 * * *  cd /path/to/smoketrace && .venv/bin/python -m collectors.firms_daily
```

### Windows (Task Scheduler)

With Python installed on Windows, from a Command Prompt (adjust the paths):

```bat
schtasks /create /tn "SmokeTrace CPCB hourly" /sc hourly /st 00:20 /f ^
  /tr "cmd /c cd /d C:\path\to\smoketrace && .venv\Scripts\python.exe -m collectors.cpcb_hourly"
schtasks /create /tn "SmokeTrace FIRMS daily" /sc daily /st 12:10 /f ^
  /tr "cmd /c cd /d C:\path\to\smoketrace && .venv\Scripts\python.exe -m collectors.firms_daily"
```

If the project runs inside WSL, Task Scheduler is more reliable than cron, because WSL shuts down when idle. From PowerShell (adjust the three variables; `conhost --headless` stops a console window popping up every hour):

```powershell
$repo = "C:\path\to\smoketrace"          # Windows path of the repository
$py   = "/home/<user>/venv/bin/python"   # Linux path of the venv's python
$distro = "Ubuntu"

function Add-Collector($name, $module, $trigger) {
  $argline = "--headless wsl.exe -d $distro --cd `"$repo`" -e $py -m $module"
  $action = New-ScheduledTaskAction -Execute "conhost.exe" -Argument $argline
  $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
  Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Settings $settings -Force
}

$hourly = New-ScheduledTaskTrigger -Once -At "00:20" `
  -RepetitionInterval (New-TimeSpan -Hours 1) -RepetitionDuration (New-TimeSpan -Days 60)
Add-Collector "SmokeTrace CPCB hourly" "collectors.cpcb_hourly" $hourly
Add-Collector "SmokeTrace FIRMS daily" "collectors.firms_daily" (New-ScheduledTaskTrigger -Daily -At "12:10")
```

`-StartWhenAvailable` runs a missed slot as soon as the laptop wakes up.

To remove a task: `schtasks /delete /tn "SmokeTrace CPCB hourly" /f`.
