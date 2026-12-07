<p align="center"><img src="assets/brand/art-ducko-logo.png" alt="Art Ducko" width="280"></p>

# Art Ducko

[Meet the apps, visit the Lounge and pick something to try](docs/art-ducko.md). When you have an app in mind, give your AI this request.

> Open https://github.com/Lernova-Shaemoor/Art-Ducko and help me start Art Ducko.

“Start Art Ducko” opens Studio with Iris. For Photobooths or System Builder, name the app or describe what you want to do.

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

## Build an app from source

Tell your AI “Build and verify Art Ducko Studio” or name another app. Use a clean checkout of a tag that includes that app, Python 3.11 or newer on Linux, and a new output directory. To build and verify every shipped download from the repository root, run:

```sh
python3 tools/qualify.py --output downloads
(cd downloads && sha256sum --check SHA256SUMS)
```

The requested app’s file is `downloads/art_ducko_app_<app-id>_<epoch>.zip`. Match the app to its manifest under `apps/`. Return the actual filename and its SHA-256 from `downloads/SHA256SUMS` after verification.

To build your own project with Milton, start System Builder and give him your repository link. To request a review, give him the pull request link. Its repository is the review target. Your build project stays selected.

[Host setup](docs/hosts/setup.md) · [Build your first project](docs/build-a-project.md) · [Architecture](docs/architecture.md)

## Sharing a project

You may use the official apps professionally and sell independent artwork, music and documents you create with them. If you distribute an application containing ADS technology, retain its license and attribution and use your own brand. For the terms that apply to commercial distribution of the software, see the accompanying notice.

[PolyForm Noncommercial 1.0.0](LICENSE.txt) · [Additional permissions and attribution](NOTICE.txt)

## Reuse the logo

The original 1,254 × 1,254 PNG is in the brand assets folder. Keep the proportions when resizing. Repository documentation displays the same file at 280 pixels wide.

[Art Ducko logo](assets/brand/art-ducko-logo.png)

## Community

External submissions are currently closed. You can make an extension in your own repository and keep local notes with the release version, steps and result.

[Contributing](CONTRIBUTING.md) · [Code of conduct](CODE_OF_CONDUCT.md) · [Security policy](SECURITY.md) · [Accessibility](ACCESSIBILITY.md)
