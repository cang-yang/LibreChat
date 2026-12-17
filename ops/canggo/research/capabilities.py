"""Per-deployment model discovery. Only public fixtures are used in native probes."""
import asyncio
import json
import re
import time

import httpx


class Routes:
    def __init__(self, client, base, key, preferred):
        self.client = client
        self.base = base.rstrip('/')
        self.auth = {'Authorization': 'Bearer ' + key}
        self.preferred = tuple(dict.fromkeys(preferred))
        self.ids = None
        self.refresh_at = 0
        self.lock = asyncio.Lock()
        self.disabled = {}
        self.verified = {}
        self.probes = {}

    async def catalog(self):
        if time.monotonic() >= self.refresh_at:
            async with self.lock:
                if time.monotonic() >= self.refresh_at:
                    try:
                        async with asyncio.timeout(2):
                            response = await self.client.get(self.base + '/models', headers=self.auth)
                        response.raise_for_status()
                        ids = {row['id'] for row in response.json()['data'] if isinstance(row['id'], str)}
                    except (httpx.HTTPError, TimeoutError, KeyError, TypeError, ValueError):
                        self.refresh_at = time.monotonic() + 30
                    else:
                        self.verified = {k: v for k, v in self.verified.items() if k in ids}
                        self.ids = ids
                        self.refresh_at = time.monotonic() + 180
        return self.ids

    def available(self, kind, model):
        return (self.ids is None or model in self.ids) and time.monotonic() >= self.disabled.get((kind, model), 0)

    def pause(self, kind, model, exc):
        status = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else None
        ttl = 300 if status in (400, 403, 404, 422) else 45
        self.disabled[kind, model] = time.monotonic() + ttl
        if status == 404:
            self.refresh_at = 0
        print('route cooldown', kind, status or type(exc).__name__, ttl)

    async def research_candidates(self, selected):
        ids = await self.catalog()
        # Never turn an arbitrary catalog entry (image, embedding, etc.) into a text worker.
        allowed = selected in self.preferred or (
            selected and ids and selected in ids and self.text_model(selected))
        eligible = [selected] if allowed else []
        eligible.extend(self.preferred)
        if ids is not None:
            eligible.extend(sorted(m for m in ids if self.text_model(m)))
        return [m for m in dict.fromkeys(eligible) if self.available('text', m)]

    @staticmethod
    def text_model(model):
        return bool(re.fullmatch(r'gpt-\d+(?:\.\d+)?(?:-[a-z0-9]+)*', model)) and not re.search(
            'image|audio|realtime|embed|rerank|transcrib|tts|search|preview', model)

    async def native(self, model):
        if not self.text_model(model) or time.monotonic() < self.disabled.get(('hosted', model), 0):
            return False
        if self.refresh_at > time.monotonic() and not self.available('hosted', model):
            return False
        # Refresh active routes before expiry. A failed probe never extends the hard TTL.
        if self.verified.get(model, 0) > time.monotonic() + 900 and self.refresh_at > time.monotonic():
            return True
        if model not in self.probes and len(self.probes) < 2:
            self.probes[model] = asyncio.create_task(self.verify(model))
        # An unfamiliar model uses the local tool immediately instead of waiting for a probe.
        return self.verified.get(model, 0) > time.monotonic()

    async def verify(self, model):
        try:
            if model not in (await self.catalog() or set()):
                return
            if self.verified.get(model, 0) > time.monotonic() + 900:
                return
            body = {'model': model, 'store': False, 'stream': True,
                    'input': 'Use hosted web search to look up Python dict.get. Reply in one sentence citing docs.python.org.',
                    'tools': [{'type': 'web_search'}, {'type': 'function', 'name': 'web_search',
                               'parameters': {'type': 'object', 'properties': {'query': {'type': 'string'}},
                                              'required': ['query']}}],
                    'tool_choice': {'type': 'web_search'}}
            done = cited = complete = False
            async with asyncio.timeout(35), self.client.stream(
                    'POST', self.base + '/responses', headers=self.auth, json=body, timeout=30) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if not line.startswith('data:') or line[5:].strip() == '[DONE]':
                        continue
                    event = json.loads(line[5:])
                    kind = event.get('type')
                    done |= kind == 'response.web_search_call.completed'
                    if kind == 'response.output_text.annotation.added':
                        annotation = event.get('annotation', {})
                        cited |= (annotation.get('type') == 'url_citation' and
                                  annotation.get('url', '').startswith('https://docs.python.org/'))
                    if kind == 'response.completed':
                        complete = True
                        for item in event.get('response', {}).get('output') or []:
                            done |= item.get('type') == 'web_search_call' and item.get('status') == 'completed'
                            if item.get('type') == 'message':
                                cited |= any(a.get('type') == 'url_citation' and
                                             a.get('url', '').startswith('https://docs.python.org/')
                                             for part in item['content'] for a in part.get('annotations', []))
                        break
            if not (done and cited and complete):
                raise ValueError('no completed search with a source')
            self.verified[model] = time.monotonic() + 21600
            print('verified hosted search', model)
        except Exception as exc:
            self.pause('hosted', model, exc)
        finally:
            self.probes.pop(model, None)
