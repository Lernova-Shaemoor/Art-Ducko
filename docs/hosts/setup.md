# Open an Art Ducko release

Use the two files from the same release. Put the entire boot text in the session’s project instructions and attach the app ZIP as a readable file. The first message initializes the app. Give Milton your task after his greeting. An ordinary published project uses its own ZIP with the shared boot text. For the architecture by itself, supply `art_ducko_core.json` and the boot text. A standalone Core reports that it loaded and has no Milton area.

The host needs file access and Python execution. The reader handles a ZIP or its extracted JSON files. The main package has a `chat` entry and includes a separate `work` entry. Both enter Milton with zero services. Packaging and local Python verification cover both entry points. An independent user’s end-to-end host installation is pending.

| Operation | Required setup | What happens if setup is missing |
| --- | --- | --- |
| Open a published project | Boot text, matching app ZIP and a host that can execute the embedded reader | The boot instructions identify a missing app or reader. Reattach the matching files. |
| Build with Milton | Your GitHub connection and your own writable copy of the matching Art Ducko source | Give Milton your copy’s link. He can guide you through creating one and connecting it. |
| Inspect or switch the renderer | The session starts on native. Use `!renderer` for status or `!renderer native` to select native. | Both controls work without an external provider. Image generation needs a capable host. |
| Choose Runware | Configure Runware in the host and authorize its account. Use `!renderer runware` to select it or `!renderer models` to list presets. Check pricing in your Runware account. | Selection reports the missing capability and retains the last renderer. Selecting a provider performs no image generation. |
| Save an output | Download through the host or explicitly configure a destination you control. | You can still receive the current output. Durable filing needs a store for both artifact bytes and its index. |

## First time with Milton

If you already have your own copy of Art Ducko, send Milton its GitHub link. If you need one, say “Help me make a private copy.” Milton checks what your host can do and guides you through any steps that need your account. If you need a new private repository, choose **New repository** on GitHub, select **Private**, and leave the initialization options empty. To use an empty private repository, download **Source code (zip)** from the same official release as your Milton ZIP. Extract it and upload the contents to the root of your repository using GitHub’s **Upload files** page. The README and the tools folder should sit side by side. You can also use **Fork** for a public copy when the official default branch matches your release. The original release page supplies the downloadable Milton ZIP.

In ChatGPT, open **Settings → Plugins → GitHub** and follow GitHub’s authorization screen. Select the repository you want Milton to work in. If you have already connected GitHub, use its repository-management option to add this copy. Give Milton the link and he will check what he can read and whether he can write. On later visits he uses the same target when it is available in the project. You can ask him to switch repositories.

[GitHub connection help](https://help.openai.com/en/articles/11145903-connecting-github-to-chatgpt) · [Upload files on GitHub](https://docs.github.com/en/repositories/working-with-files/managing-files/adding-a-file-to-a-repository)

## Other capabilities

Core and Milton start with no filing service and require no Dropbox connection. Runware is optional. User-created projects can declare additional requirements. The included Milton authoring commands use installed library procedures and matching builder code. You can run the example without personal native skills.

If the app fails to open, run the reader’s `core` action against the supplied file. For an integrity or release mismatch, obtain both inputs from the same release. If a host cannot run the reader, use the local walkthrough to inspect the package. Check the selected provider’s price and account before authorizing a render.
