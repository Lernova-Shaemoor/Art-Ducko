<p align="center"><img src="assets/brand/art-ducko-logo.png" alt="Art Ducko" width="280"></p>

# Art Ducko

Art Ducko packages an assistant’s instructions, tools and project files so someone else can open the project and use it. Its Core reads and verifies a release. Milton is the architecture project. System Builder is the app that opens with Milton and can bring additional projects into the same workspace.

This repository publishes Art Ducko releases and their matching builder source.

## Choose a download

**Start with the System Builder app.** You can talk through an idea there, then build it with Milton in the same workspace. Work is the recommended host for building. The release also includes Milton as a standalone project for anyone who specifically wants that form.

| What you want to do | ZIP to download |
| --- | --- |
| Chat with Milton or build projects in an extensible workspace | `art_ducko_app_system-builder_<epoch>.zip` |
| Open Milton as one standalone project | `art_ducko_project_milton_<epoch>.zip` |

The 19 digits in place of `<epoch>` identify the release build in Unix nanoseconds. Choose one ZIP. Both start with Milton. System Builder has its own app manifest where you can add projects as areas or services in your copy of the source.

## Start a build in Work

1. Open **Releases** on this repository’s home page. From the same release, download `BOOT.txt` and the **System Builder app** ZIP under **Assets**.
2. Give a fresh Work project the unopened ZIP and put the contents of `BOOT.txt` in its project instructions. Use a host that can read the complete ZIP and execute its Python reader.
3. Send a first message. Milton introduces himself and helps connect your GitHub copy of Art Ducko. To explore first, try “Show me the skills available for building a project.” To build one, try “Help me make a project that counts nonblank lines in a poem.”

Opening a published project requires no repository or external account. To have Milton build and maintain one for you, send Milton the link to **the GitHub repository you want to build in** when he asks. An empty repository works. If GitHub access needs fixing, tell him when it’s fixed and he’ll continue. Once your empty repository is connected, Milton copies the matching tagged source into it, verifies the full tree and tells you the commit. The copy runs the same release builder as this distribution. Milton checks the release in your repository against the original downloads and sends you its link. Later issues, pull requests and releases for your projects belong in your copy. After you merge a project, its ZIP appears in your repository’s Releases. The builder uses Python 3.11 or newer on Linux. The host guide explains the two package entries, optional image providers and what to do if a capability is missing.

[Host setup and troubleshooting](docs/hosts/setup.md) · [Build your first project](docs/build-a-project.md) · [Architecture](docs/architecture.md)

To build the same downloads from the repository root, run `python tools/build_release.py --output downloads` with a fresh output folder. The included workflow runs that command and publishes the resulting files to this repository’s Releases page.

## Sharing a project

You can give someone your own project ZIP for free with its unchanged Art Ducko Core inside. Keep the original credits and notice, and identify your own contributions. Contact the Art Ducko repository owner for permission before selling Art Ducko, Milton, or a project that includes Core.

[Read the preview terms](LICENSE.txt)

## Reuse the logo

The original 1,254 × 1,254 PNG is in the brand assets folder. Keep the proportions when resizing. Repository documentation displays the same file at 280 pixels wide.

[Art Ducko logo](assets/brand/art-ducko-logo.png)

## Reporting problems

For a problem with your copy, open an issue in your own repository and include the release version, what you tried and what happened. Report security concerns privately to the repository owner.

## First edition

This edition includes the standalone Core, Milton, the matching source builder and a repeatable Line Counter example. Each release includes the boot text, Core, standalone Milton project ZIP, System Builder app ZIP, preview terms and SHA-256 checksums. The source archive for that release tag supplies the builder.
