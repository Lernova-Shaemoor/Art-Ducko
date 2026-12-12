# Open an Art Ducko release

For Work, install the selected app’s block from **Start an app** in its release notes. Follow the [Work Launcher](../../LAUNCH.md) for Project settings, the first message and troubleshooting. It verifies the installed version and the selected app before opening it.

Chat and Work read the same released application. Work uses the deployment carried inside that package. The app sets its opening area and startup services. In System Builder, Milton introduces himself in Work. In Chat, Faster Milton identifies the host and recommends Work for building projects.

| Operation | Required setup | What happens if setup is missing |
| --- | --- | --- |
| Launch an app in Work | Saved Instructions from the tagged release, authenticated GitHub read access, and a host that can execute Python | The app reports the failed verification or missing capability before startup. |
| Build with Milton | Your GitHub connection and your own writable copy of the matching Art Ducko source | Give Milton your copy’s link. Milton helps connect it and populates an empty repository for you. |
| Inspect or switch the renderer | The session starts on native. Use `!renderer` for status or `!renderer native` to select native. | Both controls work without an external provider. Image generation needs a capable host. |
| Choose Runware | Configure Runware in the host and authorize its account. Use `!renderer runware` to select it or `!renderer models` to list presets. Check pricing in your Runware account. | Selection reports the missing capability and retains the last renderer. Selecting a provider performs no image generation. |
| Download an output | Use the download in the current chat. | You receive a local copy. |
| File or retrieve with Librarian | Connect Dropbox and authorize the archive folder for the requested operation. | Follow [First time using Dropbox with Librarian](#first-time-using-dropbox-with-librarian), then return to this chat to continue your original request. |

## First time with Milton

Choose **Art Ducko System Builder** from the release to work with Milton. The other available apps are **Art Ducko Studio** and **Art Ducko Photobooths**.

You can describe your idea as soon as Milton greets you. When you want to connect a development repository, say `setup` or give Milton its link and ask him to set it up. He’ll use a repository you’ve already chosen. If you need a new one, tell him.

1. If you already have a repository, skip to step 2. To create a private one, [open the prefilled GitHub form](https://github.com/new?name=Art-Ducko&visibility=private), leave the initialization options empty and select **Create repository**. You can change the name or visibility before creating it.
2. Send Milton your repository link. If your GitHub connection uses **Only select repositories**, add this repository to the existing selection and save. Tell Milton when access is fixed. He’ll pick up where he stopped.
3. Milton copies the matching Art Ducko source into your empty repository and verifies it, including the logo and workflow files. He gives you the verified commit.
4. Your copy runs the included release workflow. Milton verifies the published files against the original and sends you the link to **Releases** in your repository. If Actions is disabled, he tells you what to enable and resumes the check. Your project issues and pull requests stay in your repository.

Prefer to make the copy in your browser? For a **new** destination, open [GitHub Importer](https://github.com/new/import) and paste the following into the old repository’s clone URL field.

https://github.com/Lernova-Shaemoor/Art-Ducko.git

Choose your account, repository name and visibility, then select **Begin import**. When GitHub finishes, give Milton access and send him the new repository link. He checks which revision matches your installed app. If the destination already exists, send Milton its link and he will use it directly.

If GitHub denies a required write, Milton identifies the permission or step that needs your help. [GitHub connection help](https://help.openai.com/en/articles/11145903-connecting-github-to-chatgpt)

## Recover a working installation

Keep the verified Instructions block for the release you use. Before trying another release, save your project changes in your own repository and download any artwork you want to keep. Use a fresh Work project for the trial, or save the prior block before changing the existing project.

If a new install fails its identity check, restore the prior block and send `start` in a fresh conversation. Check the release shown in READY and open `services status` to inspect the reviewer. If a build of your own app fails, keep using the installed System Builder to fix your source on a branch. Build into a fresh output directory and verify the new ZIP before selecting it. Leave the previous ZIP, your project files, saved settings, and artwork in place.

## Other capabilities

Core and Milton start with no filing service and require no Dropbox connection. Runware is optional. User-created projects can declare additional requirements. The included Milton authoring commands use installed library procedures and matching builder code. You can run the example without personal native skills.

If the app fails to open, run the reader’s `core` action against the supplied file. For an integrity or release mismatch, obtain both inputs from the same release. If a host cannot run the reader, use the local walkthrough to inspect the package. Check the selected provider’s price and account before authorizing a render.

## First time using Dropbox with Librarian

Dropbox is optional. You can receive an output in this chat or download a copy. To file it in an archive or retrieve a saved edition, connect the Dropbox account that has access to that archive.

1. In ChatGPT, open **Settings → Plugins** and choose **Dropbox**. If your settings show **Apps**, open that instead. Select **Install plugin** if shown, then **Connect** if prompted.
2. Sign in to the intended Dropbox account and review the requested permissions. Retrieval needs read access to the files and their catalogue. Filing also needs write access to both in the chosen archive folder. If your workspace blocks the connection, ask its administrator to enable Dropbox.
3. Return to this conversation and say **“Dropbox is connected.”** Librarian picks up the file or edition you already requested. If the destination or scope is still undecided, Librarian confirms it with you before accessing the archive. An existing authorization for that account, folder and operation carries forward.

Connecting Dropbox gives ChatGPT access to the account. You decide which archive Librarian may use and whether it may read or file there. Downloading gives you a local copy. Librarian confirms a filing after verifying the stored file and its catalogue entry.

[ChatGPT connection help](https://help.openai.com/en/articles/11487775-connected-apps-in-chatgpt)
