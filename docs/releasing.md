# Maintainer release procedure

The official repository is `HariprasadPoojary/KaasLens`. Public source and official binaries have separate checks. Never use personal bank records during a rehearsal.

## Audit and contribution rehearsal

1. Inventory all remote heads and tags, open pull requests, release assets and visible workflow logs. Use a separate, full clone with only intended refs. Run `uv run --locked python scripts/check_privacy.py --history` and repeat without the flag for the index. The checks flag local paths, unapproved statement formats, keys, common token patterns and bank references. They cannot establish that a name, image or transaction is fictional.
2. Inspect historical filenames, patches, author metadata, images and example provenance privately. Check synthetic salary, opening amounts, session preferences and screenshots. Notify the owner about actual risk before changing history. Preserve the original. A rewrite cannot revoke existing downloads, forks, caches or PR references. Follow [GitHub's removal guidance](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository) for confirmed exposure.
3. Confirm Apache 2.0 and the owner notice, audit [third-party terms](../THIRD_PARTY.md) and test [the contributor instructions](../CONTRIBUTING.md) from a fresh clone. Verify [private reporting](../SECURITY.md) and security notifications with the maintainer. Repeat these checks on the exact final revision. Resolve every finding before approval.

## Local candidate

Use Python 3.14 and the native architecture on each platform. The build uses a separate environment to avoid bundling development tools. Run the source probe on all three targets before accepting a packager. Start from a fresh checkout with an empty `dist` folder.

```sh
uv sync --locked
UV_PROJECT_ENVIRONMENT=build/desktop-venv uv run --locked --no-dev --group desktop python -m app.desktop --smoke-test
UV_PROJECT_ENVIRONMENT=build/desktop-venv uv run --no-sync python scripts/package_desktop.py
uv run --no-sync python scripts/smoke_desktop.py
```

In PowerShell set `$env:UV_PROJECT_ENVIRONMENT = "build/desktop-venv"` for the two desktop commands, then `Remove-Item Env:UV_PROJECT_ENVIRONMENT` before the last command. On a headless Linux runner use `xvfb-run -a` for each GUI check. The extracted package runs from a new directory with a reduced PATH, synthetic workbook and PDF fixtures and a disposable profile. Also test on clean machines without Python or uv.

## Manual workflow

- Configure the GitHub **release** environment with required maintainer reviewers, deployment restricted to main and no administrative bypass. Protect main, release tags and workflows. Require the three Checks jobs. Configure security advisory notifications.
- Choose **Actions → Desktop release → Run workflow**. Select the reviewed ref, supply its exact 40-character SHA and the project version prefixed with v. Leave **publish** off. Review the candidate artifact, release notes, checksums, logs and source link. Rehearsals have read-only repository access and publish nothing. Test cancellation and a failed check on a disposable branch. A tag push does not dispatch a release.
- After native tests, privacy and licensing review, create the reviewed tag on the approved main revision. Dispatch a fresh run on main with **publish** enabled. Use this run's **candidate** artifact for final verification. A rehearsal build cannot substitute for these bytes. Require a fresh dispatch and complete re-review after any rebuild, rejection, missing evidence or cancellation.
- Record the results below with the run ID, SHA, target OS versions, all package checksums and reviewer. Keep the review free of personal data. Reject on any failure. Only after completing every check, approve the **release** deployment using the exact confirmation text from the stage summary. It binds the source SHA, digest of the checksum manifest, exact Windows archive and review results. Missing or mismatched review history stops the publish job.
- The workflow verifies GitHub provenance for all three packages, publishes the archives and checksums, downloads the release and checks the published hashes, attestations and notes again. Check the public source link and downloads independently. If any post-publication check fails, stop distribution, notify maintainers privately and investigate before replacing any artifact.

## Evidence for each candidate

- [ ] Full clone, source and index privacy checks, synthetic fixtures and screenshots, contributor checks, notifications and redistribution terms verified. Compare notices with the bundled WebView2 SDK components on Windows and Qt plugins and Chromium on macOS and Linux.
- [ ] Launch from a read-only installation with no Python or uv and a busy source port. Check file selection and cancellation. Import CSV, XLS, XLSX and selectable-text PDF. Verify Settings, report reopening, rule edits, Back, filtered CSV, HTML, print and shutdown.
- [ ] On Windows repeat by hand against the exact SHA-256. Confirm WebView2 starts with the existing desktop profile and check the missing-runtime error separately. Test native save and cancel dialogs. Check retained and expired reports after restart and upgrade, a legacy Calendar Month report, a corrected cycle, correction warning and recalculated budget. Confirm that Private paydays and opening amounts leave no application files. End Private and try Back.
- [ ] Offline, switch views and comparisons. Verify allocated pay in CSV retains bank dates. Compare masked and full PDFs for one period in each view and All periods. Confirm that masked pay and transaction details are absent.
- [ ] Confirm all three package digests, source revision, tag, OS requirements and release notes. Record any unavailable functionality as a blocker. Never check off an untested item.
