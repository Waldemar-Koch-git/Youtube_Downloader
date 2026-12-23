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


def ffmpeg():
    """static-ffmpeg provides matching builds for all four platforms."""
    code = ('import sys; sys.path.insert(0, sys.argv[2]); from ytd import tools; '
            'print("\\n".join(tools.fetch_static_ffmpeg(sys.argv[1])))')
    with tempfile.TemporaryDirectory() as tmp:
        out = subprocess.run([sys.executable, '-I', '-B', '-c', code, tmp, str(ROOT / 'backend')], check=True,
                             capture_output=True, text=True).stdout.strip().splitlines()[-2:]
        for source, name in zip(out, ('ffmpeg', 'ffprobe')):
            shutil.copy2(source, TOOLS / (name + EXE))
            (TOOLS / (name + EXE)).chmod(0o755)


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
