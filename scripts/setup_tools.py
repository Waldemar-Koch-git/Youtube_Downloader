"""Second setup stage, run by the bundled Python: packages, FFmpeg, QuickJS."""
import platform
import shutil
import subprocess
import sys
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


def vendored(name, script, stamp_key, windows_hint):
    """Copy an own build from vendor/<name>/ to tools/; Linux/macOS build it if missing or outdated."""
    system = {'win32': 'windows', 'darwin': 'macos'}.get(sys.platform, 'linux')
    arch = 'arm64' if platform.machine().lower() in ('arm64', 'aarch64') else 'x64'
    target = f'{system}-{arch}'
    program = {'quickjs': 'qjs'}.get(name, name) + EXE
    vendor = ROOT / 'vendor' / name / target
    stamp = vendor / 'BUILD'
    if not ((vendor / program).is_file() and stamp.is_file()
            and stamp.read_text().strip() == VERSIONS[stamp_key]):
        if system == 'windows':
            raise SystemExit(f'[ERROR] {vendor} is missing or outdated. {windows_hint}')
        subprocess.run(['bash', str(ROOT / 'scripts' / script), target], check=True)
    shutil.copy2(vendor / program, TOOLS / program)
    (TOOLS / program).chmod(0o755)
    for licence in vendor.glob('LICENSE-*.txt'):
        shutil.copy2(licence, TOOLS / licence.name)


def ffmpeg():
    """Own minimal build of FFmpeg."""
    vendored('ffmpeg', 'build_ffmpeg.sh', 'FFMPEG_BUILD',
             'Take it from the CI artifact "ffmpeg-windows-x64" or run: '
             'bash scripts/build_ffmpeg.sh windows-x64 (Linux/WSL)')
    (TOOLS / ('ffprobe' + EXE)).unlink(missing_ok=True)   # left over from 6.0.2 and older


def quickjs():
    """JavaScript runtime for yt-dlp."""
    vendored('quickjs', 'build_quickjs.sh', 'QUICKJS_COMMIT',
             'Take it from the CI artifact "quickjs-windows-x64" or run: '
             'bash scripts/build_quickjs.sh windows-x64 (Linux/WSL)')
    for left_over in ('node' + EXE, 'LICENSE-node.txt'):   # from older setups
        (TOOLS / left_over).unlink(missing_ok=True)


if __name__ == '__main__':
    TOOLS.mkdir(exist_ok=True)
    for label, step in (('Python packages', pip_install), ('FFmpeg', ffmpeg), ('QuickJS', quickjs)):
        print(f'[ACTION] {label}...', flush=True)
        step()
        print(f'[OK] {label}', flush=True)
    print('[DONE] Setup completed.')
