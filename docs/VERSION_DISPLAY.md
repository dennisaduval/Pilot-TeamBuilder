# VolumePilot module version display convention

Every Pilot module should show its product name and actual package/build version
in a persistent header or footer, including offline operation and screenshots.
Use the application's build metadata as the source; do not maintain a second
hard-coded UI version. Preserve prerelease suffixes so developer previews cannot
be confused with event releases. Include the same value in the native window title
where applicable. Longer build/revision information can live in About/logs.

TeamBuilder implements this convention using `pilot_teambuilder.__version__` in
its header and native window title starting with 0.4.0.dev0. Applying the same
convention to Capture, PanoBuilder and HQ is a separate repository/release task;
this TeamBuilder change does not modify or rebuild those applications.

## Versioned downloads

Dennis confirmed the shared release naming convention in the VolumePilot General
Chat on 2026-11-29: `Pilot-{Application}-{Version}-{Platform}-{Architecture}-{Channel}.zip`.
Both the downloaded outer artifact and the enclosed distribution ZIP must include
the version shown in the UI. Internal application/folder names may stay stable.

TeamBuilder 0.14.0 produces `Pilot-TeamBuilder-0.14.0-macOS-arm64-preview.zip`.
The preview channel is explicit; the numeric version follows semantic versioning.
`pilot_teambuilder.__version__` supplies UI/window text, dynamic Python package
metadata, both bundle version fields and `VolumePilot-release.json`. The build
verifies the ZIP name and bundled values before publishing artifact metadata.
The Actions artifact name/path come from those verified build outputs rather than
an independent hard-coded workflow string. Unit tests reject drift in any field.
The outer ZIP contains INSTALL.txt and Package/<versioned distribution ZIP>, so
extracting identical outer/inner filenames cannot overwrite the downloaded file.
