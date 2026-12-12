# Art Ducko reference

Use the installed app’s Help for its exact operations. Ask for the current area’s menu, then ask “What does this take and return?” A workflow may coordinate several project skills. Project library groups make related skills easier to find. Photobooths has its own flat profile menu.

## Installed projects and services

Choose a project for its published guide. In the installed app, ask for Help with a named operation to read its current procedure and dependencies. The project determines which commands appear in its menu.

| Project | Where to use it | What it does |
| --- | --- | --- |
| [Studio](https://github.com/Lernova-Shaemoor/Art-Ducko/blob/art-ducko-1.1.1/projects/studio/GUIDE.md) | Studio area | Make and revise visual work with Iris. |
| [Lounge](https://github.com/Lernova-Shaemoor/Art-Ducko/blob/art-ducko-1.1.1/projects/lounge/GUIDE.md) | Studio area | Discuss an idea with ICARUS and the resident cast. |
| [Photobooths](https://github.com/Lernova-Shaemoor/Art-Ducko/blob/art-ducko-1.1.1/projects/photobooths/GUIDE.md) | Photobooths area | Select a booth and submit a photo to Nika. |
| [Milton](https://github.com/Lernova-Shaemoor/Art-Ducko/blob/art-ducko-1.2.0/projects/milton/GUIDE.md) | System Builder area | Build a project, compose an app or request a technical review. |
| [SCOPEFIT](https://github.com/Lernova-Shaemoor/Art-Ducko/blob/art-ducko-1.1.1/projects/scopefit/GUIDE.md) | Studio service | Compare alternatives within a defined field. |
| [Prompt Retention](https://github.com/Lernova-Shaemoor/Art-Ducko/blob/art-ducko-1.1.1/projects/prompt-retention/GUIDE.md) | Studio service | Return retained evidence from a particular image attempt. |
| [Librarian](https://github.com/Lernova-Shaemoor/Art-Ducko/blob/art-ducko-1.1.1/projects/librarian/GUIDE.md) | Studio service | File, find or return an artifact in an authorized destination. |
| [Bradley](https://github.com/Lernova-Shaemoor/Art-Ducko/blob/art-ducko-1.1.1/projects/bradley/GUIDE.md) | System Builder service | Review a specified pull request and identify the exact revision. |

## Skills and workflows

The examples below follow the project’s own activities. Each project guide above leads into its context. Use the linked published interface to browse the complete set of commands, aliases and workflow handles for this release. Use installed Help to look up an operation in your own copy.

| Project | Example inputs and results | Published interface |
| --- | --- | --- |
| Studio | Give a finished cover to `!make-spread` for an interior spread. A painting workflow proceeds from preparation through review. | [Browse Studio](https://github.com/Lernova-Shaemoor/Art-Ducko/blob/art-ducko-1.1.1/projects/studio/interface.json) |
| Lounge | Bring a work in progress to a critique or two conflicting proposals to a debate. | [Browse Lounge](https://github.com/Lernova-Shaemoor/Art-Ducko/blob/art-ducko-1.1.1/projects/lounge/interface.json) |
| Photobooths | The booth workflow takes a sitting through profile selection, instruction, rendering and conformance review. | [Browse Photobooths](https://github.com/Lernova-Shaemoor/Art-Ducko/blob/art-ducko-1.1.1/projects/photobooths/interface.json) |
| Milton | Bring an artifact to `!check-artifact` for findings. The project and app authoring workflows turn an approved design into source. | [Browse Milton](https://github.com/Lernova-Shaemoor/Art-Ducko/blob/art-ducko-1.2.0/projects/milton/interface.json) |
| SCOPEFIT | Define the field and supply evidence to compare alternatives. | [Browse SCOPEFIT](https://github.com/Lernova-Shaemoor/Art-Ducko/blob/art-ducko-1.1.1/projects/scopefit/interface.json) |
| Prompt Retention | Identify the image attempt to retrieve its retained prompt evidence. | [Browse Prompt Retention](https://github.com/Lernova-Shaemoor/Art-Ducko/blob/art-ducko-1.1.1/projects/prompt-retention/interface.json) |
| Librarian | Identify the artifact and authorized source or destination for a custody operation. | [Browse Librarian](https://github.com/Lernova-Shaemoor/Art-Ducko/blob/art-ducko-1.1.1/projects/librarian/interface.json) |
| Bradley | Supply a PR to `!check-pr` for a revision-bound verdict. | [Browse Bradley](https://github.com/Lernova-Shaemoor/Art-Ducko/blob/art-ducko-1.1.1/projects/bradley/interface.json) |

## Style handling

Use `@merge` to combine compatible source rendering with the selected style. Use `@replace` to use the chosen style while keeping the subject and composition. Use `@none` to retain source rendering. Ask Iris to clarify if that choice conflicts with an explicit style.

[Studio styles and logics](#studio-visual-catalogue) · [The eight booth profiles](photobooths.md) · [Framework terms](art-ducko-system.md)

## Shared handoffs

In 1.1.1 an interactive chat can invoke these operations directly. They are available through contextual Help. A destination, authorized access and your direction determine whether a handoff can actually be sent.

| Operation | What to provide | What you receive |
| --- | --- | --- |
| `!check-handoff` | An issue or handoff to inspect | The request, evidence and next action |
| `!make-handoff-brief` | Recipient, task and relevant evidence | A brief, and a destination receipt when sent |
| `!make-handoff-response` | An existing handoff and the result | A response for the originating thread |
| `!make-specialist-request` | Specialist, task and relevant materials | The specialist’s result or the exact blocker |

Ask Librarian separately when you want to file an artifact. A handoff transfers the scoped information needed for a task.

## Studio visual catalogue

Studio 1.1.1 includes 31 styles and 15 logics. Use a selector to choose a definition. Saved historical aliases still select the same definitions.

| Preferred selector | Purpose | Other supported selectors |
| --- | --- | --- |
| %drw_graphitesketch | Drawing — Graphite Sketch. Monochrome graphite construction sketch on open paper. | `%graph`, `%style_graphite_sketch`, `%graphite` |
| %drw_gessopencil | Drawing — Gesso Pencil. Preparatory graphite or graphite-brown drawing on a gesso painting surface. | `%gpen`, `%style_gesso_pencil`, `%gesso_pencil` |
| %gfx_newflatink | Graphic — New Flat Ink. Clean contour-and-fill illustration with warm print-like ink-on-paper character. | `%nfi`, `%style_new_flat_ink`, `%new_flat_ink` |
| %gfx_vaporshape | Graphic — Vapor Shape. Clean contour-and-fill illustration with warm print-like fields and shape-built luminous diffusion. | `%vsi`, `%style_vapor_shape_ink`, `%vapor_shape_ink` |
| %pnt_baroqueoil | Painting — Baroque Oil. Material-driven baroque oil painting built from mass, layered pigment, and controlled realism. | `%baroq`, `%style_baroque_oil`, `%oil_baroque` |
| %pho_camerareal | Photography — Camera Real. Camera-real photographic rendering governed by plausible optical capture. | `%photo`, `%style_photo_real` |
| %gfx_cleantoon | Graphic — Clean Toon. Flat-color cartoon illustration with a strict clean graphic finish. | `%cltn`, `%style_clean_toon`, `%cleantoon`, `%basic_toon`, `%flattoon` |
| %pnt_ateliersable | Painting — Atelier Sable. Silk-glazed baroque oil painting under restrained neoclassical discipline. | `%sable`, `%style_atelier_sable`, `%atelier_sable` |
| %pnt_atelierargent | Painting — Atelier Argent. Silk-glazed neoclassical baroque oil painting with pale warm-silver radiance. | `%argen`, `%style_atelier_argent`, `%atelier_argent` |
| %gfx_comicflatink | Graphic — Comic Flat Ink. Clean sequential comic illustration built from line and flat color. | `%comic`, `%style_comic_flat_ink`, `%og_comic`, `%legacy_comic` |
| %drw_colorstudy | Drawing — Color Study. Quiet preparatory colored-pencil and graphite-brown sketch on warm light paper. | `%pcs`, `%style_preparatory_color_sketch` |
| %ink_blackline | Ink — Black Line. Monochrome black-ink illustration on a light paper-like ground. | `%ink`, `%style_black_ink_line`, `%inkline` |
| %gfx_castingscan | Graphic — Casting Scan. Semi-real illustrated casting-preview rendering between finished color study and photography. | `%cscan`, `%style_casting_scan`, `%casting_scan` |
| %gfx_promoflatink | Graphic — Promo Flat Ink. Polished promotional flat-ink illustration with modern key-art clarity. | `%pfi`, `%style_promo_flat_ink`, `%promo_flat_ink` |
| %pnt_orpenoil | Painting — Orpen Oil. Loose early-modern oil study built from broad matte pigment masses and observational economy. | `%orpen`, `%style_orpen_oil`, `%orpen_oil` |
| %ink_calligraphicmarker | Ink — Calligraphic Marker. Layered ink-and-marker illustration built from colored chisel-tip calligraphic marks. | `%cmi`, `%style_calligraphic_marker_ink` |
| %pnt_toonoil | Painting — Toon Oil. Silk-glazed oil illustration with strong graphic readability and quiet painterly atmosphere. | `%toil`, `%style_toon_oil`, `%toon_oil`, `%acg` |
| %ink_inkwash | Ink — Ink Wash. Warm paper-based ink-and-color illustration with transparent watercolor character. | `%iwash`, `%style_ink_watercolor_hierarchy` |
| %drw_coloredgraphite | Drawing — Colored Graphite. Colored-graphite study rendering on open paper. | `%avel`, `%style_colored_graphite`, `%avelune` |
| %gfx_softprint | Graphic — Softprint. Warm paper-based limited-palette spot-color illustration. | `%sprnt`, `%style_softprint`, `%softprint` |
| %pho_silverprint | Photography — Silver Print. Monochrome photographic rendering with a materially printed vintage silver-print response. | `%silver`, `%style_vintage_silver_print`, `%vintage_silver_print` |
| %gfx_glazecel | Graphic — Glaze Cel. Polished illustration combining cel-like graphic separation with smooth glazed tonal modeling. | `%gcel`, `%style_glaze_cel`, `%glaze_cel` |
| %gfx_comichalftone | Graphic — Comic Halftone. Printed period-comic illustration built from black line art, discrete flat color separations, and mechanically patterned halftone tone. | `%pch`, `%style_period_comic_halftone` |
| %pho_experimentalsilver | Photography — Experimental Silver. Experimental early-20th-century monochrome photography with materially plausible silver-print and darkroom character. | `%manray`, `%style_man_ray_experimental_silver` |
| %pho_surrealdarkroom | Photography — Surreal Darkroom. Experimental gelatin-silver photographic rendering in which believable optical capture remains the base and at least one consequential darkroom event materially destabilizes how an important depicted form is perceived. | `%sdark`, `%style_surreal_darkroom`, `%mr3`, `%style_surreal_darkroom_intervention` |
| %pnt_brushednaturalism | Painting — Brushed Naturalism. Opaque, oil-like naturalist painting on textured canvas, combining softly modeled focal passages with openly brushed supporting passages. | `%brnat`, `%style_brushed_naturalism` |
| %pnt_impastorelief | Painting — Impasto Relief. Construct the image as a materially convincing impasto oil painting, with forms represented through applied pigment rather than photographic surfaces or simulated paint filters. | `%impast`, `%style_impasto_relief`, `%impasto` |
| %pnt_watercolor | Painting — Watercolor. Transparent watercolor on absorbent paper, with luminous forms built from water-carried pigment and reserved paper. | `%wcol` |
| %drw_charcoal | Drawing — Charcoal. Tonal monochrome charcoal drawing built by depositing, blending and lifting dry carbon on toothed paper. | `%char` |
| %gfx_cinematicanime | Graphic — Cinematic Anime. Premium cinematic digital illustration combining anime-inspired graphic clarity with realistic surface rendering. | `%cinar`, `%style_cinematic_anime_realism` |
| %pho_snapshot | Photography — Snapshot. Render as a quick handheld photograph with ordinary automatic exposure and autofocus. Favor moderate to broad depth of field where the light and capture distance support it. | `%snap`, `%style_everyday_snapshot` |
| #ill_toon | Illustration — Toon. Rebuild applicable content through simplified cartoon construction while preserving recognition-bearing relationships. | `#toon`, `#logic_toon`, `#toon_logic` |
| #mat_doll | Material — Doll. Rebuild applicable figures, characters, or objects through polished collectible-doll construction. | `#doll`, `#logic_doll`, `#doll_logic` |
| #str_sketch | Structural — Sketch. Resolve content as a conservative structural study that exposes major construction without redesigning the depicted thing. | `#skch`, `#logic_structural_sketch`, `#sketch_logic` |
| #str_externalform | Structural — External Form. Resolve applicable figures and organic subjects as continuous external form with coherent mass transitions and restrained articulation. | `#form`, `#logic_external_form`, `#form_logic` |
| #ill_cleantoon | Illustration — Clean Toon. Rebuild applicable content through strict symbolic clean-cartoon construction. | `#cton`, `#logic_clean_toon`, `#cleantoon_logic` |
| #str_selectivedetail | Structural — Selective Detail. Distribute structural description unevenly according to recognition, narrative, and visual importance. | `#sdet`, `#logic_selective_detail`, `#painterly` |
| #ill_elegant | Illustration — Elegant. Use elegant illustrative simplification grounded in coherent readable form. | `#eleg`, `#logic_elegant_illustrative` |
| #mat_calciticmarble | Material — Calcitic Marble. Reconstruct applicable depicted forms as carved calcitic-marble objects with mass-bearing planar transitions. | `#cmar`, `#logic_calcitic_marble` |
| #mat_fruitbody | Material — Fruit Body. Rebuild applicable depicted forms as assembled fruit-body structures while preserving recognition-bearing relationships. | `#fruit`, `#logic_fruit_body`, `#fruity` |
| #fig_naturalhumanform | Figure — Natural Human Form. When adult human form occurs, construct it through ordinary anatomical relationships, continuous body mass, gravity, compression, weight, and physically coherent attachment. | `#nhform`, `#logic_natural_human_form`, `#natural_human_form` |
| #fig_idealized | Figure — Idealized. When adult human figures occur, construct them through deliberately idealized illustrative anatomy that remains articulated, weight-bearing, and structurally legible. | `#ideal`, `#logic_idealized_figure`, `#idealized_figure` |
| #mat_hardwarebody | Material — Hardware Body. Rebuild applicable depicted forms through an assembled hardware-store construction system, with their structure arising from the relationships among discrete fasteners, metal stock, joints, and mechanical fittings. | `#hbody`, `#logic_hardware_body` |
| #str_identityorganic | Structural — Identity Organic. Build subjects as coherent three-dimensional forms with believable structural continuity and articulation. | `#idorg`, `#logic_identity_faithful_organic` |
| #str_physical | Structural — Physical. Build each subject from a coherent internal structure outward. Resolve living forms through connected support, joints, and tissues. Resolve inorganic forms through load-bearing parts, functional joints, and material thickness. | `#phys`, `#logic_physical_realization` |
| #mat_peach | Material — Peach. Build the subject as a coherent, articulated body with continuous living peach skin over its established exterior forms. | `#peach`, `#logic_continuous_peach_skin` |

[Studio and its image bindings](studio.md) · [Booth profiles](photobooths.md) · [System Builder](system-builder.md)
