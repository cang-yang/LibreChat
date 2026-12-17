"""Offline contract checks: run in the built search image without production credentials."""
import asyncio
import os
import json
import time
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
        g.routes.ids = {'sol', 'astra', 'rank'}
        g.routes.refresh_at = time.monotonic() + 60
        g.routes.disabled.clear()
        rows = [{'title': f'Source {i}', 'url': f'https://ex{i}.org/{i}', 'content': 'snippet'}
                for i in range(3)]
        self.enterContext(patch.object(g, 'discover', AsyncMock(return_value={'results': rows})))
        self.enterContext(patch.object(g, 'page', AsyncMock(side_effect=lambda url: 'body ' + url * 6)))
        self.enterContext(patch.object(g, 'ranked_indices', AsyncMock(return_value=[1, 0, 2])))
        self.worker = self.enterContext(patch.object(g, 'plan', AsyncMock(return_value=['primary','review'])))
        self.extract = self.enterContext(patch.object(g, 'ask', AsyncMock(return_value={'quotes': [
            {'source': 1, 'quote': 'body https://ex1.org/1'},
            {'source': 2, 'quote': 'body https://ex0.org/0'},
            {'source': 3, 'quote': 'invented quote text'}], 'missing': [], 'follow': [], 'support': [1, 2]})))

    async def test_complete(self):
        result = await self.request()
        self.assertEqual(result['researchStatus'], 'complete')
        self.worker.assert_awaited_once_with('sample', 'astra')
        self.assertEqual(result['results'][0]['content'], 'body ' + 'https://ex1.org/1' * 6)
        self.assertNotIn('invented', result['notes'])
        self.assertIn('body https://ex1.org/1', result['notes'])
        self.assertEqual(self.extract.await_count, 1)

    async def test_verified_quotes_are_not_automatically_answers(self):
        for ids in ([], [3], ['unknown', 12]):
            self.extract.return_value.update(support=ids)
            result = await self.request()
            self.assertEqual(result['researchStatus'], 'partial')
            self.assertEqual(json.loads(result['notes'])['extracts'], [])

    async def test_late_directory_and_late_detail(self):
        lead = 'more ' * 4000 + '[Warranty policy](/policy)'
        g.page.side_effect = lambda url: 'body ' + url * 6 + lead
        answer = 'Sample warranty is thirty days.'
        initial = dict(self.extract.return_value, missing=['warranty'], follow=[1])
        self.extract.side_effect = [initial, {'quotes': [{'source': 1, 'quote': answer}],
                                              'support': [1], 'missing': [], 'follow': []}]
        with patch.object(g, 'read_detail', AsyncMock(return_value={
                'url': 'https://ex0.org/policy', 'title': 'Policy', 'content': 'nav ' * 3000 + answer})):
            result = await self.request()
        self.assertEqual(result['researchStatus'], 'complete')
        self.assertEqual(self.extract.await_count, 2)
        payload = self.extract.await_args.args[2]
        self.assertEqual(payload['previous_gaps'], ['warranty'])
        self.assertIn(answer, payload['sources'][1]['text'])
        self.assertEqual(payload['links'], {})
        notes = json.loads(result['notes'])
        self.assertEqual(notes['unresolved'], [])
        self.assertEqual(notes['extracts'][0]['url'], 'https://ex0.org/policy')
        self.assertIn(answer, result['results'][0]['content'])

    async def test_failed_recheck_or_unrelated_page_keeps_prior_gap(self):
        g.page.side_effect = lambda url: 'body ' + url * 6 + '\n[Warranty](/item)'
        initial = dict(self.extract.return_value, missing=['warranty'], follow=[1])
        for second in (TimeoutError(), {'quotes': [{'source': 2, 'quote': 'body https://ex1.org/1'}],
                                        'support': [2], 'missing': [], 'follow': []}):
            self.extract.side_effect = [initial, second]
            with patch.object(g, 'read_detail', AsyncMock(return_value={
                    'url': 'https://ex0.org/item', 'title': 'Policy', 'content': 'Opening hours only.'})):
                result = await self.request()
            self.assertEqual(result['researchStatus'], 'partial')
            notes = json.loads(result['notes'])
            self.assertEqual(notes['unresolved'], ['warranty'])
            self.assertEqual(notes['extracts'][0]['url'], 'https://ex1.org/1')
            self.assertEqual(result['results'][0]['title'], 'Policy')

    async def test_link_beyond_nav_and_section_fragment(self):
        nav = ''.join(f'[Navigation {i}](/nav/{i})\n' for i in range(30))
        links = g.detail_links([{'url': 'https://example.org/', 'content': nav + '[Warranties](/rules)'}],
                               'warranties')
        self.assertEqual(links[1]['url'], 'https://example.org/rules')
        self.assertEqual(len(links), 12)
        page = '[Details](#part-two)\n' + 'intro\n' * 5000 + '## Part Two\nActual answer'
        self.assertIn('Actual answer', g.page_excerpt('https://example.org/#part-two', page))
        self.assertNotIn('Actual answer', g.page_excerpt('https://example.org/', page))
        self.assertLessEqual(len(g.page_excerpt('https://example.org/#part-two', page)), 18000)
        with patch.object(g, 'ranked_indices', AsyncMock(return_value=[0])):
            selected = await g.passages('part two', [{'url': 'https://example.org/#part-two', 'content': page}])
        self.assertIn('Actual answer', selected[0]['content'])

    async def test_ranked_page_can_reach_beyond_old_cutoff(self):
        g.page.side_effect = None
        g.page.return_value = 'preface ' * 5000 + 'thermal envelope details'
        with patch.object(g, 'ranked_indices', AsyncMock(return_value=None)):
            page = await g.open_candidate({'url': 'https://example.org/'})
            result = await g.passages('thermal envelope', [page])
        self.assertIn('thermal envelope details', result[0]['content'])

    async def test_wrong_attribution(self):
        self.extract.return_value['quotes'] = [{'source': 2, 'quote': 'body https://ex1.org/1'}]
        result = await self.request()
        self.assertEqual(result['researchStatus'], 'partial')
        self.assertEqual(json.loads(result['notes'])['extracts'], [])

    async def test_review_gap_and_real_link_only(self):
        g.page.side_effect = lambda url: ('body ' + url * 6 + '\n[Product record](/catalog/47)')
        self.extract.side_effect = [dict(self.extract.return_value, missing=['price'], follow=[1, 999]),
                                    {'missing': ['price'], 'quotes': [], 'follow': [], 'support': []}]
        resp = httpx.Response(200, json={'text': 'product details ' * 30},
                              request=httpx.Request('POST', 'http://reader:8091/read'))
        with patch.object(g.client, 'post', AsyncMock(return_value=resp)) as post:
            result = await self.request()
        post.assert_awaited_once_with('http://reader:8091/read',
                                     json={'url': 'https://ex1.org/catalog/47', 'browser': False}, timeout=9)
        self.assertEqual(result['researchStatus'], 'partial')
        self.assertEqual(len(json.loads(result['notes'])['extracts']), 2)
        self.assertEqual(result['results'][0]['content'], 'product details ' * 29 + 'product details')

    async def test_no_follow_without_gap(self):
        self.extract.return_value.update(follow=[1])
        with patch.object(g, 'read_detail', AsyncMock()) as read:
            await self.request()
        read.assert_not_awaited()

    async def test_no_offsite_or_duplicate_or_private_links(self):
        links = g.detail_links([{'url': 'https://example.com/list', 'content':
            '[ok](/item) [again](/item#f) [same](#f) ![image](/img) [bad](//127.0.0.1/private) '
            '[external](https://other.org/info) [mailto](mailto:user@example.com) [logout](/logout)'}])
        self.assertEqual(links, {1: {'title': 'ok', 'url': 'https://example.com/item', 'from_source': 1}})

    async def test_source_line_ranges(self):
        text = 'x' * 35 + '\n'
        text = text * 2000 + 'def target():\n    pass\n'
        self.assertIn('L2001: def target()', g.source_view(text, ''))
        result = g.source_view(text, 'L2001-L2002')
        self.assertIn('L2001: def target():\nL2002:     pass', result)
        self.assertNotIn('L2000:', result)
        self.assertIn('unavailable', g.source_view(text, 'L3000'))

    async def test_invalid_review_preserves_material(self):
        self.extract.return_value = {'wrong': True}
        result = await self.request()
        self.assertEqual(result['researchStatus'], 'partial')
        self.assertTrue(result['results'])
        self.assertTrue(g.routes.available('text', 'astra'))

    async def test_malformed_quote_does_not_disable_other_requests(self):
        good = self.extract.return_value
        bad = {**good, 'quotes': [{'source': 900, 'quote': 'short'}, *good['quotes']],
               'missing': ['price'], 'follow': [1, 'invalid', {}, 1]}
        g.page.side_effect = lambda url: 'body ' + url * 6 + '\n[Details](/item)'
        self.extract.side_effect = [bad, good]
        with patch.object(g, 'read_detail', AsyncMock(return_value=None)) as fetch:
            results = await asyncio.gather(self.request(), self.request())
            fetch.assert_awaited_once()
        self.assertEqual(sorted(r['researchStatus'] for r in results), ['complete', 'partial'])
        self.assertTrue(all(len(json.loads(r['notes'])['extracts']) == 2 for r in results))
        self.assertTrue(g.routes.available('text', 'astra'))

    async def test_invalid_plan_does_not_poison_route(self):
        self.worker.side_effect = [ValueError('bad JSON'), ['primary', 'review']]
        self.assertEqual((await self.request())['researchStatus'], 'partial')
        self.assertEqual((await self.request())['researchStatus'], 'complete')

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

    async def test_replaced_catalog(self):
        g.routes.ids = {'gpt-9-next', 'embedding-1'}
        await self.request('old')
        self.worker.assert_awaited_once_with('sample', 'gpt-9-next')

    async def test_missing_default(self):
        g.routes.ids = {'astra'}
        await self.request('new')
        self.worker.assert_awaited_once_with('sample', 'astra')

    async def test_retired_model_retried_only_on_alternative(self):
        response = httpx.Response(404, request=httpx.Request('POST', 'https://example.org'))
        self.worker.side_effect = [httpx.HTTPStatusError('missing', request=response.request, response=response),
                                   ['a', 'b'], ['a', 'b']]
        await self.request()
        await self.request()
        self.assertEqual([call.args[1] for call in self.worker.await_args_list], ['astra', 'sol', 'sol'])

    async def test_no_text_models(self):
        g.routes.ids = {'embedding-only'}
        self.assertEqual((await self.request())['researchStatus'], 'fallback')
        self.worker.assert_not_called()

    async def test_no_full_text(self):
        g.page.side_effect = TimeoutError
        result = await self.request()
        self.assertEqual(result['researchStatus'], 'partial')
        self.assertTrue(all('仅搜索摘要' in r['content'] for r in result['results']))

    async def test_unread_snippet_is_a_lead_not_evidence(self):
        rows = [{'url': f'https://ex{i}.org/', 'title': 'North Harbor',
                 'content': f'North Harbor operator {name} $299'} for i, name in enumerate('ABCD')]
        leads = g.unread_leads('North Harbor', rows, [rows[0]])
        self.assertEqual(len(leads), 2)
        self.assertNotIn('operator A', str(leads))
        self.assertIn('operator B', str(leads))
        self.assertNotIn('299', str(leads))
        self.assertNotIn('url', leads[0])
        self.assertEqual(g.unread_leads('different topic', rows, []), [])


class ImageChecks(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.params = {'categories': 'images', 'research_model': 'gpt-7'}
        self.rows = [{'url': f'https://example.org/{i}', 'img_src': f'https://example.org/{i}.jpg',
                      'title': title, 'thumbnail_src': f'https://ts1.mm.bing.net/th?id=OIP.abcdefghijkl{i}&pid=15.1'}
                     for i, title in enumerate(['插画示例', '星海传 许青', '许青 星海传', '星海传 许青 特写'])]
        self.search = self.enterContext(patch.object(g, 'searx_search',
            AsyncMock(return_value={'results': self.rows})))
        self.enterContext(patch.object(g.routes, 'research_candidates', AsyncMock(return_value=['gpt-7'])))
        self.enterContext(patch.object(g.routes, 'available', return_value=True))

    async def test_page_reads_never_trigger_image_lookup(self):
        for q in ['https://example.org/item', 'http://images.example.org/test.jpg',
                  'browser:https://example.org', 'research:topic']:
            self.assertEqual((await g.visual_search(q, self.params))['results'], [])
        self.search.assert_not_called()

    async def test_match_pixels_after_one_failed_download(self):
        notes = [{'id': 1, 'visible': 'unread'}, {'id': 3, 'visible': 'blue scarf'},
                 {'id': 3, 'visible': 'duplicate'}, {'id': 90, 'visible': 'invented'}]
        response = httpx.Response(200, request=httpx.Request('POST', 'https://example.org'),
                                 json={'choices': [{'message': {'content': json.dumps(notes)}}]})
        with patch.object(g, 'thumbnail', AsyncMock(side_effect=[None,'two','three'])), \
                patch.object(g.client, 'post', AsyncMock(return_value=response)) as post:
            result = await g.visual_search('星海传 许青 漫画 长相 辫子', self.params)
        self.search.assert_awaited_once_with('星海传 许青', self.params)
        self.assertEqual(result['results'], [{**self.rows[3], 'visual_note':'blue scarf'}])
        self.assertEqual(post.await_count, 1)

    async def test_preview_only_uses_expected_hosts(self):
        with patch.object(g.client, 'stream') as stream:
            for url in ['http://127.0.0.1', 'https://ts1.mm.bing.net.evil.org/th?id=xyz',
                        'https://img1.baidu.com/it/u=1,2/../../x', 'https://example.org/p.png']:
                self.assertIsNone(await g.thumbnail(url))
            stream.assert_not_called()

    async def test_reject_all_and_timeout_are_different(self):
        with patch.object(g, 'inspect_images', AsyncMock(side_effect=[[], TimeoutError()])):
            self.assertEqual((await g.visual_search('星海传 许青', self.params))['results'], [])
            result = await g.visual_search('星海传 许青', self.params)
            self.assertEqual(result['results'], self.rows[1:])
            self.assertTrue(all('visual_note' not in r for r in result['results']))

    async def test_operator_preserved_and_no_extra_call_without_opt_in(self):
        with patch.object(g, 'inspect_images', AsyncMock()) as inspect:
            q = '星海传 许青 漫画 角色 site:example.org'
            await g.visual_search(q, {})
            self.search.assert_awaited_once_with(q, {})
            inspect.assert_not_called()


class RankChecks(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        g.routes.ids = {'rank'}
        g.routes.refresh_at = time.monotonic() + 60
        g.routes.disabled.clear()

    async def test_retired_ranker(self):
        bad = httpx.Response(404, request=httpx.Request('POST', 'https://example.org/rerank'))
        with patch.object(g.client, 'post', AsyncMock(return_value=bad)) as call:
            for _ in range(3):
                self.assertIsNone(await g.ranked_indices('query', ['doc']))
            self.assertEqual(call.await_count, 1)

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


class SourceChecks(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        g.recent_scoped.clear()
        self.enterContext(patch.object(g, 'retry_at', {}))
        self.enterContext(patch.object(g, 'provider_keys', {}))
        self.enterContext(patch.object(g, 'next_slot', {}))

    async def test_round_robin_concurrent_queries_one_request_each(self):
        g.provider_keys['exa'] = g.key_pool(['first', ' second ', None, '', 'third', 'first'])
        sent = []
        async def handle(request):
            sent.append(request.headers['X-API-Key'])
            await asyncio.sleep(0)
            return httpx.Response(200, json={'results': []})
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as c:
            with patch.object(g, 'client', c):
                await asyncio.gather(*(g.exa(str(i)) for i in range(12)))
        self.assertEqual(sent, ['first', 'second', 'third'] * 4)
        self.assertEqual(g.key_pool('original'), ('original',))
        self.assertEqual(g.key_pool([None, ' ', 'wrong\nheader']), ())

    async def test_unauthorized_slot_recovers_without_replay(self):
        g.provider_keys['exa'] = ('first', 'second', 'third')
        with patch.object(g.client, 'post', AsyncMock(return_value=httpx.Response(401))) as post:
            self.assertIsNone(await g.exa('one'))
            post.assert_awaited_once()
        now = time.monotonic()
        self.assertEqual([g.select_slot('exa', now) for _ in range(4)], [1, 2, 1, 2])
        self.assertEqual(g.select_slot('exa', now + 1000), 0)
        for slot in range(3):
            g.retry_at['exa', slot] = now + 10
        self.assertIsNone(g.select_slot('exa', now))

    def test_http_date_cooldown(self):
        with patch.object(g, 'time', return_value=0):
            self.assertEqual(g.cooldown_seconds('Thu, 01 Jan 1970 02:00:00 GMT'), 7201)
        self.assertEqual(g.cooldown_seconds('invalid'), 900)
        self.assertEqual(g.cooldown_seconds('172800'), 172800)

    async def test_recent_results_only_backstop_identical_undated_scope(self):
        q = 'site:forum.org example'
        with patch.object(g, 'exa', AsyncMock(return_value=[])), \
                patch.object(g, 'searx_search', AsyncMock(return_value={})) as local, \
                patch.object(g.routes, 'refresh_at', float('inf')):
            local.return_value = {'results': [{'url': 'https://forum.org/a', 'content': 'Example'}]}
            await g.discover(q, {})
            local.return_value = {}
            self.assertIn('Recent search index', (await g.discover(q, {}))['results'][0]['content'])
            for params in [{'safesearch': 2}, {'local_only': '1'}, {'time_range': 'day'}]:
                self.assertEqual((await g.discover(q, params))['results'], [])
            self.assertEqual((await g.discover(q + ' 2', {}))['results'], [])
            key = next(iter(g.recent_scoped))
            g.recent_scoped[key] = (0, [])
            self.assertEqual((await g.discover(q, {}))['results'], [])

    def test_exact_heading_before_search_form(self):
        index = {'url': 'https://docs.org/search?q=write', 'title': 'Search'}
        article = {'url': 'https://docs.org/wal', 'title': 'Write-Ahead Logging - Docs'}
        other = {'url': 'https://docs.org/guide', 'title': 'Guide'}
        self.assertEqual(g.prioritize_direct('site:docs.org write ahead logging',
                                           [index, other, article]), [article, other, index])

    async def test_retry_maintains_source_scope_and_stops_once(self):
        rows = [{'url': 'https://other.org/app/12/post'}, {'url': 'https://forum.org/app/12/post'}]
        with patch.object(g, 'exa', AsyncMock(return_value=[])), \
                patch.object(g, 'searx_search', AsyncMock(side_effect=[
                    {'results': rows[:1]}, {'results': rows}, {}, {}])) as local, \
                patch.object(g.routes, 'refresh_at', float('inf')):
            q = 'site:forum.org/app/12 "a b"'
            self.assertEqual((await g.discover(q, {}))['results'], rows[1:])
            self.assertEqual(local.await_args.args[0], 'site:forum.org 12 "a b"')
            self.assertEqual((await g.discover(q + ' other', {}))['results'], [])
            self.assertEqual(local.await_count, 4)

    async def test_quota_cooldown_and_local_only_checks(self):
        g.provider_keys.update(exa=('test', 'second', 'third'), keenable=('other',))
        with patch.object(g.client, 'post', AsyncMock(return_value=httpx.Response(
                    429, headers={'retry-after': '7200'}))) as post:
            self.assertIsNone(await g.exa('one'))
            self.assertGreater(g.retry_at['exa'], time.monotonic() + 7100)
            self.assertNotIn('keenable', g.retry_at)
            self.assertIsNone(await g.exa('two'))
            post.assert_awaited_once()
        with patch.object(g.client, 'post', AsyncMock()) as external, \
                patch.object(g, 'searx_search', AsyncMock(return_value={})), \
                patch.object(g.routes, 'refresh_at', float('inf')):
            await g.discover('test', {'local_only': '1'})
            await g.discover('test', {'time_range': 'week'})
            external.assert_not_called()

    async def test_community_fallback_is_exact_and_never_passes_for_a_page_read(self):
        url = 'https://tieba.baidu.com/p/123456?x=private'
        rows = [{'url': 'https://tieba.baidu.com/p/1234567', 'content': 'wrong thread ' * 10},
                {'url': 'https://other.org/p/123456', 'content': 'wrong host ' * 10},
                {'url': 'https://tieba.baidu.com/p/123456', 'content': 'actual excerpt ' * 5}]
        with patch.object(g, 'searx_search', AsyncMock(return_value={'results': rows})) as search, \
                patch.object(g.client, 'post', AsyncMock(return_value=httpx.Response(502))) as read, \
                patch.object(g.client, 'get', AsyncMock()) as external:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=g.app), base_url='http://test') as c:
                r = await c.get('/search', params={'q': url}, headers={'X-API-Key': 'test'})
                self.assertEqual(r.json()['readStatus'], 'index')
                self.assertIn('actual excerpt', r.json()['results'][0]['content'])
                self.assertIn('仅索引摘要', r.json()['results'][0]['title'])
                self.assertNotIn('private', search.await_args.args[0])
                self.assertEqual(read.await_count, 1)
                external.assert_not_called()
                with self.assertRaises(g.HTTPException):
                    await g.page(url)
                search.assert_awaited_once()

    def test_no_thread_substitution_for_comment_or_other_host(self):
        url = 'https://www.reddit.com/r/demo/comments/ab1234/topic/'
        self.assertEqual(g.thread_key(url), ('reddit.com', 'ab1234'))
        self.assertIsNone(g.thread_key(url + 'comment1'))
        self.assertIsNone(g.thread_key('https://tieba.baidu.com.example.org/p/123456'))

    async def test_dates_preserve_site_boundaries_even_when_local_engine_ignores_them(self):
        rows = [{'url': 'https://news.org/other'}, {'url': 'https://forum.org/app/2/post'}]
        with patch.object(g, 'exa', AsyncMock(return_value=[])) as other, \
                patch.object(g, 'searx_search', AsyncMock(return_value={'results': rows})), \
                patch.object(g.routes, 'refresh_at', float('inf')):
            q = 'site:forum.org/app/2 topic'
            for window in ('month', 'custom'):
                found = await g.discover(q, {'time_range': window})
                self.assertEqual(found['results'], rows[1:])
            other.assert_not_awaited()

    async def test_scoped_exa_and_path_boundary(self):
        g.provider_keys['exa'] = ('account',)
        rows = [{'title': 'Thread', 'url': 'https://forum.org/app/12/thread', 'highlights': ['evidence']},
                {'url': 'https://forum.org/app/123/thread'}, {'url': 'https://other.org/app/12'}]
        response = httpx.Response(200, request=httpx.Request('POST', 'https://api.exa.ai/search'),
                                  json={'results': rows})
        with patch.object(g.client, 'post', AsyncMock(return_value=response)) as post, \
                patch.object(g, 'searx_search', AsyncMock(return_value={'results': [{'url': 'http:///go/v1/a'}]})), \
                patch.object(g.routes, 'refresh_at', float('inf')):
            result = await g.discover('site:forum.org/app/12 item', {})
        self.assertEqual(post.call_args.args[0], 'https://api.exa.ai/search')
        self.assertEqual(post.call_args.kwargs['headers'], {'X-API-Key': 'account'})
        args = post.call_args.kwargs['json']
        self.assertEqual(args['includeDomains'], ['forum.org'])
        self.assertEqual(args['query'], 'item app 12')
        self.assertEqual([row['content'] for row in result['results']], ['evidence'])

    async def test_independent_providers_recover_and_keep_scope(self):
        g.provider_keys.update(exa=('account', 'second'), keenable=('other',))
        def handle(request):
            self.assertNotIn('account', str(request.url))
            if request.url.host == 'api.exa.ai':
                self.assertEqual(request.headers['X-API-Key'], 'account')
                return httpx.Response(402)
            self.assertEqual(request.headers['X-API-Key'], 'other')
            self.assertEqual(request.url.path, '/v1/search')
            self.assertEqual(json.loads(request.content)['site'], 'forum.org')
            return httpx.Response(200, json={'results': [
                {'url': 'https://forum.org/app/12/thread', 'snippet': 'evidence'},
                {'url': 'https://forum.org/app/123'}, {'url': 'https://other.org/'},
                None, {'url': 'http://127.0.0.1'}]})
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as c:
            with patch.object(g, 'client', c), patch.object(g.routes, 'refresh_at', float('inf')), \
                    patch.object(g, 'searx_search', AsyncMock(side_effect=TimeoutError)):
                result = await g.discover('site:forum.org/app/12 item', {})
        self.assertEqual([r['content'] for r in result['results']], ['evidence'])
        self.assertIn('exa', g.retry_at)
        self.assertNotIn('keenable', g.retry_at)

    async def test_fetch_reads_nested_results_and_rejects_page_errors(self):
        g.provider_keys['keenable'] = ('reader-only',)
        async def fetch(url, **kw):
            if url.startswith('http://reader:'):
                self.assertNotIn('headers', kw)
                return httpx.Response(502)
            self.assertEqual(url, 'https://api.keenable.ai/v1/fetch')
            self.assertFalse(kw['follow_redirects'])
            self.assertEqual(kw['headers'], {'X-API-Key': 'reader-only'})
            item = {'content': 'evidence ' * 25}
            if kw['json']['urls'][0].endswith('error'):
                item['error'] = 'failed'
            return httpx.Response(200, request=httpx.Request('POST', url), json={'results': [item]})
        with patch.object(g.client, 'post', fetch):
            self.assertEqual(await g.page('https://example.org/a'), 'evidence ' * 25)
            with self.assertRaises(g.HTTPException):
                await g.page('https://example.org/error')

    async def test_duplicate_results_keep_non_empty_excerpt(self):
        rows = [{'url': 'https://www.example.org/story', 'content': ''}]
        local = [{'url': 'https://example.org/story/', 'content': 'body'}]
        with patch.object(g, 'exa', AsyncMock(return_value=rows)), \
                patch.object(g.routes, 'refresh_at', float('inf')), \
                patch.object(g, 'searx_search', AsyncMock(return_value={'results': local})):
            result = await g.discover('story', {})
        self.assertEqual(result['results'], local)

    async def test_slow_provider_only_skipped_with_enough_matching_sources(self):
        async def slow(*args):
            await asyncio.sleep(.1)
            return {'results': [{'url': 'https://forum.org/thread'}], 'query': 'term'}

        rows = [{'url': f'https://example.org/{i}'} for i in range(6)]
        with patch.object(g, 'exa', AsyncMock(return_value=rows[:3])), \
                patch.object(g, 'keenable', AsyncMock(return_value=rows[3:])), \
                patch.object(g, 'searx_search', slow):
            _, sources = await g.search_sources('term', {}, lambda row: True, grace=.01)
            self.assertIsNone(sources[-1])
            metadata, sources = await g.search_sources('term', {}, lambda row: 'forum' in row['url'], grace=.01)
            self.assertEqual(metadata['query'], 'term')
            self.assertEqual(sources[-1][0]['url'], 'https://forum.org/thread')

    def test_qualified_subject_over_intent_only(self):
        rows = [{'url': 'https://a.org', 'title': '其他品牌加盟费'},
                {'url': 'https://b.org', 'title': '杭州 东街面馆'},
                {'url': 'https://c.org', 'title': '杭州 东街面馆 分店'}]
        self.assertEqual(g.prioritize_direct('杭州 东街面馆 加盟费', rows)[0], rows[1])

    def test_split_branch_and_alternate_docs(self):
        rows = [{'url': 'https://a.org', 'title': '西城面馆 总店 加盟费'},
                {'url': 'https://b.org', 'title': '枫叶面馆（春风路总店）', 'content': '苏州'}]
        self.assertEqual(g.prioritize_direct('苏州 春风路枫叶面馆 总店 加盟费', rows)[0], rows[1])
        rows = [{'url': 'https://docs.org/' + path} for path in
                ['en/3.2/guide.html', 'fr/3.2/guide.html', '3.2/reference.html']]
        self.assertEqual(g.prioritize_direct('guide function', rows), [rows[0], rows[2], rows[1]])

    async def test_footer_is_not_a_page(self):
        footer = '[Privacy](https://example.org/privacy)' * 8 + ' Copyright'
        self.assertTrue(g.empty_shell(footer))
        self.assertTrue(g.empty_shell('Page Snapshot\\n```yaml\n```'))
        self.assertFalse(g.empty_shell('Actual article. ' * 20 + footer))
        self.assertFalse(g.empty_shell('Short answer.'))
        reply = httpx.Response(200, json={'text': footer})
        with patch.object(g.client, 'post', AsyncMock(side_effect=[
                reply, httpx.Response(200, json={'text': 'A shorter useful result.'}), reply, reply])) as post:
            self.assertEqual(await g.page('https://example.org', auto=True), 'A shorter useful result.')
            with self.assertRaises(g.HTTPException) as exc:
                await g.page('https://example.org', auto=True)
            self.assertEqual(exc.exception.status_code, 422)
            self.assertEqual(post.await_count, 4)


class HostedChecks(unittest.IsolatedAsyncioTestCase):
    async def test_active_route_renews_once_before_expiry(self):
        model = 'gpt-7'
        routes = g.Routes(None, 'https://example.org', 'test', [])
        routes.ids = {model}
        routes.refresh_at = time.monotonic() + 120
        routes.verified[model] = time.monotonic() + 60
        with patch.object(routes, 'verify', AsyncMock()) as verify:
            self.assertTrue(await routes.native(model))
            self.assertTrue(await routes.native(model))
            await routes.probes[model]
            verify.assert_awaited_once_with(model)
        routes.ids.clear()
        self.assertFalse(await routes.native(model))

    async def test_streamed_citation_without_final_output(self):
        events = [{'type': 'response.web_search_call.completed'},
                  {'type': 'response.output_text.annotation.added',
                   'annotation': {'type': 'url_citation', 'url': 'https://docs.python.org/3/'}},
                  {'type': 'response.completed', 'response': {'output': []}}]
        def handle(request):
            if request.method == 'GET':
                return httpx.Response(200, json={'data': [{'id': 'gpt-7'}]})
            return httpx.Response(200, text=''.join('data: ' + json.dumps(e) + '\n\n' for e in events))
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            routes = g.Routes(client, 'https://example.org', 'test', [])
            await routes.verify('gpt-7')
            self.assertTrue(await routes.native('gpt-7'))
            routes.verified.clear()
            events.pop()
            await routes.verify('gpt-7')
            self.assertFalse(await routes.native('gpt-7'))

    async def test_verify_events_then_revoke(self):
        model = 'gpt-9-next'
        output = [{'type': 'web_search_call', 'status': 'completed'},
                  {'type': 'message', 'content': [{'annotations': [{'type': 'url_citation',
                      'url': 'https://docs.python.org/3/'}]}]}]
        def handle(request):
            if request.method == 'GET':
                return httpx.Response(200, json={'data': [{'id': model}]})
            data = {'type': 'response.completed', 'response': {'output': output}}
            return httpx.Response(200, text='data: ' + json.dumps(data) + '\n\n')
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            routes = g.Routes(client, 'https://example.org', 'test', [])
            self.assertFalse(await routes.native(model))
            await routes.probes[model]
            self.assertTrue(await routes.native(model))
            routes.verified.clear()
            output.pop()
            await routes.verify(model)
            self.assertFalse(await routes.native(model))
            self.assertEqual(routes.probes, {})


if __name__ == '__main__':
    unittest.main()
