# Desktop setup and verification

The first desktop release targets **Windows 10 or later on x64**. It requires the Microsoft Edge WebView2 Runtime and .NET Framework. See [Windows setup](#windows-setup). The ZIP is experimental until the [release checks](../roadmap.md#phase-15-open-source-readiness-and-public-launch) pass. For other platforms, use the [source installation](../README.md#get-started).

Keep the whole extracted folder together. The ZIP includes Python, templates, offline charts and the PDF reader. The release notes identify the revision. Tested versions are not promises about other OS releases.

## Check a download

Use the [official GitHub releases](https://github.com/HariprasadPoojary/KaasLens/releases). Download the matching archive and `SHA256SUMS` from one release. Replace the example version and filenames with yours. Compare all 64 hexadecimal digits for that exact filename.

```powershell
Get-FileHash .\KaasLens-1.7.5-windows-x64.zip -Algorithm SHA256
Get-Content .\SHA256SUMS
```

Use the [GitHub CLI](https://cli.github.com/manual/gh_attestation_verify) to check the publisher and source commit as well. Use the archive you downloaded and the full SHA from the source link in the release notes.

```sh
gh attestation verify ARCHIVE --repo HariprasadPoojary/KaasLens --source-digest COMMIT_SHA --signer-workflow HariprasadPoojary/KaasLens/.github/workflows/release.yml
```

Stop if the hash, attestation or source revision does not match. [Report concerns privately](../SECURITY.md). The Windows build is unsigned. SmartScreen may warn or block launch. Keep system protections on. The source installation is available if a package cannot run.

## Using the window

Open statements with **Choose files**. Use **Back** to return from Settings. Select **Download PDF** or **Save as PDF** to save a PDF, then print that file if you need paper. Check the period and Masked or Full label before sharing it. CSV and offline HTML exports contain readable transaction details. Cancel a save dialog to leave the report open.

WebView2 runs InPrivate in a temporary browser folder. The server listens on a free loopback port. Closing the window stops the server and ends Private sessions. Downloads persist. Standard reports, rules and retention settings use a separate desktop profile.

The Windows desktop profile is `%LOCALAPPDATA%\KaasLens`.

For upgrades, quit the application, back up your own profile privately and replace the extracted application folder. Keep the same OS account and profile location. The usual retention limits still apply. Source runs default to the project directory and do not transfer their settings automatically. For isolated testing, set `KAASLENS_DATA_DIR` to a new private folder. Never point it at a downloaded, shared or untrusted profile.

## Windows setup

Starting with 1.7.3, the Windows desktop app uses pywebview and the installed WebView2 Runtime. If the runtime is missing, install the [Microsoft Evergreen Runtime](https://developer.microsoft.com/en-us/microsoft-edge/webview2/) and restart KaasLens. The app does not install it automatically. If Windows Security blocks the app, review Protection history before continuing. Keep protections enabled.

Extract the whole archive into a new folder. Open `KaasLens/KaasLens.exe`. The default profile is the same as in 1.7.1. Data in the 1.7.2 evaluation profile (`%LOCALAPPDATA%\KaasLens-WebView2-Preview`) stays separate.

To launch the desktop app from source on Windows, run `uv run --locked --group desktop python -m app.desktop`. See [release checks](releasing.md) for isolated builds and synthetic smoke tests.

### Windows security notifications

If a warning appears, stop and note the time, process name and exact wording. Check **Windows Security → Virus & threat protection → Protection history**. If a threat is reported, leave the file blocked and [report it privately](../SECURITY.md). Omit account information, statement contents and personal file paths. Avoid adding exclusions or disabling protection.

Earlier Qt-based Windows tests produced [exploit protection event 10](https://learn.microsoft.com/en-us/defender-endpoint/exploit-protection) for `QtWebEngineProcess.exe`. Windows blocked calls to Win32k. The current Windows package uses WebView2. If the warning recurs, check **Event Viewer → Applications and Services Logs → Microsoft → Windows → Security-Mitigations → KernelMode** for the process and event ID.

A [SmartScreen reputation warning](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/smartscreen-reputation) can appear on an unfamiliar download. Check the release source, checksum and attestation above. Signing can identify the publisher and still leave a new build subject to warnings. If you are unsure, leave the archive unopened.

### Local comparison

Both x64 builds ran on the same Windows system with fresh profiles. Sizes are decimal MB and sum archive entries before extraction. WebView2 uses a shared system runtime, so the preview figures exclude that installation.

| Measurement | Qt 1.7.1 | WebView2 preview 1.7.2 |
| --- | ---: | ---: |
| ZIP download | 290.9 MB | 77.8 MB |
| Extracted files | 712.9 MB | 159.0 MB |
| First visible window | 3.83 s | 3.05 s |
| First connection to the app | 3.96 s | 3.96 s |
| Idle unique resident memory | 213.3 MB | 209.7 MB |
| Idle summed working sets, including shared pages | 437.1 MB | 539.2 MB |

Timing and memory rows show medians of three alternating launches per build on Windows build 26300. The first launch was slower for both. Time starts at process launch. The connection measurement detects an established connection on the app's listening port. It does not measure completion of rendering. Eight seconds after both milestones, psutil 7.2.2 sampled the app and its descendants. Summed working sets can count shared pages multiple times. All six windows closed normally. These measurements support a smaller download and earlier window appearance. They show little difference in unique memory or time to the first app connection.

Both packaged applications passed the synthetic CSV, XLS, XLSX and text PDF imports, CSV and offline HTML exports, masked PDF content check and normal shutdown. The preview also rejected a request to a different loopback port, loaded the default rules without conflicts and restored the report search after Back. Interactive file dialogs and machines without WebView2 still need separate checks. The comparison predates the 1.7.3 default change.
