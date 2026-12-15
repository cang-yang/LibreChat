"""Run from /opt/librechat after starting research services, before the API rollout."""
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import yaml


def write(path, body):
    with tempfile.NamedTemporaryFile(dir=path.parent, mode='w', delete=False) as f:
        f.write(body)
        shutil.copymode(path, f.name)
        stat = path.stat()
        os.chown(f.name, stat.st_uid, stat.st_gid)
    os.replace(f.name, path)


def configure():
    os.umask(0o077)
    conf = Path('librechat.yaml')
    override = Path('docker-compose.override.yaml')
    old = conf.read_text()
    original = override.read_text()
    match = re.search(r'(?ms)^webSearch:\n.*?(?=^[^\s#])', old)
    if not match or not Path('research/.env').is_file():
        raise RuntimeError('Missing search config or service environment')
    web = yaml.safe_load(match[0])['webSearch']
    if web.get('searxngInstanceUrl') not in ('http://librechat-searxng:8080', 'http://lc-discovery:8090',
                                            '${LC_RESEARCH_URL}'):
        raise RuntimeError('Unrecognized upstream, not overwriting')
    web.update(searxngInstanceUrl='${LC_RESEARCH_URL}', searxngApiKey='${SEARCH_SERVICE_TOKEN}',
               scraperProvider='firecrawl', firecrawlApiUrl='${LC_RESEARCH_URL}',
               firecrawlApiKey='${SEARCH_SERVICE_TOKEN}', firecrawlVersion='v2',
               scraperTimeout=12000)
    web['allowedAddresses'] = list(dict.fromkeys(web['allowedAddresses'] + ['lc-discovery:8090']))
    new = old[:match.start()] + yaml.safe_dump({'webSearch': web}, sort_keys=False) + old[match.end():]
    assert yaml.safe_load(new) == {**yaml.safe_load(old), 'webSearch': web}
    anchor = '      - ./codex-images/key.env\n'
    if original.count(anchor) != 1:
        raise RuntimeError('Check API env_file location')
    updated = original
    if './research/.env' not in updated:
        updated = updated.replace(anchor, anchor + '      - ./research/.env\n')
    if 'LC_RESEARCH_GATEWAY:' not in updated:
        updated = updated.replace('    environment:\n', '    environment:\n'
                                  '      LC_RESEARCH_GATEWAY: "true"\n'
                                  '      LC_NATIVE_SEARCH_MODELS: "New API/gpt-6.2-sol"\n', 1)
    updated = updated.replace('      LC_NATIVE_SEARCH_MODELS: "New API/gpt-6.2-sol"\n',
                              '      LC_NATIVE_SEARCH_MODELS: "New API/gpt-6.2-sol,New API/gpt-6.3-astra"\n')
    if 'LC_RESEARCH_URL:' not in updated:
        updated = updated.replace('    environment:\n', '    environment:\n'
                                  '      LC_RESEARCH_URL: "http://lc-discovery:8090"\n', 1)
    if updated == original and new == old:
        return
    backup = Path(tempfile.mkdtemp(prefix='before-search-', dir='.'))
    for path in (conf, override):
        shutil.copy2(path, backup)
    print('Backup:', backup)
    try:
        write(conf, new)
        write(override, updated)
        subprocess.run(['docker', 'compose', 'config', '--quiet'], check=True)
    except BaseException:
        write(conf, old)
        write(override, original)
        raise


if __name__ == '__main__':
    configure()
