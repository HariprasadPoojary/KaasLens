# Maintainer release procedure

The official repository is `HariprasadPoojary/KaasLens`. Release a reviewed source ZIP. Desktop distribution is deferred. Never use personal bank records during a rehearsal.

## Audit and contribution rehearsal

1. Inventory all remote heads and tags, open pull requests, release assets and visible workflow logs. Use a separate, full clone with only intended refs. Run `uv run --locked python scripts/check_privacy.py --history` and repeat without the flag for the index. The checks flag local paths, unapproved statement formats, keys, common token patterns and bank references. They cannot establish that a name, image or transaction is fictional.
2. Inspect historical filenames, patches, author metadata, images and example provenance privately. Check synthetic salary, opening amounts, session preferences and screenshots. Notify the owner about actual risk before changing history. Preserve the original. A rewrite cannot revoke existing downloads, forks, caches or PR references. Follow [GitHub's removal guidance](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository) for confirmed exposure.
3. Confirm Apache 2.0 and the owner notice, audit [third-party terms](../THIRD_PARTY.md) and test [the contributor instructions](../CONTRIBUTING.md) from a fresh clone. Verify [private reporting](../SECURITY.md) and security notifications with the maintainer. Repeat these checks on the exact final revision. Resolve every finding before approval.

The owner retained the original public commits and email metadata under [ADR-046](adr.md#adr-046--preserve-reviewed-public-history). The history check recognizes 17 reviewed changes by commit, path and blob. It still checks new introductions, including identical content under the same path in a later commit. Index checks always use the full rules. A full clone must contain every intended branch and tag. Older local branches can trigger additional findings because the scanner checks all refs. Keep the original checkout intact. Investigate new failures privately and never regenerate exceptions from a failing run.

## Local candidate

Use a fresh checkout on Windows with uv installed. Follow the [contributor checks](../CONTRIBUTING.md), including both test suites. In PowerShell, prepare a new test profile and launch from the checkout.

```powershell
$env:KAASLENS_DATA_DIR = Join-Path $env:TEMP ("KaasLens-" + [guid]::NewGuid())
& '.\Start KaasLens.bat'
```

After Ctrl+C, run `uv run --locked --no-dev python -m app --open` from the same shell to verify the same test profile. Use a fresh profile for destructive checks. Keep existing profiles intact.

On macOS, open Terminal in a fresh extraction and run the following commands. The temporary directory isolates the test from saved reports and settings.

```sh
profile=$(mktemp -d) && KAASLENS_DATA_DIR="$profile" make run
```

Check the default browser opens the printed loopback URL. Import the synthetic Axis fixture, confirm four transactions and stop the server with Control+C. Run `KAASLENS_DATA_DIR="$profile" make` in the same Terminal and reopen the saved report. Stop the server again and confirm the URL no longer loads. Record the macOS version and browser used, or state that macOS remains unverified.

## Manual workflow

- Verify the [sole-maintainer protections](adr.md#adr-052--protect-releases-with-one-maintainer). Keep the GitHub Actions `test` status required on `main`. For both rehearsal and publication, confirm that the [full Ubuntu suite and Windows compatibility checks](adr.md#adr-054--run-the-full-suite-on-ubuntu) passed. The documentation-only exception never applies to a release.
- Check the tag target carefully. Only the owner can create `v*` tags and nobody can move or delete them under the active rules. The **release** environment accepts only `main` and requires owner approval. Self-review is enabled and administrative bypass is disabled. Confirm security advisory notifications.
- Choose **Actions → Source release → Run workflow**. Select the reviewed ref, supply its exact 40-character SHA and the project version prefixed with v. Leave **publish** off. Review the candidate artifact, release notes, checksums, logs and source link. Rehearsals have read-only repository access and publish nothing. Test cancellation and a failed check on a disposable branch. A tag push does not dispatch a release.
- After browser and launcher tests, privacy and licensing review, create the reviewed tag on the approved main revision. Dispatch a fresh run on main with **publish** enabled. Use this run's **candidate** artifact for final verification. A rehearsal build cannot substitute for these bytes. Require a fresh dispatch and complete re-review after any rebuild, rejection, missing evidence or cancellation.
- Record the results below with the run ID, SHA, target OS versions, the ZIP checksum and reviewer. Keep the review free of personal data. Reject on any failure. Only after completing every check, approve the **release** deployment using the exact confirmation text from the stage summary. It binds the source SHA, digest of the checksum manifest, exact source archive and review results. Missing or mismatched review history stops the publish job.
- The workflow verifies GitHub provenance for the source ZIP, publishes it and its checksum, downloads the release and checks the published hashes, attestations and notes again. Check the public source link and downloads independently. If any post-publication check fails, stop distribution, notify maintainers privately and investigate before replacing any artifact.

## Evidence for each candidate

- [ ] Check the full clone, index, licensing, synthetic examples, contributor instructions and private reporting. Record the reviewed revision and tag.
- [ ] Compare the source ZIP to the reviewed Git tree. Verify LICENSE, NOTICE, THIRD_PARTY.md, chart notices, Windows batch file, Makefile, .python-version, uv.lock, templates and fixtures. Exclude credentials, user data, virtual environments, build outputs and bundled runtimes.
- [ ] Verify the exact ZIP's SHA-256. Extract into a writable path with spaces. Try Windows without uv for setup guidance, then with uv and no preinstalled Python. Check actual default-browser launch with port 8000 busy, manual URL fallback, Ctrl+C and restart. Check for OS warnings with protections enabled.
- [ ] Test synthetic CSV, XLS, XLSX and selectable-text PDF. Check Settings, rule edits, Back, saved and expired reports after restart, legacy Calendar Month defaults and a corrected salary cycle. End Private and try Back. Verify private paydays and opening amounts leave no saved application files.
- [ ] Check offline HTML views and comparisons, original bank dates in filtered CSV and Masked and Full print previews for selected and all periods. Include Budget Month allocations. Category budget checks remain in P13.7.
- [ ] Verify release notes, installation instructions, checksums and post-publication links. Record failures and missing evidence before approving anything.
