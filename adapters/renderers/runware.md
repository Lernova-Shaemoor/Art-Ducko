Art Ducko Runware image transport

The host supplies Runware separately. Boot, renderer status, native selection
and ordinary project work need no Runware connection. An explicit selection,
model discovery or authorized image request can use the host's Runware
capability. Bind the actual Runware integration by provider identity. On Work
its operations are list_models, render_image and read_image. If supplied as a
native Skill, follow its supported host interface. An absent connection,
unsupported host operation or failed authentication affects this route alone.

DISCOVERY AND SELECTION
Use read-only list_models for explicit discovery or validation. Check
reachability, authentication, available presets and the render tool's actual
accepted model IDs. Use the requested preset, a retained verified choice or
the provider's reported default. Reject an unavailable choice and keep the
previous session selection. Report the exact preset and its reference
requirements. Model listing and selection do not authorize a paid call.

IMAGE REQUEST
1. Follow the active project's composition, source roles, output checks and
spending rules. Use the authorized number of outputs. Inspect the concrete
references. Match the request to the selected preset's reference count,
prompt limits, dimensions and supported options before submitting anything.
The default Qwen Edit 2511 needs one to three references. If the request has
none, explain the mismatch and let the user choose a text-capable preset.
Do not change models or providers automatically.
2. Pass the exact composed prompt and verified ordered reference files using
Runware's current schema. On Work use supported absolute paths to PNG, JPEG
or WebP files within the exposed size limits. Omit unsupported controls.
If a required property cannot be represented, identify it before dispatch.
When retention is enabled, capture and read back the exact planned call first.
3. Submit render_image once per explicitly authorized output. On failure,
keep the prior operands and receipts. Report the observed failure. If the
acknowledgement is uncertain, do not resubmit or change payer, preset or route.

DELIVERY AND BINDINGS
Check the returned image_model, artifact file_name, mime_type, byte_count and
SHA-256. Retain taskUUID and imageUUID when supplied. For inline image bytes,
verify the receipt and display the returned image. For a file result, use
read_image with the returned file_name, starting at offset 0. Check contiguous
offsets, name, type and total size. Decode each chunk separately, follow
next_offset until null, and verify the assembled size, format and digest.
Deliver the verified image through the host and apply the active project's
binding rules. If retrieval is unavailable, report the verified result link
and delivery limitation. Never generate another image to recover a display.
