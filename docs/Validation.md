# Validation evidence · b1r2

Reviewed 21 December 2026. This is a candidate builder. Windows execution of b1r2 and actual user sign-in remain pending.

| Check | Actual result |
| --- | --- |
| Live source resolution | GitHub releases and tags were empty. Master resolved to ddf27e9bd76825049126214b5a7470d891b67d57. All four Git blob IDs matched the downloaded bytes. |
| Upstream integrity | SwiftSlate 2.0.0 and both installer content pins matched. The official CPython 3.13.15 AMD64 embedded ZIP was 11,009,825 bytes. SHA-256 matched the manifest. Required embedding API symbols were present. |
| Shared publishing | Tag v1.1.1 resolved to cb64f86ac2d8c67506db5832de07f9ff58cbeaeb. Verified action.yml and scripts/publish.py bytes, seven inputs, composite implementation and absence of declared outputs. Ran that Python publishing script locally with dry-run enabled on the cross-built ZIP. It validated the archive and computed checksums without an upload. |
| Upstream tests | The unmodified source passed 45 tests. The adapted source passed 43 relevant upstream tests on Linux with CPython 3.13.5. Two tests for the removed script updater were excluded. Separately checked that the replacement update and autostart calls refuse changes. |
| Adapter regression | Reapplication produced identical source. A simulated compatible version change succeeded. An added file write stopped adaptation. First-run setup, JSON load, local icon, statistics and export creation passed. The guard rejected a write outside Data. |
| Builder unit tests | 30 passed on Linux under Python 3.12 and 3.13. Covered release ordering, source layouts, runtime families, integrity mismatches, retention of user files and empty directories, profile migration, conflicting updates, unsafe ZIP entries, same-schema replacement, removal and simulated failure at each of ten move operations. |
| Optional startup | 14 of the 30 builder tests cover startup using simulated shortcut fields and real temporary files. They verify opt-in, direct target, no arguments, console cancellation, no overwrites, legacy conflicts, moved-folder repair, loss of identity, live-copy protection, tampering, backups and failed-operation rollback. These tests do not exercise Windows COM. |
| b1r1 to b1r2 | Reconstructed the original builder ZIP and matched its published SHA-256. Cross-compiled both revisions. The original b1r1 maintenance code accepted the b1r2 application ZIP on Linux. Verified the old and new identities, exact configuration, commands, statistics, nested empty folders, an unrelated file and the full rollback copy. No Windows executable was run in this simulation. |
| Workflow validation | actionlint 1.7.12 passed both YAML files. Checked the pinned checkout, setup-python and upload-artifact definitions. |
| Cross-compilation | On Linux, MinGW-w64 compiled the C entry point and both application resources into x86-64 Windows PE32+ files. Inspected GUI and console subsystems, embedded icon, program resources, ZIP CRCs and SHA-256 inventory. Re-extraction verified. Cross-built files are test material only and are excluded from the builder ZIP. |
| Windows desktop and release | No actual Windows desktop or GitHub runner was available in the preparation environment. MSVC compilation, direct Windows execution, interactive menu, live shortcut operation, real browser behaviour, provider calls and production publication remain unverified. |

## Checks run automatically by GitHub

The manual workflow runs the unit suite, resolves the source, compiles with the installed MSVC and resource compiler, validates both executable resources and packages a candidate. A disposable extraction starts SwiftSlate.exe without arguments. The harness observes its Win32 window, checks the file lock, exercises a normal close and a forced stop on an isolated test copy, then restarts. It changes the drive letter with a temporary SUBST mapping, checks the saved profile and runs the console's read-only verification.

The Windows harness also requires a real Shell Link create, read, disable, repair, upgrade and removal sequence in an isolated directory. It uses the packaged manager for read-only status checks. Actual account sign-in and UWF persistence are manual acceptance checks.

The update and removal tests call the same maintenance functions on a disposable fixture. They check SHA-256, snapshots, empty directories and Data persistence. The candidate and final ZIP are tested separately. The production ZIP is created from the untouched staging area. No smoke-test profile is distributed. Known host paths are compared, but this does not trace every possible filesystem or registry access.

GitHub publishing remains off by default. Production first checks for a matching managed release and validates the pinned publisher. Only successful builds reach dry-run and the actual action. The published Build.json inside each ZIP and the Actions job summary form the record of a successful run. Keep a copy of the first accepted release and its SHA256SUMS.txt. Retain b1r1 for rollback along with its matching profile.

## Reproduction

Run **python -m unittest discover -s tests -v** from the repository root with Python 3.13. For an optional Linux recheck, use **python3 tests/upstream_regression.py** with network access. It fetches the precise audited blobs and hash-pinned upstream test modules, runs in a separate Python process and prints its disposable test directory. The ordinary Windows workflow does not depend on this Linux test.

See [Windows acceptance](Acceptance.md) for manual checks. A green workflow does not verify real provider behaviour, account-specific browser policies, future profile migrations or live Windows login.
