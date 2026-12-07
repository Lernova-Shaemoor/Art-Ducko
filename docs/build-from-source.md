# Build an app from source

Tell your AI “Build and verify Art Ducko Studio” or name another app. Use a clean checkout of a tag that includes that app, Python 3.11 or newer on Linux, and a new output directory. To build and verify every shipped download from the repository root, run:

```sh
python3 tools/qualify.py --output downloads
(cd downloads && sha256sum --check SHA256SUMS)
```

The requested app’s file is `downloads/art_ducko_app_<app-id>_<epoch>.zip`. Match the app to its manifest under `apps/`. Return the actual filename and its SHA-256 from `downloads/SHA256SUMS` after verification.

To build your own project with Milton, start System Builder and give him your repository link. To request a review, give him the pull request link. Its repository is the review target. Your build project stays selected.

[Host setup](hosts/setup.md) · [Build your first project](build-a-project.md) · [Architecture](architecture.md)

