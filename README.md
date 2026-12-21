# SwiftSlate Native Portable Builder · b1r2

Build a Windows x64 ZIP from [SwiftSlate Desktop](https://github.com/Musheer360/SwiftSlate-Desktop) in your own GitHub repository. The downloadable kit is builder source. GitHub Actions produces the application. Start with a private test run.

**Start the application by double-clicking SwiftSlate.exe.** The program runs in the notification area. Its own process loads the bundled Python library. No separate Python installation, administrator access or startup helper is required. The separate SwiftSlateManager.exe console is for maintenance only.

## Upgrading from b1r1

1. Use your existing GitHub Desktop repository. Extract this **builder** ZIP over the repository files, including the hidden **.github** folder. Keep your local **.git** folder. Do not extract the builder over your installed application.
2. Review Changes and commit **Add optional Windows startup management to SwiftSlateManager (b1r2)**. Push to the same repository. The release identity includes b1r2 even when SwiftSlate itself remains version 2.0.0.
3. In GitHub Actions run **Build SwiftSlate Native** with **Publish** unchecked. Download the test artifact. Extract the outer artifact to get the inner application ZIP and **SHA256SUMS.txt**.
4. Close SwiftSlate and its settings window. Use option **6** in your **b1r1** manager with the inner ZIP and the matching 64-character SHA-256. Confirm the new identity before typing **UPDATE**. See [Update and recover](#update-and-recover) below.
5. Open the updated manager. The heading should show **b1r2**. Option **8** now controls login startup for this copy. Startup stays off until you request it. Keep the dated b1r1 recovery folder until you have verified the new build.

## Start SwiftSlate when you sign in

**SwiftSlateManager.exe → 8 → 1 → type ENABLE**. A standard user account is sufficient. Windows opens **SwiftSlate.exe** directly in the tray at sign-in. The manager does not run at login.

If you are bringing over an original profile, complete option **4** before enabling startup or launching the portable app. Enabling creates the Data directory. Keep only one startup method. If AutoHotkey already launches SwiftSlate, leave this option off or remove that one launch entry from your script first.

| In option 8 | Action | Confirmation |
| --- | --- | --- |
| Open the menu or press **4** | Check the current user's shortcut and target | Read-only |
| **1** | Enable startup for this copy | ENABLE |
| **2** | Back up and remove this copy's registered or stale shortcut | DISABLE |
| **3** | Repair a missing target after moving the whole folder | REPAIR |
| **0** | Return to the main menu | None |

- **Registered** means the manager verified its shortcut. If Windows has disabled it in **Task Manager → Startup apps**, enable it there. Sign out and back in to test. The drive must be present at sign-in.
- **Moved** means the saved target has disappeared. Use **3** only if this is the relocated copy. If the old EXE still exists, the manager protects that copy. Disable startup from the old manager before enabling it from a different copy.
- **Off** means no shortcut occupies the managed name. If moving to a new PC, enable startup there separately. To remove the old PC's shortcut, disable it there before disconnecting the drive.
- **Unmanaged** means a manual or modified shortcut occupies the name. Open **Win + R → shell:startup** and inspect its Properties. If you created the manual shortcut yourself, move it to a backup folder outside Startup before enabling the manager's entry. The manager also flags other startup filenames containing SwiftSlate. It does not inspect every script, task or registry entry.
- For a PC protected by [Unified Write Filter](https://learn.microsoft.com/en-us/windows/configuration/unified-write-filter/), test again after reboot. The user Startup folder can be on a protected system drive even if SwiftSlate is on D. Use your established maintenance procedure for a persistent change, or use your existing persistent startup script alone. This kit never changes UWF settings.

**What changes on the PC?** Option 8 creates one current-user shortcut named **SwiftSlate Portable.lnk** in the Windows Startup folder. The portable copy keeps an identity file in **Data/SwiftSlateStartup.id**. Preserve it when moving the folder. Turning startup off leaves that ID and your settings intact. Option **7** also removes a verified link during uninstall and keeps a disabled backup with the checkpoint. Option **5** remains limited to the original upstream shortcut.

## First build with GitHub Desktop

1. Open GitHub Desktop. Choose **File → New repository**, enter a name such as **SwiftSlate-Native-Builder**, and choose a short local path. Leave the README, license and ignore template options unselected. Choose **Create repository**. Do not fork SwiftSlate.
2. Choose **Repository → Show in Explorer**. Extract the builder ZIP to a temporary folder. Copy its entire contents, including **.github**, **.gitattributes** and **.gitignore**, directly into the new repository folder. Make sure **.github**, **builder**, **native**, **tests**, **docs**, **policy.json** and this README are siblings. Never copy an installed app, keys or Data into this repository.
3. In GitHub Desktop, check that both workflow files appear in Changes. Use **Add SwiftSlate native builder b1r2** as the commit summary. Select **Commit to main**, then **Publish repository**. Leave **Keep this code private** checked for private use. Clearing it makes the repository public. Releases inherit repository visibility.
4. Open the repository on GitHub. If prompted, enable Actions for the repository. Choose **Actions → Build SwiftSlate Native → Run workflow** on the default branch. Leave **Publish** unchecked. One standard Windows job runs. The other permission branch is skipped by design.
5. After a green run open its summary and download the artifact ending in **-test** within three days. Extract this outer download first. It contains the application ZIP and **SHA256SUMS.txt**. Extract the application ZIP separately. Keep the whole **SwiftSlate** folder together in a short, writable location such as **D:\Apps\SwiftSlate**. Avoid a semicolon in the path.
6. Follow [Windows acceptance](docs/Acceptance.md) on a disposable copy. No cloud credentials belong in Actions. Once satisfied, run the same workflow with **Publish** selected. Get the ZIP and checksum under **Releases**. If upstream or the toolchain changed, compare the build identity with the tested run and repeat acceptance on the new package.

## First launch or migration

**Already using the original program?** Exit its tray icon and close its settings window. Before starting your fresh portable copy, open **SwiftSlateManager.exe** and select **4**. Confirm only after reviewing any shell commands in the old profile. It copies config.json, commands.json and stats.json when present from **%USERPROFILE%\.swiftslate**. The original stays in place. Option **5** can then disable the verified original login shortcut. Running both copies at once can make triggers fire twice.

If Data already exists, import is refused. Extract the new ZIP into another fresh folder and import there. Keep both profiles until you choose which to retain. The upstream uninstall removes the original settings. Use it only after checking the portable copy and saving a separate backup. The manager never deletes the original installation.

**New user?** Double-click **SwiftSlate.exe**. Expand the hidden tray icons, then click SwiftSlate. Choose the provider and model under Settings and enter the provider key under API Keys. A new portable profile opens with no key so local commands and key setup are available. Test a local replacement such as **?date** in an empty Notepad window. Cloud transformations need a configured provider. Exit from the tray before moving the folder.

Settings uses an installed Edge, Chrome or Brave browser with a separate profile. If none is available, edit the JSON under Data or use a compatible browser. A web browser installation is not bundled. **API keys are plain text.** Anyone with a copy of Data or Recovery may be able to use them. Do not sync those folders to public storage. Use only trusted shell commands. The app can process text across programs. Avoid sensitive fields and review the provider before using AI triggers.

## Management console

| Option | Effect |
| --- | --- |
| 1 | Verify the package and check both portable and original startup entries. |
| 2 | Request a graceful exit of this exact app path. Use tray Exit if unavailable. |
| 3 | Copy Data into a new dated Recovery folder and compare file hashes and empty folders. |
| 4 | Import the original JSON profile into a fresh copy only. |
| 5 | Back up and remove the original SwiftSlate Desktop.lnk after checking the script, interpreter and working directory. |
| 6 | Install an independently downloaded and checksum-verified native ZIP. |
| 7 | Remove the managed program files from this copy. Keep Data, Recovery and unrelated files. |
| 8 | Check, enable, disable or repair the current user’s portable startup shortcut. |
| 0 | Close the manager. |

The app never adds itself to Windows startup automatically. The original shortcut check uses Windows PowerShell and Windows Script Host. If either is blocked, use the original application's **Settings → Start on Windows login** toggle. Do not change security policy. To restore a backed-up shortcut, first confirm the original installation still exists. Copy the disabled backup into **shell:startup** as **SwiftSlate Desktop.lnk** only if that name is free.

## Update and recover

1. Download the **inner application ZIP** and the matching **SHA256SUMS.txt** from your own trusted repository. Compare the filename. The 64 characters before the filename are its SHA-256. The manager displays your repository's releases URL. You can also check in PowerShell with `Get-FileHash -Algorithm SHA256 -LiteralPath 'D:\Downloads\your-file.zip'`.
2. Close Settings, exit the tray icon and close any remaining windows for that profile. Keep free space for the old program, a full Data copy and the new program. Open the manager in the **old** folder. Choose **6**, type **BACKUP**, enter the ZIP path and paste the 64-character checksum. Check the new identity in the second console before typing **UPDATE**.
3. The new program replaces only known files. Launch the EXE directly. Confirm commands, settings and usage history before retiring old backups. The upstream script updater is disabled so it cannot replace the adapted code.
4. For removal choose **7**, type **BACKUP**, then **REMOVE**. The active program is removed. The dated checkpoint intentionally includes a runnable backup and the matching Data. Delete retained backups yourself only when you are sure they are no longer needed.
5. For rollback, close all copies and copy the matching complete checkpoint to a new empty folder. Include both EXEs, Runtime, Build.json, Files.json and **that checkpoint's Data**. Ignore Next, Retired and transaction records. Check it with option **1**. Keep newer Data separately. Later edits are not automatically merged. See [recovery and troubleshooting](docs/Acceptance.md).

## How builds stay compatible

The resolver prioritises stable numbered releases and tags by numeric version. When both feeds are empty, it uses the installer manifest on the default branch at one Git commit. SwiftSlate 2.0.0 currently needs this fallback. A branch snapshot has no formal release guarantee. Upstream PowerShell is read as data only. The source, command definitions, license, Python library and publishing action are checked before use.

The compatibility rules in **policy.json** cover the audited major version, Python API family, licensing and sensitive calls. A changed storage API, new shell default or new dependency stops the build for review. Every package contains **Build.json** for source, tools, checks and build identity and **Files.json** for its program hashes. A managed release matching the same inputs is skipped after asset checks. Test runs still generate a fresh downloadable artifact.

See [source audit and maintenance](docs/Audit.md), [test evidence](docs/Validation.md) and [the audited revision](docs/Audited-source.json). Run the b1r2 workflow and complete sign-in acceptance on Windows before wider distribution.
