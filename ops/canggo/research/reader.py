import asyncio
import ipaddress
import json
import os
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from pydantic import BaseModel, Field


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
browser_slot = asyncio.Semaphore(1)
read_slots = asyncio.Semaphore(4)


class Page(BaseModel):
    url: str = Field(max_length=1900)
    browser: bool = False


def public(url):
    try:
        u = urlsplit(url)
        if (u.scheme not in ('http', 'https') or not u.hostname or u.username is not None
                or u.port not in (None, 80, 443) or '\\' in url or any(c.isspace() for c in url)):
            return False
        # Only Squid has public DNS/network access. It validates the resolved
        # destinations, including redirects and browser subresources.
        host = u.hostname.rstrip('.')
        try:
            ip = ipaddress.ip_address(host)
            return ip.is_global and not ip.is_multicast
        except ValueError:
            return '.' in host and not host.endswith(('.internal', '.local', '.localhost'))
    except ValueError:
        return False


async def render(url):
    params = StdioServerParameters(command='playwright-mcp', args=[
        '--headless', '--isolated', '--block-service-workers', '--no-sandbox',
        '--executable-path', '/usr/bin/chromium', '--proxy-server', 'http://egress:8080',
        '--proxy-bypass', '<-loopback>', '--output-dir', '/tmp', '--timeout-navigation', '12500'
    ], env={'HOME': '/tmp', 'PATH': os.environ['PATH']})
    async with browser_slot, stdio_client(params) as (rx, tx), ClientSession(rx, tx) as session:
        await session.initialize()
        loaded = await session.call_tool('browser_navigate', {'url': url})
        if loaded.isError:
            raise HTTPException(502)
        await asyncio.sleep(.9)
        result = await session.call_tool('browser_snapshot', {})
        if result.isError:
            raise HTTPException(502)
        return '\n'.join(x.text for x in result.content if x.type == 'text')[:48000]


async def scrape(url):
    async with read_slots:
        p = await asyncio.create_subprocess_exec(
            'firecrawl-local', 'scrape', '--browser', 'never', '--timeout', '6500',
            url, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        try:
            out, _ = await p.communicate()
            if p.returncode or not out or len(out) > 8_000_000:
                raise HTTPException(502)
            data = json.loads(out)['data']
            if int(data.get('metadata', {}).get('statusCode', 200)) >= 400:
                raise HTTPException(502)
            return data['markdown'][:80000]
        finally:
            if p.returncode is None:
                p.kill()
                await p.wait()


@app.get('/health')
async def health():
    return {'ok': True}


@app.post('/read')
async def read(page: Page):
    try:
        async with asyncio.timeout(23 if page.browser else 9):
            if not public(page.url):
                raise HTTPException(403)
            text = await (render(page.url) if page.browser else scrape(page.url))
            if len(text.strip()) < 40 or 'ERR_' in text[:130] or 'Access Denied' in text[:180]:
                raise HTTPException(502)
            return {'text': text}
    except HTTPException:
        raise
    except Exception as exc:
        print('reader unavailable:', type(exc).__name__, flush=True)
        raise HTTPException(502) from None
