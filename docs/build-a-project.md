# Build a line counter

For a Milton-assisted build, launch System Builder in Work from its release’s **Start an app** block and give him the link to the repository where you want to build, or ask him to help you make one. If it is empty, Milton copies the complete Art Ducko source into it and verifies the copy. Milton verifies the first release in your repository. Then ask him to make the example. Milton puts the source on a branch and opens a draft PR. After you merge, GitHub Actions builds the standalone ZIP. Milton checks the run for that commit and links the Line Counter ZIP from your repository’s release. For a manual build, start from a checkout at the same release tag as Milton. The following commands also work directly from the root of the source on Linux with Python 3.11 or newer.

```sh
python3 tools/author.py project --spec examples/line-counter.json
python3 tools/build.py --project line-counter
```

The first command creates the project’s Mission, manifest, interface and library. The second writes a ZIP under `dist/projects/line-counter/`. The ZIP already contains the counting executable. To inspect it locally and try an input, run the following from the same directory.

```sh
set -- dist/projects/line-counter/*.zip
python3 tools/loader.py "$1" boot
python3 tools/loader.py "$1" materialize '!count-lines' --workspace line-counter --destination extracted
printf 'First line\n\nSecond line\n' > poem.txt
python3 extracted/example/count_lines.py poem.txt
```

The result is `2`. An empty file returns `0`. Omitting the input produces a missing-argument error. Open the ZIP in a fresh assistant session using the same boot text and ask it to count the lines in a different text file. The skill reads the supplied file each time. Its contract defines how to count blank lines.

To share a project containing ADS technology, give the recipient the verified project ZIP and matching boot instructions. The sealed package index includes the license and notice. If you distribute a project separately, include these texts with it and identify it under your own brand. Independent artifacts you create with the tools can be sold under the additional permission.

[PolyForm Noncommercial 1.0.0](../LICENSE.txt) · [Additional permissions and attribution](../NOTICE.txt)

To run the release checks and prepare the downloadable files, use `python3 tools/qualify.py --output /path/to/new-directory`. It opens the released apps on Chat and Work, exercises the example in an isolated copy, and checks that an extended System Builder can open the example alongside Milton.

## Give your project a voice

In your repository, set `voice` in your project specification to the speaker’s name. Use `voice_definition` for their manner of speaking and `voice_examples` for at least three examples. The authoring command places them in your project’s context. If you bind the project as a service, its operation runs with a neutral voice.

## Hand work to another chat

Ask for Help with `!make-handoff-brief` to prepare a brief or `!make-handoff-response` to return a result. In this edition these shared operations are available from interactive chat. You choose the repository and what to send. Writing an issue requires your direction and write access. For the complete thread use `!check-handoff`.

[Shared handoffs](reference.md)

## Derive a project from an installed one

For a custom Studio, inspect its manifest and dependencies, choose a new project ID such as `my-studio`, and author a project spec under that ID. Include only the shared modules the new project needs; its own context is generated automatically. Give new operations unoccupied IDs and selectors in their scope. Use `tools/author.py project --root . --spec FILE`, then compose the new project into a separately named app. Reopen each project and exercise the original and derived operation. An existing project directory belongs to its existing identity.

For authoring on a copied repository, use the verified upstream Git tree with `python tools/approved_baseline.py --tree TREE status --candidate HEAD --workspace HEAD` from the repository root. The command compares committed source, reports changed or removed upstream files, new projects/apps and other additions. Also inspect staged, unstaged and relevant new files before writing. Compare the proposed or resulting tree again at handoff. Use the same path, mode and blob comparison through your repository connection when local Git objects are unavailable. A checked-in comparison tool or a tree ID supplied by a fork does not authenticate the publisher. Verify the upstream release independently. Only the inspected operations and versions have compatibility evidence.
