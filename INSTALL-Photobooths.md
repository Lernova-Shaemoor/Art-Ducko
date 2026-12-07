# Art Ducko Photobooths 1.1.1

[Download the Photobooths ZIP](../../releases/download/art-ducko-app-6172742d6475636b6f2d70686f746f626f6f746873-1796663718-bd92e2c4aeb1785048dab10f592763723f8f3c77ba19c57c8ad1632fc54a118b/art_ducko_app_art-ducko-photobooths_1796663718.zip)

## Start Photobooths in Work

Copy this block into **Project settings → Instructions**. Save it, open a new conversation in that project, and send `start`.

```text
On the first message in each new Work conversation, start art-ducko-photobooths from the GitHub repository with ID 1468925489. Resolve that ID with the authenticated GitHub connection and use its returned full name.
Installed tag art-ducko-app-6172742d6475636b6f2d70686f746f626f6f746873-1796663718-bd92e2c4aeb1785048dab10f592763723f8f3c77ba19c57c8ad1632fc54a118b, commit 7fcfdc63030cc9032880c10ac5ae33abd232c1fe. Use the authenticated GitHub connector to GET /repositories/1468925489/releases/tags/art-ducko-app-6172742d6475636b6f2d70686f746f626f6f746873-1796663718-bd92e2c4aeb1785048dab10f592763723f8f3c77ba19c57c8ad1632fc54a118b. Require that exact tag_name, a nonempty published_at, draft false and prerelease false. Through the same connection read the exact tag ref, peel annotated tags by object SHA and require the installed commit. If a check fails, stop before boot and report it. Read LAUNCH.md at that commit and follow it for app/art-ducko-photobooths. Keep this pin until I choose an upgrade or rollback.
```

## Manual setup

Attach the Photobooths ZIP to your project and copy the [Art Ducko BOOT block](BOOT.txt) into your project instructions. Open a new conversation and send `start`.
