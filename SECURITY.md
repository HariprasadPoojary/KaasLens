# Reporting a vulnerability

[Report privately to the KaasLens maintainers](https://github.com/HariprasadPoojary/KaasLens/security/advisories/new). Sign in to GitHub and choose **Report a vulnerability** under **Security**. If the link is unavailable, wait for the private channel to return. Keep findings out of public issues, pull requests and discussions.

Include the affected version or commit, operating system, browser, launch method, impact and minimal steps using invented data. Never attach statements, generated reports, session files, saved settings, passwords, real account or payment identifiers, logs with local paths, or screenshots of personal data. Keep follow-up and disclosure timing in the private advisory.

## Local safety

Use KaasLens only on a trusted computer. There is no network authentication or encryption of local reports. Keep the loopback server private. Never import someone else's session files or point the app at a shared or untrusted profile. Session pickles are trusted application state.

Private reports expire in memory. Explicitly saved CSV, HTML and PDF exports persist. Masking on screen does not redact a downloaded HTML report. Stop the app before replacing files or upgrading. Use Ctrl+C in the console to stop the server. Closing the tab leaves it running. Browser extensions, history and saved downloads are outside KaasLens's control. Use a trusted browser profile. [Verify the source ZIP](README.md#verify-a-release) before running its launcher.
