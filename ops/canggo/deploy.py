#!/usr/bin/python3
"""Installed by the administrator, not by CI. Receives only this service's releases."""
import fcntl
import os
import re
import subprocess as sp
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path('/opt/librechat')
OVERRIDE = ROOT / 'docker-compose.override.yaml'
IMAGE = 'ghcr.io/cang-yang/librechat'
LEGACY = {
    '/app/client/dist', '/app/api/server/services/Endpoints/agents/build.js',
    '/app/api/app/clients/tools/structured/OpenAIImageTools.js',
    '/app/api/server/controllers/agents/callbacks.js',
    '/app/node_modules/@librechat/agents/dist/cjs/tools/search/search.cjs',
    '/app/node_modules/@librechat/agents/dist/cjs/tools/search/tool.cjs',
}


def modified(original, image):
    # Preserve Compose custom tags, comments, environment and unrelated services verbatim.
    lines = original.splitlines(keepends=True)
    start = lines.index('  api:\n') + 1
    stop = next((i for i in range(start, len(lines)) if re.match(r'^(?:  \S|\S)', lines[i])), len(lines))
    svc = lines[start:stop]
    images = [i for i, s in enumerate(svc) if s.startswith('    image: ')]
    if len(images) != 1:
        raise ValueError('unrecognized API service')
    svc[images[0]] = f'    image: {image}\n'
    def retained(s):
        entry = s.strip().removeprefix('- ').strip('"\'')
        return not any(entry.endswith(':' + p + ':ro') for p in LEGACY)
    return ''.join(lines[:start] + [s for s in svc if retained(s)] + lines[stop:])


def write(path, text):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode='w') as f:
        os.fchmod(f.fileno(), 0o600)
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, path)


def run(*cmd, timeout=150, **kw):
    return sp.run(cmd, cwd=ROOT, check=True, timeout=timeout, **kw)


def read(*cmd):
    return run(*cmd, capture_output=True, text=True).stdout.strip()


def healthy(expected):
    for _ in range(45):
        try:
            if read('docker', 'inspect', '-f', '{{.Image}}', 'LibreChat') == expected:
                with urllib.request.urlopen('http://127.0.0.1:18086/health', timeout=3) as r:
                    if r.read(128).strip() == b'OK':
                        return True
        except (OSError, sp.SubprocessError):
            pass
        time.sleep(2)
    return False


def main():
    match = re.fullmatch(r'deploy (sha256:[a-f0-9]{64}) ([a-f0-9]{40})', os.environ.get('SSH_ORIGINAL_COMMAND', ''))
    if not match:
        raise SystemExit('Expected a release digest and git revision.')
    image, revision = IMAGE + '@' + match[1], match[2]
    with open('/var/lock/canggo-librechat-deploy.lock', 'a') as lock, tempfile.TemporaryDirectory() as cfg:
        fcntl.flock(lock, fcntl.LOCK_EX)
        token = sys.stdin.buffer.readline(2048).strip()
        if token:
            run('docker', '--config', cfg, 'login', 'ghcr.io', '-u', 'cang-yang', '--password-stdin',
                input=token, stdout=sp.DEVNULL)
        run('docker', '--config', cfg, 'pull', image, timeout=850)
        label = read('docker', 'image', 'inspect', '-f', '{{index .Config.Labels "org.opencontainers.image.revision"}}', image)
        if label != revision:
            raise SystemExit('Image revision mismatch')
        target = read('docker', 'image', 'inspect', '-f', '{{.Id}}', image)
        previous = read('docker', 'inspect', '-f', '{{.Image}}', 'LibreChat')
        original = OVERRIDE.read_text()
        updated = modified(original, image)
        if updated == original and healthy(target):
            return
        write(ROOT / f'docker-compose.override.before-{time.time_ns()}.yaml', original)
        try:
            write(OVERRIDE, updated)
            run('docker', 'compose', 'config', '--quiet')
            run('docker', 'compose', 'up', '-d', '--no-deps', '--pull', 'never', 'api')
            if not healthy(target):
                raise RuntimeError('Unhealthy release')
        except BaseException:
            write(OVERRIDE, original)
            run('docker', 'compose', 'up', '-d', '--no-deps', '--pull', 'never', 'api')
            if not healthy(previous):
                raise RuntimeError('Previous release did not recover')
            raise
        print('Healthy deployment:', revision, image, flush=True)


if __name__ == '__main__':
    main()
