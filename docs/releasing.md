# Maintainer release procedure

The official repository is `HariprasadPoojary/KaasLens`. Public source and official binaries have separate checks. Never use personal bank records during a rehearsal.

## Audit and contribution rehearsal

1. Inventory all remote heads and tags, open pull requests, release assets and visible workflow logs. Use a separate, full clone with only intended refs. Run `uv run --locked python scripts/check_privacy.py --history` and repeat without the flag for the index. The checks flag local paths, unapproved statement formats, keys, common token patterns and bank references. They cannot establish that a name, image or transaction is fictional.
2. Inspect historical filenames, patches, author metadata, images and example provenance privately. Check synthetic salary, opening amounts, session preferences and screenshots. Notify the owner about actual risk before changing history. Preserve the original. A rewrite cannot revoke existing downloads, forks, caches or PR references. Follow [GitHub's removal guidance](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository) for confirmed exposure.
3. Confirm Apache 2.0 and the owner notice, audit [third-party terms](../THIRD_PARTY.md) and test [the contributor instructions](../CONTRIBUTING.md) from a fresh clone. Verify [private reporting](../SECURITY.md) and security notifications with the maintainer. Repeat these checks on the exact final revision. Resolve every finding before approval.

The owner retained the original public commits and email metadata under [ADR-046](adr.md#adr-046--preserve-reviewed-public-history). The history check recognizes 17 reviewed changes by commit, path and blob. It still checks new introductions, including identical content under the same path in a later commit. Index checks always use the full rules. A full clone must contain every intended branch and tag. Older local branches can trigger additional findings because the scanner checks all refs. Keep the original checkout intact. Investigate new failures privately and never regenerate exceptions from a failing run.

## Redistribution review

Use [THIRD_PARTY.md](../THIRD_PARTY.md) and the extracted Windows x64 ZIP. The build and the extracted smoke test compare supplemental notices with the source, check PDFium and Plotly notices, and check the Windows SDK hashes and absence of Qt. When a dependency changes, obtain upstream terms for the new version and compare the files before changing any pins. Record the version, archive digest, license, evidence of source availability where applicable, and reviewer.

For Windows, use the system Universal CRT. The packaging script limits the child process search path to the Python environment and Windows. Verify that there are no app-local Universal CRT or API set DLLs. Record the origin and redistribution authorization of Visual C++ files, including those inside wheel library directories. Hold publication until this review is complete.

## Local candidate

Use 64-bit Python 3.14 on Windows x64. Start from a fresh checkout with an empty `dist` folder. Keep development tools outside the packaging environment. Run these PowerShell commands in order and stop on any failure.

```powershell
uv sync --locked
$env:UV_PROJECT_ENVIRONMENT = "build/desktop-venv"
uv run --locked --no-dev --group desktop python -m app.desktop --smoke-test
uv run --no-sync python scripts/package_desktop.py
Remove-Item Env:UV_PROJECT_ENVIRONMENT
uv run --no-sync python scripts/smoke_desktop.py
```

The extracted package runs from a new directory with a reduced PATH, synthetic workbook and PDF fixtures and a disposable profile. Also test on clean machines without Python or uv.

## Manual workflow

- Configure the GitHub **release** environment with required maintainer reviewers, deployment restricted to main and no administrative bypass. Protect main, release tags and workflows. Require the Windows test job from Checks. Configure security advisory notifications.
- Choose **Actions → Desktop release → Run workflow**. Select the reviewed ref, supply its exact 40-character SHA and the project version prefixed with v. Leave **publish** off. Review the candidate artifact, release notes, checksums, logs and source link. Rehearsals have read-only repository access and publish nothing. Test cancellation and a failed check on a disposable branch. A tag push does not dispatch a release.
- After native tests, privacy and licensing review, create the reviewed tag on the approved main revision. Dispatch a fresh run on main with **publish** enabled. Use this run's **candidate** artifact for final verification. A rehearsal build cannot substitute for these bytes. Require a fresh dispatch and complete re-review after any rebuild, rejection, missing evidence or cancellation.
- Record the results below with the run ID, SHA, target OS versions, the ZIP checksum and reviewer. Keep the review free of personal data. Reject on any failure. Only after completing every check, approve the **release** deployment using the exact confirmation text from the stage summary. It binds the source SHA, digest of the checksum manifest, exact Windows archive and review results. Missing or mismatched review history stops the publish job.
- The workflow verifies GitHub provenance for the Windows ZIP, publishes it and its checksum, downloads the release and checks the published hashes, attestations and notes again. Check the public source link and downloads independently. If any post-publication check fails, stop distribution, notify maintainers privately and investigate before replacing any artifact.

## Evidence for each candidate

- [ ] Full clone, source and index privacy checks, synthetic fixtures and screenshots, contributor checks, notifications and redistribution terms verified. Compare notices with the bundled WebView2 SDK components and confirm that the two supplemental files match `third_party/COMMON-NOTICES.txt` and `third_party/WINDOWS-NOTICES.txt`.
- [ ] Launch from a read-only installation with no Python or uv and a busy source port. Check file selection and cancellation. Import CSV, XLS, XLSX and selectable-text PDF. Verify Settings, report reopening, rule edits, Back, filtered CSV, HTML, print and shutdown.
- [ ] On Windows repeat by hand against the exact SHA-256. Confirm WebView2 starts with the existing desktop profile and check the missing-runtime error separately. Test native save and cancel dialogs. Check retained and expired reports after restart and upgrade, a legacy Calendar Month report, Budget Month allocations and a corrected salary cycle. Confirm that Private paydays and opening amounts leave no application files. End Private and try Back.
- [ ] Check Windows Security and the Security-Mitigations kernel and user mode logs for warnings during the run. Record time, process, event ID and result privately. Investigate blocks before proceeding. Keep operating system protections enabled.
- [ ] Offline, switch views and comparisons. Verify allocated pay in CSV retains bank dates. Compare masked and full PDFs for one period in each view and All periods. Confirm that masked pay and transaction details are absent.
- [ ] Confirm the Windows ZIP digest, source revision, tag, OS requirements and release notes. Record any unavailable functionality as a blocker. Never check off an untested item.
