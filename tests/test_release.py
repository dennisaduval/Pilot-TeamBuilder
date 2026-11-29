"""The downloaded ZIP must identify the version actually displayed in the app."""

import json
from pathlib import Path
import plistlib
import tempfile
import tomllib
import unittest
import zipfile

from pilot_teambuilder import __version__
from pilot_teambuilder.release import archive_name, metadata, verify_archive


class ReleaseTests(unittest.TestCase):
    def test_ui_package_and_download_share_one_version(self):
        project = tomllib.loads((Path(__file__).parents[1] / 'pyproject.toml').read_text())
        self.assertNotIn('version', project['project'])
        self.assertIn('version', project['project']['dynamic'])
        self.assertEqual(project['tool']['setuptools']['dynamic']['version']['attr'], 'pilot_teambuilder.__version__')
        self.assertEqual(archive_name(), f'Pilot-TeamBuilder-{__version__}-macOS-arm64-preview.zip')
        self.assertEqual(metadata()['version'], __version__)
        workflow = (Path(__file__).parents[1] / '.github/workflows/teambuilder.yml').read_text()
        self.assertIn('name: ${{ steps.mac_package.outputs.artifact_name }}', workflow)
        self.assertIn('path: ${{ steps.mac_package.outputs.artifact_path }}', workflow)

    def test_packaging_rejects_mismatched_filename_bundle_or_manifest(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for change in ('valid', 'filename', 'bundle', 'manifest'):
                with self.subTest(change=change):
                    target = root / (archive_name() if change != 'filename' else 'Pilot-TeamBuilder.zip')
                    info = {'CFBundleShortVersionString': __version__, 'CFBundleVersion': __version__, 'VolumePilotVersion': __version__}
                    release = metadata()
                    if change == 'bundle': info['CFBundleShortVersionString'] = '0.0.0'
                    if change == 'manifest': release['version'] = '0.0.0'
                    with zipfile.ZipFile(target, 'w') as z:
                        z.writestr('PilotTeamBuilder.app/Contents/Info.plist', plistlib.dumps(info))
                        z.writestr('PilotTeamBuilder.app/Contents/Resources/VolumePilot-release.json', json.dumps(release))
                    if change == 'valid':
                        self.assertEqual(verify_archive(target), metadata())
                    else:
                        with self.assertRaisesRegex(ValueError, 'version'):
                            verify_archive(target)


if __name__ == '__main__':
    unittest.main()
