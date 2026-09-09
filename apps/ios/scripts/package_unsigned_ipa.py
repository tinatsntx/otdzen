"""Package a verified unsigned arm64 device app for an external signing service."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import plistlib
import stat
import subprocess
import zipfile


def package(app: Path, output: Path) -> dict:
    app = app.resolve(strict=True)
    output = output.resolve()
    info = plistlib.loads((app / 'Info.plist').read_bytes())
    if info.get('CFBundleIdentifier') != 'app.otdzen.ios':
        raise ValueError('Unexpected app bundle identifier')
    if info.get('CFBundleSupportedPlatforms') != ['iPhoneOS']:
        raise ValueError('Only a physical iPhone build can be packaged')
    if not info.get('NSFaceIDUsageDescription'):
        raise ValueError('The Face ID usage description is required')
    executable = app / info['CFBundleExecutable']
    if not executable.is_file() or not os.access(executable, os.X_OK):
        raise ValueError('The app executable is missing or not executable')
    archs = subprocess.check_output(['xcrun', 'lipo', '-archs', str(executable)], text=True).strip()
    if archs != 'arm64':
        raise ValueError(f'Expected arm64 device executable, got {archs}')
    platform = subprocess.check_output(['xcrun', 'vtool', '-show-build', str(executable)], text=True)
    if 'platform IOS\n' not in platform or 'IOSSIMULATOR' in platform:
        raise ValueError('Executable must target iOS devices, not Simulator')
    for path in app.rglob('*'):
        if path.name in {'_CodeSignature', 'embedded.mobileprovision'}:
            raise ValueError('The app must not contain a signature or provisioning profile')
        if path.is_symlink():
            raise ValueError('Unexpected symbolic link in app bundle')
    signature = subprocess.run(['codesign', '-d', str(app)], capture_output=True, text=True)
    if signature.returncode == 0:
        raise ValueError('The app executable is already signed')
    if 'not signed at all' not in signature.stderr:
        raise ValueError('Unable to confirm that the app is unsigned')
    if b'x-otdzen-buyer-id' in executable.read_bytes():
        raise ValueError('Debug buyer identity header found in release executable')

    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(app.rglob('*')):
            if path.is_file():
                archive.write(path, Path('Payload') / app.name / path.relative_to(app))
    with zipfile.ZipFile(output) as archive:
        if archive.testzip() is not None:
            raise ValueError('IPA ZIP integrity check failed')
        binary = archive.getinfo(f'Payload/{app.name}/{executable.name}')
        if not stat.S_IMODE(binary.external_attr >> 16) & 0o111:
            raise ValueError('Executable permissions were not preserved in IPA')
        if any(not name.startswith(f'Payload/{app.name}/') for name in archive.namelist()):
            raise ValueError('IPA contains unexpected top-level files')

    digest = hashlib.sha256(output.read_bytes()).hexdigest()
    output.with_suffix(output.suffix + '.sha256').write_text(f'{digest}  {output.name}\n')
    metadata = {
        'bundle_id': info['CFBundleIdentifier'],
        'version': info['CFBundleShortVersionString'],
        'build': info['CFBundleVersion'],
        'minimum_ios': info['MinimumOSVersion'],
        'platform': 'iPhoneOS', 'architecture': archs, 'signed': False,
        'source_commit': os.environ.get('GITHUB_SHA') or subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip(),
        'source': 'GitHub Actions' if os.environ.get('GITHUB_ACTIONS') == 'true' else 'Local build',
        'api_url': 'https://api.otdzen.app',
        'sha256': digest,
        'size_bytes': output.stat().st_size,
    }
    (output.parent / 'build-info.json').write_text(json.dumps(metadata, indent=2) + '\n')
    return metadata


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--app', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(package(args.app, args.output), indent=2))
