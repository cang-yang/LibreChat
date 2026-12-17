"""Live retrieval checks against the private gateway. No LLM chat or private prompts."""
import asyncio
import json
import os
import time
from urllib.parse import urlsplit

import httpx


CASES = [
    ('docs.python.org', 'dict.popitem LIFO'),
    ('developer.mozilla.org', 'Array findLast javascript'),
    ('docs.docker.com', 'compose healthcheck'),
    ('git-scm.com', 'git log format'),
    ('librechat.ai', 'web search providers'),
    ('github.com/LibreChat-AI/LibreChat', 'LibreChat package.json'),
    ('github.com/searxng/searxng/issues', 'brave search'),
    ('docs.github.com', 'workflow concurrency actions'),
    ('nodejs.org', 'node fs readFile'),
    ('sqlite.org', 'write ahead logging'),
    ('reddit.com/r/dyinglight2', 'Dying Light 2 high stakes lost weapons bag'),
    ('steamcommunity.com/app/534380/discussions/', 'High Stakes lost bag second death'),
    ('tieba.baidu.com', '消逝的光芒2 弧状太刀 切切 哪个好'),
    ('bilibili.com', '消逝的光芒2 冬日传说'),
    ('dyinglightgame.com', 'Dying Light 2 High Stakes'),
    ('steamcommunity.com/app/534380/discussions/', 'Skoll axe throw'),
    ('tieba.baidu.com', '消逝的光芒2 高危模式 背包'),
    ('reddit.com/r/dyinglight', 'Enso Katana'),
    ('bilibili.com', '日月同错 白小小'),
    ('ac.qq.com', '日月同错'),
    ('dpm.org.cn', '故宫博物院 开放时间'),
    ('moe.gov.cn', '全国硕士研究生招生考试'),
    ('gov.cn', '节假日安排'),
    ('chsi.com.cn', '考研 初试'),
    ('amap.com', '苏州 东方之门'),
    ('nginx.org', 'proxy_read_timeout'),
    ('postgresql.org', 'jsonb operators'),
    ('redis.io', 'TTL command'),
    ('kubernetes.io', 'liveness readiness probes'),
    ('docs.python.org', 'asyncio TaskGroup'),
]


async def run():
    async with httpx.AsyncClient(base_url='http://127.0.0.1:8090', timeout=14, trust_env=False,
                                 headers={'X-API-Key': os.environ['SEARCH_SERVICE_TOKEN']}) as client:
        for repeat in range(3):
            for scope, topic in CASES:
                start = time.monotonic()
                data = {'round': repeat, 'topic': topic, 'scope': scope, 'local_only': True}
                try:
                    response = await client.get('/search', params={'q': f'site:{scope} {topic}',
                                                                'language': 'all', 'safesearch': 1, 'local_only': '1'})
                    response.raise_for_status()
                    rows = response.json()['results'][:8]
                    urls = [urlsplit(r['url']) for r in rows]
                    domain, _, path = scope.lower().rstrip('/').partition('/')
                    data['total'] = len(rows)
                    data['outside'] = sum(not (u.hostname and u.scheme in ('https', 'http')
                        and (u.hostname == domain or u.hostname.endswith('.' + domain))
                        and (not path or (u.path.lower().rstrip('/') + '/').startswith('/' + path + '/')))
                        for u in urls)
                    data['titles'] = [r.get('title', '')[:100] for r in rows[:3]]
                except (ValueError, KeyError, httpx.HTTPError) as exc:
                    data['error'] = type(exc).__name__
                print(json.dumps(dict(data, seconds=round(time.monotonic()-start, 2)), ensure_ascii=False),
                      flush=True)
                await asyncio.sleep(1)


if __name__ == '__main__':
    asyncio.run(run())
