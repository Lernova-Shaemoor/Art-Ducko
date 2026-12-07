# Art Ducko Studio 1.1.1

[Download the Studio ZIP](../../releases/download/art-ducko-app-6172742d6475636b6f2d73747564696f-1796663718-8d583dac4b9b7a61d0163a37b66258884952bb60808502f908744104a506ba6e/art_ducko_app_art-ducko-studio_1796663718.zip)

## Start Studio in Work

Copy this block into **Project settings → Instructions**. Save it, open a new conversation in that project, and send `start`.

```text
On the first message in each new Work conversation, start art-ducko-studio from the GitHub repository with ID 1468925489. Resolve that ID with the authenticated GitHub connection and use its returned full name.
Installed tag art-ducko-app-6172742d6475636b6f2d73747564696f-1796663718-8d583dac4b9b7a61d0163a37b66258884952bb60808502f908744104a506ba6e, commit 7fcfdc63030cc9032880c10ac5ae33abd232c1fe. Use the authenticated GitHub connector to GET /repositories/1468925489/releases/tags/art-ducko-app-6172742d6475636b6f2d73747564696f-1796663718-8d583dac4b9b7a61d0163a37b66258884952bb60808502f908744104a506ba6e. Require that exact tag_name, a nonempty published_at, draft false and prerelease false. Through the same connection read the exact tag ref, peel annotated tags by object SHA and require the installed commit. If a check fails, stop before boot and report it. Read LAUNCH.md at that commit and follow it for app/art-ducko-studio. Keep this pin until I choose an upgrade or rollback.
```

## Manual setup

Attach the Studio ZIP to your project and copy the [Art Ducko BOOT block](BOOT.txt) into your project instructions. Open a new conversation and send `start`.
