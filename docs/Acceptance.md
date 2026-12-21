# Windows acceptance and recovery

## Before first production use

Use a short writable test folder and a normal Windows 10 or 11 x64 account. Keep the original installation closed. Do not test with real API keys in shared logs, screenshots or CI.

1. Download the test artifact, extract the outer archive and verify the application ZIP against SHA256SUMS.txt. Extract it into a fresh folder. Confirm that it contains SwiftSlate.exe, SwiftSlateManager.exe, Runtime, Build.json and Files.json. Data should appear only when the app runs or a profile is imported.
2. Start SwiftSlate.exe by double-clicking. Look in the hidden notification icons. Check Task Manager for the actual application path. Launch a second copy from the same folder and confirm it reports an existing instance. Exit the first copy from the tray and start it again.
3. Open Settings. Confirm a separate browser process has a command line containing the correct **--user-data-dir** and **--disk-cache-dir** under Data. Check it even if the browser is managed by your organisation. If a policy redirects this profile, stop using that UI on the machine. Use the JSON files instead. Close Settings before disconnecting a drive. Browser background processes can outlive the application.
4. Set the prefix to **!**, save a trusted text replacement, then test it in a blank editor. Export commands and check Data/Exports. Confirm config.json, commands.json, stats.json and swiftslate.ico are local after relevant actions. Use a non-sensitive phrase with a provider only after confirming its privacy terms. Avoid password fields, payment forms and confidential content.
5. Create a nested empty test directory and a text file under Data. Exit. Move the whole folder to another drive, open the EXE there and verify the prefix, text replacement, history and test directories. Account-specific browser state may be tied to Windows. The JSON profile is the source of the application's settings.
6. If practical, inspect file and registry operations with [Microsoft Process Monitor](https://learn.microsoft.com/en-us/sysinternals/downloads/procmon). Filter by the SwiftSlate process IDs and separately inspect browser children for the portable profile. Compare %USERPROFILE%\\.swiftslate, AppData, ProgramData and the Startup folder before and after. Windows-generated traces and explicit user commands require separate attribution. Keep security logs intact.
7. On a disposable copy, use option 3. Compare Recovery with Data, including empty folders. Apply a newer verified build with option 6. Confirm that Data was preserved before opening the new app. Test your commands again and verify the old checkpoint opens independently after the newer app has exited.
8. Run option 7 only on the disposable copy. Ensure the active EXEs, manifests and Runtime are gone. Verify Data, your unrelated files and the dated backup are present. For shortcut testing, check the path first with option 1. Use option 5 only for an original installation you intend to disable. Log out and back in to confirm.

A real cross-version upgrade requires two different application builds. An automated update using the same profile schema can verify file replacement and backup handling but cannot prove compatibility with a new schema.

## Verify login startup on a disposable Windows account

1. Exit other copies. Temporarily use just one login method. Press **Win + R**, enter **shell:startup** and note the existing entries. Open the manager and select **8**. Opening this menu alone must not change the folder.
2. Select **1** and type **ENABLE**. In the new **SwiftSlate Portable.lnk** Properties, check the exact SwiftSlate.exe target, blank extra arguments and the correct **Start in** folder. No manager window should open at login.
3. Sign out and back in. Verify one tray instance. If UWF is enabled, also restart and recheck. If the link disappears, use your normal UWF maintenance process or keep the original AutoHotkey startup method. Do not enable both.
4. Close SwiftSlate. Move the entire portable directory, including Data, to another writable path. Run **8 → 3 → REPAIR** if the status is **Moved**. Check the target and the disabled backup in Recovery. If Windows changed the shortcut itself, inspect the actual target before taking manual action.
5. Try **8 → 2 → DISABLE**. The managed shortcut should disappear while unrelated files remain. Re-enable, then apply a verified upgrade. The shortcut must still point at the same EXE. Finally test option **7** on this disposable copy. Confirm that the shortcut is removed and the checkpoint still contains the profile and disabled shortcut backup.
6. To test a manual-name collision, place your own harmless shortcut under the same name in the disposable account. The manager must refuse to claim it. Remove only your test entry when finished.

If a power loss occurs during removal or repair, inspect the dated backup **SwiftSlate Portable.lnk.disabled** in Recovery. Keep it outside Startup. Re-enable from a verified current copy if the shortcut is missing. Never blindly restore a shortcut with a stale or unknown target. Use the manager's **--startup-status** argument for a read-only report.

## Troubleshooting

| Symptom or check | Next step |
| --- | --- |
| Actions tab has no Run workflow button | Confirm .github/workflows/native.yml is on the default branch, the workflow is enabled and you have write access. |
| API failure or rate limit | Check GitHub status and retry after the quota reset. Keep the old release. No personal token is normally needed. |
| NO_STABLE_VERSION, PRERELEASE_COMMIT, TAG_VERSION_MISMATCH | Check upstream releases and the installer version. Wait for matching stable files. |
| SOURCE_LAYOUT, BLOB_MISMATCH, SOURCE_PIN_MISMATCH, RUNTIME_INTEGRITY | Review the upstream tree, hashes and runtime URL. Do not use a downloaded executable from a third party. |
| STORAGE_REVIEW, ADAPTER, DEPENDENCY, ICON_RENDERER, PYTHON_API or LICENSE review | Compare the reported source to the audited snapshot. Update the affected adapter or trust policy only after reviewing the actual change. |
| MSVC_MISSING, COMPILER_NOT_FOUND or TOOLCHAIN_REVIEW | Check the installed tools link in the Windows job. Restore the reviewed x64 C++ and Windows SDK families. |
| WINDOW_TIMEOUT, EXE_EXITED, INSTANCE_GUARD or RAW_INPUT failure | Check that the runner supports Win32 desktop messages. Reproduce using a local test build on supported Windows. Keep publication blocked until the cause is understood. |
| Missing Runtime, application error or no visible window | Extract the full inner ZIP. Use a short writable location without linked storage. Check hidden tray icons, invalid JSON, file permissions and browser policy. Do not delete Data. |
| Need a diagnostic log | From PowerShell in the app folder run **.\SwiftSlate.exe --debug**. Check Data/debug.log. Review and redact paths, provider details and text before sharing. |
| Verification failed, files busy or changed after backup | Close the tray application, Settings and open files. Preserve modified files separately. Keep the original and retry from a fresh verified copy if needed. |
| PUBLISHER_PIN_CHANGED, RESERVED_TAG or previous checksum mismatch | Check the independent repository's releases and tags. Do not reuse a manual or immutable tag. Review draft assets and compare the pinned action before changing any revision. |
| Publishing is denied | Confirm the repository allows the pinned actions and write permission for the release job. Private repositories stay private. |

## Interrupted update or power failure

The manager copies and verifies the old application and Data before moving program files. A caught move failure attempts to reverse completed moves. A hard shutdown can leave a partial program tree. There is no unattended repair that overwrites your current profile.

1. Stop the app and the console. Keep the original directory, including Data and Recovery, intact.
2. Find the relevant dated checkpoint in Recovery. A complete program checkpoint contains both EXEs, Runtime, Build.json, Files.json and the profile at the time of backup if one existed. A Data-only backup from option 3 does not contain the application.
3. Copy the complete matching program and Data into a separate empty location. Exclude Next, Retired and transaction markers. Verify the copy with its console before launching. Never mix Runtime files from different releases.
4. Compare the most recent Data with the checkpoint and retain both. Newer settings might require the newer executable. Restore a prior build with its own matching Data. Never assume a future storage migration is reversible.
5. If no complete checkpoint exists, extract a previously trusted release into an empty folder, verify it and copy a matching profile into that folder before first launch. Do not launch two active copies together.
