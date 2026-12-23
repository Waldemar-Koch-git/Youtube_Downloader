"""Checks a built package: start its backend and require all bundled versions.
Usage (with the package's Python):  python -I smoke.py <folder containing backend/>
"""
import json
import os
import subprocess
import sys
import tempfile

root = os.path.abspath(sys.argv[1])
# Temporary data folder, so no user settings are touched.
with tempfile.TemporaryDirectory() as data:
    proc = subprocess.Popen(
        [sys.executable, '-I', '-B', '-u', '-X', 'utf8', os.path.join(root, 'backend', 'worker.py')],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding='utf-8',
        env={**os.environ, 'YTD_APP_ROOT': root, 'YTD_DATA_DIR': data})
    proc.stdin.write('{"cmd":"init"}\n')
    proc.stdin.flush()
    for line in proc.stdout:
        message = json.loads(line)
        if message['event'] == 'versions':
            break
    else:
        sys.exit('backend ended without reporting versions')
    proc.communicate('{"cmd":"shutdown"}\n', timeout=30)
print(message['versions'])
missing = [name for name, value in message['versions'].items() if value == '-']
sys.exit(f'missing: {missing}' if missing else 0)
