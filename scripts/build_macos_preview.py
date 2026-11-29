"""Build an ad-hoc-signed Apple Silicon developer preview on a Mac."""

import platform
import json
import os
import shutil
import plistlib
import subprocess
import sys
import tempfile
from pathlib import Path

from pilot_teambuilder import __version__
from pilot_teambuilder.release import archive_name, metadata, verify_archive


def main():
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        raise SystemExit("Build this preview on an Apple Silicon Mac.")
    root = Path(__file__).resolve().parents[1]
    subprocess.run(
        [sys.executable, str(root / "scripts/build_face_helper.py")], check=True
    )
    with tempfile.TemporaryDirectory(prefix="teambuilder-build-") as temporary:
        temp = Path(temporary)
        launcher = temp / "launcher.py"
        launcher.write_text("from pilot_teambuilder.app import main\nmain()\n")
        subprocess.run(
            [
                sys.executable,
                "-m",
                "PyInstaller",
                "--noconfirm",
                "--clean",
                "--windowed",
                "--name",
                "PilotTeamBuilder",
                "--target-arch",
                "arm64",
                "--osx-bundle-identifier",
                "com.volumepilot.teambuilder.preview",
                "--collect-data",
                "pilot_teambuilder",
                "--add-binary",
                str(root / "bin/TeamFaceDetector") + ":bin",
                "--distpath",
                str(root / "dist"),
                "--workpath",
                str(temp / "work"),
                "--specpath",
                str(temp),
                str(launcher),
            ],
            check=True,
        )
    app = root / "dist/PilotTeamBuilder.app"
    executable = app / "Contents/MacOS/PilotTeamBuilder"
    if not list(app.rglob("row_counts.csv")) or not list(app.rglob("TeamFaceDetector")):
        raise SystemExit("Build is missing the row table or native face detector.")
    info_path = app / "Contents/Info.plist"
    with info_path.open("rb") as handle:
        info = plistlib.load(handle)
    info.update(
        CFBundleDisplayName="Pilot TeamBuilder",
        CFBundleShortVersionString=__version__,
        CFBundleVersion=__version__,
        VolumePilotVersion=__version__,
        NSHighResolutionCapable=True,
        LSMinimumSystemVersion="13.0",
    )
    with info_path.open("wb") as handle:
        plistlib.dump(info, handle)
    release_path = app / 'Contents/Resources/VolumePilot-release.json'
    release_path.write_text(json.dumps(metadata(), indent=2) + '\n', encoding='utf-8')
    subprocess.run(["codesign", "--force", "--sign", "-", str(app)], check=True)
    subprocess.run(["codesign", "--verify", "--deep", "--strict", str(app)], check=True)
    subprocess.run([str(executable), "--smoke-test"], check=True, timeout=45)
    archive = root / 'dist' / archive_name()
    subprocess.run(
        ["ditto", "-c", "-k", "--keepParent", str(app), str(archive)], check=True
    )
    verify_archive(archive)
    # The outer Actions ZIP has the same versioned name. Keep the distribution
    # under Package so extracting it cannot collide with the downloaded ZIP.
    download = root / 'dist' / ('Release-' + __version__)
    package = download / 'Package'
    package.mkdir(parents=True, exist_ok=True)
    shutil.copy2(archive, package / archive.name)
    (download / 'INSTALL.txt').write_text(
        f'Pilot TeamBuilder {__version__} - macOS Apple Silicon preview\n\n'
        f'1. Extract Package/{archive.name}.\n'
        '2. Quit the previous TeamBuilder and open the extracted PilotTeamBuilder.app.\n'
        f'3. Confirm {__version__} in the header and open your saved job.\n'
        '4. Check the preview, then use Start / apply settings when ready.\n'
        'Changed JPEG versions are delivered once; unchanged versions are not resent.\n', encoding='utf-8')
    if os.environ.get('GITHUB_OUTPUT'):
        with Path(os.environ['GITHUB_OUTPUT']).open('a', encoding='utf-8') as handle:
            handle.write(f'artifact_name={archive.stem}\nartifact_path={download.relative_to(root).as_posix()}\n')
    print(archive)


if __name__ == "__main__":
    main()
