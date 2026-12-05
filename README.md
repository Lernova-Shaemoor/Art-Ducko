<p align="center"><img src="assets/brand/art-ducko-logo.png" alt="Art Ducko" width="280"></p>

# Art Ducko

Hand your AI this request:

> Open https://github.com/Lernova-Shaemoor/Art-Ducko and help me start Art Ducko.

“Start Art Ducko” means **Art Ducko Studio**, the visual workspace with Iris. Say `area lounge` to join ICARUS and the six discussion members. Say `area studio` to return to Iris. For a different app, name it or describe what you want to do. **Art Ducko Photobooths** returns your portrait in the conversation. **Art Ducko System Builder** is the download for Milton for building projects or requesting an independent PR review. Each release lists the apps it actually ships.

## Try the three apps

| Product | First session |
| --- | --- |
| Art Ducko Studio 1.0.0 | Tell Iris you want feedback on a drawing. Attach a drawing you own and ask where the viewer’s eye lands first. To discuss it with the panel, say `area lounge`. Return with `area studio`. |
| Art Ducko Photobooths 1.0.0 | Ask Nika which booth profiles are available. Choose one, then send a photo you want transformed. Each new photo starts its own portrait. Download a result you want to keep. |
| Art Ducko System Builder 1.0.0 | Ask Milton for `menu`. To build your first project, give him the link to your own development repository and ask for a tool that counts nonblank lines. |

## Start an app in Work

1. Choose a published stable release. For a new installation, use the latest stable release. Your AI can find your app under **Start an app** and give you its entire Instructions block. If that release lacks the app you requested, tell the user what is available before choosing anything else.
2. In your Work project, open **••• → Project settings → Instructions**, paste the block and save. Use a project with a GitHub connection that can read this public repository and with Python execution available.
3. Open a **new conversation** in that project and send `.` or `start`. Wait for the app’s READY banner and greeting. Your saved Instructions keep using the version you picked. To upgrade or roll back, replace them with that app’s block from the release you want.

[Choose a release](https://github.com/Lernova-Shaemoor/Art-Ducko/releases) · [Launcher verification and repair](LAUNCH.md)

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

## Reporting problems

For a problem with your copy, open an issue in your own repository and include the release version, what you tried and what happened. Report security concerns privately to the repository owner.
