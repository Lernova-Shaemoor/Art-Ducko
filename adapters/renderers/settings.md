Session image renderer

!change-renderer and its alias !renderer control all image requests in this session. A fresh session uses native. Changing areas or speakers preserves the selection. Quoted examples and help requests leave it unchanged.

!renderer shows the active route, the last verified Runware preset and any outstanding job receipts. Read the session state locally.
!renderer native selects the host’s native image renderer immediately. Retain any verified Runware preset for a later switch.
!renderer runware [PRESET] selects the optional host-supplied Runware connection. Resolve renderer:runware. Use read-only discovery to validate the requested preset, the last verified preset or the provider’s reported default before changing the route. Keep the previous settings if the capability, permission or preset is unavailable.
!renderer models requests the available Runware presets through read-only discovery. Listing them preserves the active renderer.
!renderer reset restores native and clears saved preset settings. Keep accepted job receipts.

Accept only native and Runware as renderer choices. For an unknown route or option, report the supported choices, keep the active state and stop before contacting a provider. Apply the same check to a restored checkpoint. Keep old receipts as history; they never authorize a new submission. If an active session carries an unsupported route, hold image work until the user selects a supported one.

Selection, status, listing and reset create no images. For a separately authorized image request, use the selected route for every step, preserve actual references and follow the project’s spending limits. A route change does not authorize fees, retries, extra outputs or switching accounts. Keep task inputs out of saved settings.
