# Open an Art Ducko release

Use the two files from the same release. Put the entire boot text in the session’s project instructions and attach the app ZIP as a readable file. The first message initializes the app. Give Milton your task after his greeting. An ordinary published project uses its own ZIP with the shared boot text. For the architecture by itself, supply `art_ducko_core.json` and the boot text. A standalone Core reports that it loaded and has no Milton area.

The host needs file access and Python execution. The reader handles a ZIP or its extracted JSON files. The main package has a `chat` entry and includes a separate `work` entry. Both enter Milton with zero services. Packaging and local Python verification cover both entry points. An independent user’s end-to-end host installation is pending.

| Operation | Required setup | What happens if setup is missing |
| --- | --- | --- |
| Open a published project | Boot text, matching app ZIP and a host that can execute the embedded reader | The boot instructions identify a missing app or reader. Reattach the matching files. |
| Build with Milton | Your GitHub connection, access to your own writable repository, its writable checkout and the matching builder source | Milton can explain the project or guide setup. Give him the intended repository before asking him to write. |
| Inspect or switch the renderer | The session starts on native. Use `!renderer` for status or `!renderer native` to select native. | Both controls work without an external provider. Image generation needs a capable host. |
| Choose Runware | Configure Runware in the host and authorize its account. Use `!renderer runware` to select it or `!renderer models` to list presets. Check pricing in your Runware account. | Selection reports the missing capability and retains the last renderer. Selecting a provider performs no image generation. |
| Save an output | Download through the host or explicitly configure a destination you control. | You can still receive the current output. Durable filing needs a store for both artifact bytes and its index. |

Core and Milton start with no filing service and require no Dropbox connection. Runware is optional. User-created projects can declare additional requirements. The included Milton authoring commands use installed library procedures and matching builder code. You can run the example without personal native skills.

If the app fails to open, run the reader’s `core` action against the supplied file. For an integrity or release mismatch, obtain both inputs from the same release. If a host cannot run the reader, use the local walkthrough to inspect the package. Check the selected provider’s price and account before authorizing a render.
