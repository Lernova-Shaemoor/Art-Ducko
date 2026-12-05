# How a project fits together

The Core contains the Runtime and the exact Python reader for the release. The reader checks the package and loads definitions by scope. The shared Vision explains the purpose of the system. Each project owns a Mission, operating context and interface. An app assigns those projects to interactive areas, callable services or both.

A contract defines the meaning of an operation. A skill applies the contract to one bounded task. A workflow describes a sequence with decisions or handoffs. Libraries group these definitions for discovery. Use `menu` to list operations, `resolve` to read a command and its dependencies, or `materialize` to extract its executable. Core’s Runtime sets the renderer default for every interactive project. Provider capabilities are discovered when selected.

Milton’s area contains the commands `!select-class`, `!make-artifact`, `!change-artifact`, `!check-artifact` and `!finish-artifact`. The definitions in `architecture.definitions` govern the artifact classes and commands. The procedures in `architecture.authoring` guide authoring and revision. The project and app workflows use the matching `tools/author.py` and `tools/build.py` from this source edition.

Milton’s editable project source lives in `projects/milton/`. The release distributes him in System Builder. System Builder takes its roster and initial area from `apps/system-builder/app.json`, which points to the app Mission in `apps/system-builder/AGENTS.md`. It opens with Milton as its only area and zero workers. Bradley is its on-demand PR review service. To combine projects in your own workspace, give the new app its own ID and manifest, choose its areas and services, and build into a new output directory. Keep the installed System Builder and its reviewer available while you test your app. Each standalone project still opens independently. A project can supply its own speaker or use Art Ducko’s neutral voice. When you create an app with services, the main Chat entry runs those services locally and the Work deployment assigns a separate worker package to each service.

Art Ducko Studio has two areas. Studio opens with Iris. Lounge hosts discussion with ICARUS, Bob, Chroma, Dominique, Eli, Fiora and Mara. The three startup services belong to the app and stay available across area changes.

## Project and app instructions

Use the repository’s own engineering directions when maintaining your checkout. Application instructions apply when the selected package runs. Shared Session Rules come from `core/AGENTS.md`. Projects own their Mission in `projects/<id>/AGENTS.md`. An app’s spec binds its Mission using `{"file":"AGENTS.md"}` and any additional Session Rules using `{"file":"session/AGENTS.md"}`. Shared Vision takes precedence when present, and the app’s rules follow the shared rules. Workers receive their assigned project Mission. Change the instructions for your own project or app in your selected repository. The authoring command retains the resolved configuration and emits editable app source beside it.

A project’s `entry/AGENTS.md` owns its interactive entry instructions. When the service role has a distinct body, it uses `service/AGENTS.md`. The library record retains its selectors, dependencies and role bindings. Each worker resolves its service assignment without performing an area opening.
