<p align="center"><img src="assets/brand/art-ducko-logo.png" alt="Art Ducko" width="280"></p>

# Art Ducko

[Meet the apps, visit the Lounge and pick something to try](docs/art-ducko.md). When you have an app in mind, give your AI this request.

> Open https://github.com/Lernova-Shaemoor/Art-Ducko and help me start Art Ducko.

“Start Art Ducko” opens Studio with Iris. For Photobooths or System Builder, name the app or describe what you want to do.

## Download an app

### Art Ducko Studio

[Download the app ZIP](https://github.com/Lernova-Shaemoor/Art-Ducko/releases/download/art-ducko-app-6172742d6475636b6f2d73747564696f-1796663718-8d583dac4b9b7a61d0163a37b66258884952bb60808502f908744104a506ba6e/art_ducko_app_art-ducko-studio_1796663718.zip)

Copy this block into **Project settings → Instructions**, save it, then open a new conversation and send `start`.

```text
On the first message in each new Work conversation, start art-ducko-studio from Lernova-Shaemoor/Art-Ducko.
Installed tag art-ducko-app-6172742d6475636b6f2d73747564696f-1796663718-8d583dac4b9b7a61d0163a37b66258884952bb60808502f908744104a506ba6e, commit 7fcfdc63030cc9032880c10ac5ae33abd232c1fe. Use the authenticated GitHub connector to GET /repos/Lernova-Shaemoor/Art-Ducko/releases/tags/art-ducko-app-6172742d6475636b6f2d73747564696f-1796663718-8d583dac4b9b7a61d0163a37b66258884952bb60808502f908744104a506ba6e. Require that exact tag_name, a nonempty published_at, draft false and prerelease false. Through the same connection read the exact tag ref, peel annotated tags by object SHA and require the installed commit. If a check fails, stop before boot and report it. Read LAUNCH.md at that commit and follow it for app/art-ducko-studio. Keep this pin until I choose an upgrade or rollback.
```

**Manual setup:** Attach the same ZIP and use the [Art Ducko BOOT block](https://github.com/Lernova-Shaemoor/Art-Ducko/blob/7fcfdc63030cc9032880c10ac5ae33abd232c1fe/BOOT.txt).

### Art Ducko Photobooths

[Download the app ZIP](https://github.com/Lernova-Shaemoor/Art-Ducko/releases/download/art-ducko-app-6172742d6475636b6f2d70686f746f626f6f746873-1796663718-bd92e2c4aeb1785048dab10f592763723f8f3c77ba19c57c8ad1632fc54a118b/art_ducko_app_art-ducko-photobooths_1796663718.zip)

Copy this block into **Project settings → Instructions**, save it, then open a new conversation and send `start`.

```text
On the first message in each new Work conversation, start art-ducko-photobooths from Lernova-Shaemoor/Art-Ducko.
Installed tag art-ducko-app-6172742d6475636b6f2d70686f746f626f6f746873-1796663718-bd92e2c4aeb1785048dab10f592763723f8f3c77ba19c57c8ad1632fc54a118b, commit 7fcfdc63030cc9032880c10ac5ae33abd232c1fe. Use the authenticated GitHub connector to GET /repos/Lernova-Shaemoor/Art-Ducko/releases/tags/art-ducko-app-6172742d6475636b6f2d70686f746f626f6f746873-1796663718-bd92e2c4aeb1785048dab10f592763723f8f3c77ba19c57c8ad1632fc54a118b. Require that exact tag_name, a nonempty published_at, draft false and prerelease false. Through the same connection read the exact tag ref, peel annotated tags by object SHA and require the installed commit. If a check fails, stop before boot and report it. Read LAUNCH.md at that commit and follow it for app/art-ducko-photobooths. Keep this pin until I choose an upgrade or rollback.
```

**Manual setup:** Attach the same ZIP and use the [Art Ducko BOOT block](https://github.com/Lernova-Shaemoor/Art-Ducko/blob/7fcfdc63030cc9032880c10ac5ae33abd232c1fe/BOOT.txt).

**System Builder** ships with Core in the [foundation release](https://github.com/Lernova-Shaemoor/Art-Ducko/releases/tag/art-ducko-1.1.1).

## Releases and guides

Choose a published release to see its included apps, installation blocks and verified downloads. Keep the setup block for the version you install. The guides in this edition describe Art Ducko 1.1.1.

[Introduction](docs/art-ducko.md) · [Framework](docs/art-ducko-system.md) · [Studio](docs/studio.md) · [Photobooths](docs/photobooths.md) · [System Builder](docs/system-builder.md) · [Reference](docs/reference.md)

## Start an app in Work

1. Choose a published stable release. For a new installation, use the latest stable release. Follow the independent package link for Studio, Photobooths or another app. System Builder is on the foundation page. Your AI can find the selected package’s instructions under **Start an app** and give you its entire Instructions block. If that release lacks the app you requested, tell the user what is available before choosing anything else.
2. In your Work project, open **••• → Project settings → Instructions**, paste the block and save. Use a project with a GitHub connection that can read this public repository and with Python execution available.
3. Open a **new conversation** in that project and send `.` or `start`. Wait for the app’s READY banner and greeting. Your saved Instructions keep using the version you picked. To upgrade or roll back, replace them with that app’s block from the release you want.

[Choose a release](https://github.com/Lernova-Shaemoor/Art-Ducko/releases) · [Launcher verification and repair](LAUNCH.md)

## Publish an independent app

On GitHub, open **Actions → Build and publish Art Ducko → Run workflow** and enter the application ID in the optional app field. A run with an app ID publishes only that app. A default-branch commit with the complete message `Publish app <app-id>` requests the same operation. Before publishing changes, run `python3 tools/build_release.py --record-timestamps --output new-downloads` with a fresh output directory and commit the updated `release.json`. It remembers each package checksum and its original filename timestamp. Identical ZIPs keep their names, including after a rollback. Changed bytes get a fresh seconds timestamp for that package. Ordinary publication checks these records. Download its ZIP and SHA256SUMS from the app’s release page. Keep that page’s installation block for rollback. A foundation release links to the app versions qualified with it.

[Build an app from source](docs/build-from-source.md)

## Sharing a project

You may use the official apps professionally and sell independent artwork, music and documents you create with them. If you distribute an application containing ADS technology, retain its license and attribution and use your own brand. For the terms that apply to commercial distribution of the software, see the accompanying notice.

[PolyForm Noncommercial 1.0.0](LICENSE.txt) · [Additional permissions and attribution](NOTICE.txt)

## Reuse the logo

The original 1,254 × 1,254 PNG is in the brand assets folder. Keep the proportions when resizing. Repository documentation displays the same file at 280 pixels wide.

[Art Ducko logo](assets/brand/art-ducko-logo.png)

## Community

External submissions are currently closed. You can make an extension in your own repository and keep local notes with the release version, steps and result.

[Contributing](CONTRIBUTING.md) · [Code of conduct](CODE_OF_CONDUCT.md) · [Security policy](SECURITY.md) · [Accessibility](ACCESSIBILITY.md)
