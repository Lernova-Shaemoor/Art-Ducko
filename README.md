<p align="center"><img src="assets/brand/art-ducko-logo.png" alt="Art Ducko" width="280"></p>

# Art Ducko

Art Ducko packages an assistant’s instructions, tools and project files so someone else can open the project and use it. Its Core reads and verifies a release. Milton, the System Builder, helps you turn a brief into a project of your own.

This repository publishes Art Ducko releases and their matching builder source.

## Run Milton

1. Open **Releases** on this repository’s home page. From the latest preview, download `BOOT.txt` and `art_ducko_milton.zip` under **Assets**.
2. Give a fresh session the ZIP and put the contents of `BOOT.txt` in its project instructions. Use a host that can read the complete ZIP and execute its Python reader.
3. Send a first message. Milton introduces himself and helps connect your GitHub copy of Art Ducko. To explore first, try “Show me the skills available for building a project.” To build one, try “Help me make a project that counts nonblank lines in a poem.”

Opening a published project requires no repository or external account. To have Milton build and maintain one for you, give him the link to **your own GitHub copy of Art Ducko**. If you need a copy or help connecting it, say so. Milton walks you through first-time setup and uses the same repository when you return. The builder uses Python 3.11 or newer on Linux. The host guide explains the two package entries, optional image providers and what to do if a capability is missing.

[Host setup and troubleshooting](docs/hosts/setup.md) · [Build your first project](docs/build-a-project.md) · [Architecture](docs/architecture.md)

## Sharing a project

You can give someone your own project ZIP for free with its unchanged Art Ducko Core inside. Keep the original credits and notice, and identify your own contributions. Contact the Art Ducko repository owner for permission before selling Art Ducko, Milton, or a project that includes Core.

[Read the preview terms](LICENSE.txt)

## Reuse the logo

The original 1,254 × 1,254 PNG is in the brand assets folder. Keep the proportions when resizing. Repository documentation displays the same file at 280 pixels wide.

[Art Ducko logo](assets/brand/art-ducko-logo.png)

## Reporting problems

To report a problem, open an issue with the release version, what you tried and what happened. Report security concerns privately to the repository owner.

## First edition

This edition includes the standalone Core, Milton, the matching source builder and a repeatable Line Counter example. Each release includes the boot text, Core, Milton ZIP, preview terms and SHA-256 checksums. The source archive for that release tag supplies the builder.
