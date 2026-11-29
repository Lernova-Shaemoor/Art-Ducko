# Open an Art Ducko release

Use the two files from the same release. Put the entire boot text in the session’s project instructions and attach your chosen ZIP as a readable file. For normal use, including conversation and building, choose `art_ducko_app_system-builder_<epoch>.zip`. To open the standalone Milton project, choose `art_ducko_project_milton_<epoch>.zip`. The first message opens the selected package. Give Milton your task after his greeting. An ordinary published project uses its own ZIP with the shared boot text. For the architecture by itself, supply `art_ducko_core.json` and the boot text. A standalone Core reports that it loaded and has no Milton area.

The host needs file access and Python execution. The reader handles a ZIP or its extracted JSON files. Each download has a `chat` entry and includes its `work` deployment. All four entries open Milton with zero services. On Work, Milton introduces himself and starts setup. On Chat, Faster Milton identifies the host and recommends Work for builds in his first greeting. The local Python checks cover the package identities, deployed entries and installed opening instructions. An independent user’s end-to-end host installation is pending.

| Operation | Required setup | What happens if setup is missing |
| --- | --- | --- |
| Open a published project | Boot text, matching project ZIP and a host that can execute the embedded reader | The boot instructions identify a missing app or reader. Reattach the matching files. |
| Build with Milton | Your GitHub connection and your own writable copy of the matching Art Ducko source | Give Milton your copy’s link. Milton helps connect it and populates an empty repository for you. |
| Inspect or switch the renderer | The session starts on native. Use `!renderer` for status or `!renderer native` to select native. | Both controls work without an external provider. Image generation needs a capable host. |
| Choose Runware | Configure Runware in the host and authorize its account. Use `!renderer runware` to select it or `!renderer models` to list presets. Check pricing in your Runware account. | Selection reports the missing capability and retains the last renderer. Selecting a provider performs no image generation. |
| Save an output | Download through the host or explicitly configure a destination you control. | You can still receive the current output. Durable filing needs a store for both artifact bytes and its index. |

## First time with Milton

Reply to Milton’s setup question with the link to the GitHub repository you want to build in. An empty repository works. If you need one, tell him.

1. If you already have a repository, skip to step 2. To create a private one, [open the prefilled GitHub form](https://github.com/new?name=Art-Ducko&visibility=private), leave the initialization options empty and select **Create repository**. You can change the name or visibility before creating it.
2. Send Milton your repository link. If your GitHub connection uses **Only select repositories**, add this repository to the existing selection and save. Tell Milton when access is fixed. He’ll pick up where he stopped.
3. Milton copies the matching Art Ducko source into your empty repository and verifies it, including the logo and workflow files. He gives you the verified commit.
4. Your copy runs the included release workflow. Milton verifies the published files against the original and sends you the link to **Releases** in your repository. If Actions is disabled, he tells you what to enable and resumes the check. Your project issues and pull requests stay in your repository.

Prefer to make the copy in your browser? For a **new** destination, open [GitHub Importer](https://github.com/new/import) and paste the following into the old repository’s clone URL field.

https://github.com/Lernova-Shaemoor/Art-Ducko.git

Choose your account, repository name and visibility, then select **Begin import**. When GitHub finishes, give Milton access and send him the new repository link. He checks which revision matches your installed app. If the destination already exists, send Milton its link and he will use it directly.

If GitHub denies a required write, Milton identifies the permission or step that needs your help. [GitHub connection help](https://help.openai.com/en/articles/11145903-connecting-github-to-chatgpt)

## Other capabilities

Core and Milton start with no filing service and require no Dropbox connection. Runware is optional. User-created projects can declare additional requirements. The included Milton authoring commands use installed library procedures and matching builder code. You can run the example without personal native skills.

If the app fails to open, run the reader’s `core` action against the supplied file. For an integrity or release mismatch, obtain both inputs from the same release. If a host cannot run the reader, use the local walkthrough to inspect the package. Check the selected provider’s price and account before authorizing a render.
