# iPad overwrite fails with OSStatus -8062 (LiveLink)

Status: **fix applied and the headless tests pass. Not yet tried from the real iPad.**
Branch: `fix/livelink-ipad-overwrite`.

## Symptom

In Procreate: Share > PSD > Save to Files > `AUCO.local` > `PPD_Procreate`, saving over a
PSD of the same name fails with *"The operation couldn't be completed. (OSStatus error
-8062.)"*. It happens every time. Ejecting the server in Files and connecting again makes the
next save work.

## What the PC's logs showed (2 Dec 2026)

Collected with an elevated PowerShell. The SMB server logs need admin rights.

- **The server logged nothing at the moment of the failure**: no access denied, no error,
  no slow operation. Windows never refused anything, so the iPad gave up on its own side
  before sending the overwrite.
- No local process held the PSD. An exclusive open of the file worked.
- The iPad (user `ppdipad`, SMB 3.1.1) had one open handle, on the share's main folder
  (`C:\PPD_Procreate\`). That's the folder view it keeps cached.
- The access-denied errors (event 1006) are all the iPad looking into the `D`, `Projects`
  and `Users` shares, which its account is meant to be blocked from. They're harmless.
- Three "operation took longer than expected" warnings (event 1054) on 1 Dec, each about
  19 s, all on 220-270 MB PSDs (CREATE and READ). Possibly antivirus scanning big files. It's
  worth watching, but it wasn't the failure.
- Unrelated, on this PC: the admin setting `AllowInsecureGuestAuth` is on, and
  `NullSessionShares` / `NullSessionPipes` aren't empty. LiveLink needs neither of them.

Commands to collect the logs again (admin PowerShell):

```powershell
Get-WinEvent -LogName Microsoft-Windows-SMBServer/Operational,Microsoft-Windows-SMBServer/Security,Microsoft-Windows-SMBServer/Connectivity -MaxEvents 200 | Format-List TimeCreated,Id,Message | Out-File $env:USERPROFILE\Desktop\smb_log.txt
Get-SmbOpenFile | Format-List *
Get-SmbSession | Format-List *
```

## Cause

The LiveLink watcher (`modules/livelink/watch.py`) used to **move** each imported PSD from
`PPD_Procreate` into `PPD_Procreate/Received` (`os.replace`). The iPad still remembered the
file in the main folder, and the next save of the same name tried to replace a file that was
no longer there, which fails with -8062. Reconnecting cleared the iPad's memory of the
folder, which is why ejecting helped.

This is the only explanation that fits the server's silence. The iPad's own log was not seen.

## Fix

- `watch.keep(path, data)` now **copies** the PSD into `Received`. It writes the bytes it
  already read, so the iPad's file isn't opened again, and gives the copy the original's
  modified time. The original stays where the iPad saved it.
- New `watch.received(path)`: a PSD counts as already imported when `Received` holds a copy
  of the same size and modified time. A new save from the iPad changes the time, so it
  gets imported again.
  - The watcher's `look()` skips files that were already received.
  - `core._newest_psd()` skips them too, so the manual Receive button stays greyed out
    while nothing new waits.
- `core.receive_file()` (the Receive button) copies as well.
- `tests/test_headless.py` "watched folder" checks that the original stays and a copy is in
  `Received`, that an overwrite held open by the iPad is imported again, and that a restart
  imports nothing twice.

Side effect: the last PSD of each name now stays in `PPD_Procreate`, and each new save
replaces it. Qol Cleanup doesn't remove these; it only clears `To iPad`.

## Next steps

1. Pull the branch, then reload the addon or restart Blender.
2. On the iPad, eject and reconnect the share once to clear the old cached view.
3. From Procreate, save the same PSD over itself two or three times in a row. Each save
   should work and be imported into Blender (watch the LiveLink log).
4. If -8062 still shows up: collect the SMB logs above right after it happens, and look for
   1054 slow-operation warnings on that file. If there are some, try a Windows Defender
   exclusion for `C:\PPD_Procreate`. A last resort that affects every share on the PC:
   `Set-SmbServerConfiguration -EnableLeasing $false`.
5. If it works: merge into `main`. Optionally, add the PSDs left in `PPD_Procreate` to Qol
   Cleanup.

Run the tests:

```powershell
& 'C:\Program Files\Blender Foundation\Blender 5.3\blender.exe' -b --factory-startup -P tests/test_headless.py
```
