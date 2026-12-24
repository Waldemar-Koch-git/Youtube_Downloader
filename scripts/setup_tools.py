"""Second setup stage, run by the bundled Python: packages, FFmpeg, Node.js."""
import hashlib
import io
import platform
import shutil
import ssl
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / 'tools'
EXE = '.exe' if sys.platform == 'win32' else ''
VERSIONS = dict(line.split('=', 1) for line in
                (ROOT / 'versions.env').read_text(encoding='utf-8').splitlines() if '=' in line)


def pip_install():
    """Install the packages from requirements.txt."""
    subprocess.run([sys.executable, '-I', '-m', 'pip', 'install', '--upgrade',
                    '--only-binary=:all:', '--disable-pip-version-check',
                    '--no-warn-script-location', '-r', str(ROOT / 'requirements.txt')], check=True)
    # Not needed since 6.1.0; a python/ folder from an older setup would still ship it.
    subprocess.run([sys.executable, '-I', '-m', 'pip', 'uninstall', '-y', '-qq', '--disable-pip-version-check',
                    'static-ffmpeg'], check=True)


def ffmpeg():
    """Own minimal build from vendor/ffmpeg/; built from source on Linux/macOS if missing."""
    system = {'win32': 'windows', 'darwin': 'macos'}.get(sys.platform, 'linux')
    arch = 'arm64' if platform.machine().lower() in ('arm64', 'aarch64') else 'x64'
    target = f'{system}-{arch}'
    vendor = ROOT / 'vendor' / 'ffmpeg' / target
    stamp = vendor / 'BUILD'
    if not ((vendor / ('ffmpeg' + EXE)).is_file() and stamp.is_file()
            and stamp.read_text().strip() == VERSIONS['FFMPEG_BUILD']):
        if system == 'windows':
            raise SystemExit(f'[ERROR] {vendor} is missing or outdated. Take it from the CI artifact '
                             '"ffmpeg-windows-x64" or run: bash scripts/build_ffmpeg.sh windows-x64 (Linux/WSL)')
        subprocess.run(['bash', str(ROOT / 'scripts' / 'build_ffmpeg.sh'), target], check=True)
    shutil.copy2(vendor / ('ffmpeg' + EXE), TOOLS / ('ffmpeg' + EXE))
    (TOOLS / ('ffmpeg' + EXE)).chmod(0o755)
    for licence in vendor.glob('LICENSE-*.txt'):
        shutil.copy2(licence, TOOLS / licence.name)
    (TOOLS / ('ffprobe' + EXE)).unlink(missing_ok=True)   # left over from 6.0.2 and older


def fetch(url):
    """Download a URL, verifying TLS with the certifi certificates."""
    import certifi   # installed by pip_install()
    context = ssl.create_default_context(cafile=certifi.where())
    with urllib.request.urlopen(url, context=context, timeout=120) as response:
        return response.read()


def node():
    """Download Node.js in the version from versions.env and verify its checksum."""
    version = VERSIONS['NODE_VERSION']
    target = TOOLS / ('node' + EXE)
    if target.is_file():
        have = subprocess.run([str(target), '--version'], capture_output=True, text=True).stdout.strip()
        if have == f'v{version}':
            return
    system = {'win32': 'win', 'darwin': 'darwin'}.get(sys.platform, 'linux')
    arch = 'arm64' if platform.machine().lower() in ('arm64', 'aarch64') else 'x64'
    folder = f'node-v{version}-{system}-{arch}'
    name = folder + ('.zip' if system == 'win' else '.tar.gz')
    base = f'https://nodejs.org/dist/v{version}/'
    data = fetch(base + name)
    sums = dict(line.split()[::-1] for line in fetch(base + 'SHASUMS256.txt').decode().splitlines())
    if hashlib.sha256(data).hexdigest() != sums[name]:
        raise SystemExit('[ERROR] Checksum mismatch for Node.js')
    if system == 'win':
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            target.write_bytes(archive.read(f'{folder}/node.exe'))
            (TOOLS / 'LICENSE-node.txt').write_bytes(archive.read(f'{folder}/LICENSE'))
    else:
        with tarfile.open(fileobj=io.BytesIO(data)) as archive:
            target.write_bytes(archive.extractfile(f'{folder}/bin/node').read())
            (TOOLS / 'LICENSE-node.txt').write_bytes(archive.extractfile(f'{folder}/LICENSE').read())
    target.chmod(0o755)


if __name__ == '__main__':
    TOOLS.mkdir(exist_ok=True)
    for label, step in (('Python packages', pip_install), ('FFmpeg', ffmpeg), ('Node.js', node)):
        print(f'[ACTION] {label}...', flush=True)
        step()
        print(f'[OK] {label}', flush=True)
    print('[DONE] Setup completed.')
