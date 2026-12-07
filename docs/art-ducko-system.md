# Art Ducko System

Art Ducko System (ADS) lets people build projects they can use in conversation. A project defines a purpose, the operations it can perform and what counts as a result. Studio applies this framework to visual art. A project that checks a line of verse can use the same framework.

An app brings projects together. An **area** is a project you enter and work in directly. A **service** supplies a specific operation to its caller. Milton can compose projects in either role or both. The active app determines which roles are installed.

A skill performs a bounded action. A workflow coordinates steps. A definition gives a skill reusable direction, such as a style for rendering an image or a logic for constructing its subject. Projects decide what they support. You can author extensions for your projects and ask Milton to compose a new one when it has its own purpose. An extension made by the product team has the same standing as one you create. An official release identifies what the publisher chose to distribute.

## What the host supplies

ADS reads the installed package and defines an app’s roles, operations and required inputs. The host supplies the conversation, image tools, file access and connected accounts. A booth needs a host that can receive a photo and return an image. Milton needs authorized repository access before he can write source. If an operation cannot run on the current host, the app explains which capability is missing.

[Published host setup](https://github.com/Lernova-Shaemoor/Art-Ducko/blob/art-ducko-1.1.0/docs/hosts/setup.md) · [Published architecture guide](https://github.com/Lernova-Shaemoor/Art-Ducko/blob/art-ducko-1.1.0/docs/architecture.md)

[Choose an app](art-ducko.md) · [Build with Milton](system-builder.md) · [Look up a term](reference.md)
