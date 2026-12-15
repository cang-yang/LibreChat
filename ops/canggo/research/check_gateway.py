"""Offline contract checks: run in the built search image without production credentials."""
import os
import unittest
from unittest.mock import AsyncMock, patch

os.environ.update(RESEARCH_MODEL='sol', RESEARCH_MODELS='sol,astra', SEARCH_RERANK_MODEL='rank',
                  OPENAI_BASE_URL='https://example.org', OPENAI_API_KEY='test', SEARCH_SERVICE_TOKEN='test')

import httpx
import gateway as g


class Checks(unittest.IsolatedAsyncioTestCase):
    async def request(self, model='astra'):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=g.app), base_url='http://localhost') as c:
            r = await c.get('/search', params={'q': 'research:sample', 'research_model': model},
                            headers={'X-API-Key': 'test'})
            r.raise_for_status()
            return r.json()

    def setUp(self):
        rows = [{'title': f'Source {i}', 'url': f'https://ex{i}.org/{i}', 'content': 'snippet'}
                for i in range(3)]
        self.enterContext(patch.object(g, 'discover', AsyncMock(return_value={'results': rows})))
        self.enterContext(patch.object(g, 'page', AsyncMock(side_effect=lambda url: 'body ' + url * 6)))
        self.enterContext(patch.object(g, 'ranked_indices', AsyncMock(return_value=[1, 0, 2])))
        self.worker = self.enterContext(patch.object(g, 'plan', AsyncMock(return_value=['primary','review'])))
        self.extract = self.enterContext(patch.object(g, 'ask', AsyncMock(return_value=[
            {'source': 1, 'quote': 'body https://ex1.org/1'},
            {'source': 2, 'quote': 'body https://ex0.org/0'},
            {'source': 3, 'quote': 'invented quote text'}])))

    async def test_complete(self):
        result = await self.request()
        self.assertEqual(result['researchStatus'], 'complete')
        self.worker.assert_awaited_once_with('sample', 'astra')
        self.assertEqual(result['results'][0]['content'], 'body ' + 'https://ex1.org/1' * 6)
        self.assertNotIn('invented', result['notes'])
        self.assertIn('body https://ex1.org/1', result['notes'])

    async def test_wrong_attribution(self):
        self.extract.return_value = [{'source': 2, 'quote': 'body https://ex1.org/1'}]
        result = await self.request()
        self.assertEqual(result['researchStatus'], 'partial')
        self.assertEqual(result['notes'], '[]')

    async def test_timeout(self):
        self.worker.side_effect = TimeoutError
        result = await self.request('untrusted-model')
        self.assertEqual(result['researchStatus'], 'partial')
        self.worker.assert_awaited_once_with('sample', 'sol')

    async def test_busy(self):
        async with g.heavy, g.heavy:
            result = await self.request()
        self.assertEqual(result['researchStatus'], 'fallback')
        self.worker.assert_not_called()

    async def test_no_full_text(self):
        g.page.side_effect = TimeoutError
        result = await self.request()
        self.assertEqual(result['researchStatus'], 'partial')
        self.assertTrue(all('仅搜索摘要' in r['content'] for r in result['results']))


class RankChecks(unittest.IsolatedAsyncioTestCase):
    async def test_long_pages_keep_matching_passages_when_ranker_times_out(self):
        rows = [{'content': 'a' * 9000 + 'LibreChat 搜索' + 'b' * 3600} for _ in range(8)]
        with patch.object(g, 'ranked_indices', AsyncMock(side_effect=TimeoutError)) as rank:
            result = await g.passages('LibreChat 搜索', rows)
        self.assertEqual(len(rank.call_args.args[1]), 24)
        self.assertEqual(len(result), 8)
        self.assertTrue(all('LibreChat 搜索' in r['content'] for r in result))

    async def test_malformed(self):
        rows = [{'title': str(i), 'url': f'https://example.org/{i}'} for i in range(2)]
        bad = httpx.Response(200, json={'results': [{'index': 1}, {'index': 1}]},
                             request=httpx.Request('POST', 'https://example.org/rerank'))
        with patch.object(g, 'exa', AsyncMock(return_value=rows)), \
                patch.object(g, 'searx_search', AsyncMock(return_value={})), \
                patch.object(g.client, 'post', AsyncMock(return_value=bad)):
            result = await g.discover('query', {})
        self.assertEqual(result['results'], rows)
        self.assertFalse(result['reranked'])


if __name__ == '__main__':
    unittest.main()
