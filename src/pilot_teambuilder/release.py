"""One version contract for the UI, package metadata and release downloads."""

import json
from pathlib import Path
import plistlib
import zipfile

from . import __version__


def metadata():
    return {'application': 'Pilot-TeamBuilder', 'version': __version__,
            'platform': 'macOS', 'architecture': 'arm64', 'channel': 'preview'}


def archive_name():
    release = metadata()
    return '-'.join(release[k] for k in ('application', 'version', 'platform', 'architecture', 'channel')) + '.zip'


def verify_archive(path):
    """Fail a release if the download name, bundled version or manifest drifts."""
    path = Path(path)
    if path.name != archive_name():
        raise ValueError('Release filename does not match the application version.')
    with zipfile.ZipFile(path) as archive:
        info = plistlib.loads(archive.read('PilotTeamBuilder.app/Contents/Info.plist'))
        release = json.loads(archive.read('PilotTeamBuilder.app/Contents/Resources/VolumePilot-release.json'))
    if release != metadata() or info.get('VolumePilotVersion') != __version__:
        raise ValueError('Release manifest does not match the application version.')
    if info.get('CFBundleShortVersionString') != __version__ or info.get('CFBundleVersion') != __version__:
        raise ValueError('Bundle version does not match the application version.')
    return release
