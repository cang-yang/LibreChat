const assert = require('node:assert/strict');
const http = require('node:http');
const { createSearchAPI } = require('/app/node_modules/@librechat/agents/dist/cjs/tools/search/search.cjs');
const { createSearchTool } = require('/app/node_modules/@librechat/agents/dist/cjs/tools/search/tool.cjs');

const origin = 'http://openwebui-searxng:8080';
const config = {
  searchProvider: 'searxng',
  searxngInstanceUrl: origin,
  searxngSearchOptions: { timeout: 12000 },
};
const title = '\u65e5\u6708\u540c\u9519';
const character = '\u767d\u5c0f\u5c0f';
const original =
  `${title} ${character} ${character} \u8d44\u6599 ${character} \u4eba\u7269 \u7ecf\u5386 ` +
  '\u7ed3\u5c40 \u4e09\u771f\u6cd5\u95e8 \u840c\u5a18\u767e\u79d1 bilibili \u6f2b\u753b';

async function verifyFallback() {
  const calls = [];
  const fixture = http.createServer((req, res) => {
    const params = new URL(req.url, 'http://localhost').searchParams;
    calls.push([params.get('categories'), params.get('q'), params.get('engines')]);
    res.setHeader('Content-Type', 'application/json');
    const focused = { url: 'https://example.org/character', title: `${character}: ${title}` };
    const another = { url: 'https://example.org/reference', title: character };
    const generic = { url: 'https://example.org/catalogue', title };
    const unrelated = { url: 'https://example.org/unrelated', title: 'Unrelated result' };
    const results = ({
      2: [focused],
      4: [generic],
      5: [generic, focused],
      6: [focused],
      7: [unrelated, generic, another, focused, focused],
      8: [{ url: 'https://notexample.org/no', title: 'Ignored by an upstream engine' }, unrelated],
      9: [
        { ...focused, img_src: 'https://example.org/first.png', thumbnail_src: 'https://example.org/thumb.png' },
        { ...focused, img_src: 'https://example.org/second.png' },
        { ...generic, img_src: 'file:///private.png' },
      ],
      10: [{ url: 'https://notexample.org/no', title: 'Ignored by an upstream engine' }],
      11: [focused],
    })[calls.length] ?? [];
    res.end(JSON.stringify({ results }));
  });
  await new Promise((resolve) => fixture.listen(0, '127.0.0.1', resolve));
  try {
    const api = createSearchAPI({
      ...config,
      searxngInstanceUrl: `http://127.0.0.1:${fixture.address().port}`,
    });
    const response = await api.getSources({ query: original });
    assert.equal(response.data?.organic?.length, 1, response.error);
    assert.deepEqual(calls, [['general', original, null], ['general', `${title} ${character}`, null]]);
    const noResults = await api.getSources({ query: 'short query' });
    assert.deepEqual(noResults.data?.organic, []);
    assert.equal(calls.length, 3, 'A short query should not be retried blindly');
    const weak = await api.getSources({ query: original });
    assert.deepEqual(weak.data?.organic.map((result) => result.link), [
      'https://example.org/character',
      'https://example.org/catalogue',
    ]);
    assert.deepEqual(calls[4], ['general', `${title} ${character}`, null]);
    await api.getSources({ query: original });
    assert.equal(calls.length, 6, 'A strong entity match should not trigger another request');
    const short = await api.getSources({ query: `${title} ${character}` });
    assert.deepEqual(short.data.organic.map((result) => result.link), [
      'https://example.org/character', 'https://example.org/reference', 'https://example.org/catalogue',
    ]);
    const scoped = await api.getSources({ query: `${original} site:example.org` });
    assert.equal(scoped.data.organic[0].title, 'Unrelated result');
    assert.equal(scoped.data.organic.length, 1, 'A matching suffix must have a hostname label boundary');
    assert.equal(calls.length, 8, 'An explicit operator must suppress automatic rewriting');
    const media = await api.getSources({ query: `${title} ${character}`, type: 'images' });
    assert.equal(media.data.organic.length, 0);
    assert.equal(media.data.images.length, 2, 'Different images can share the same source page');
    assert.equal(media.data.images[0].thumbnailUrl, 'https://example.org/thumb.png');
    const exact = await api.getSources({ query: 'site:example.org "dict.get(key default)" mapping types' });
    assert.equal(exact.data.organic[0].link, 'https://example.org/character');
    assert.equal(calls[10][1], 'site:example.org dict.get key default mapping');
    console.log('Fixtures: bounded retries, source ranking and deduplication, operator preservation, safe image cards');
  } finally {
    fixture.close();
  }
}

async function main() {
  const { executeParallelSearches } = require('/app/node_modules/@librechat/agents/dist/cjs/tools/search/tool.cjs');
  const gateway = createSearchAPI({ ...config, searxngInstanceUrl: 'http://lc-discovery:8090' });
  for (const query of ['https://example.org/article', 'browser:https://example.org/', 'research:topic']) {
    const skipped = await gateway.getSources({ query, type: 'images' });
    assert.deepEqual(skipped.data?.images, [], 'Do not send page URLs to image search');
  }
  const parallel = await executeParallelSearches({
    query: 'photo',
    images: true,
    logger: { debug() {} },
    searchAPI: {
      getSources: async ({ type }) => ({
        success: true,
        data: type === 'images' ? { images: [{ visualNote: 'red roof' }] } : { organic: [] },
      }),
    },
  });
  assert.equal(parallel.data.images[0].visualNote, 'red roof');
  const ranker = require('../../api/app/clients/tools/util/searchPassages');
  const detail = '[Harbor Tools](https://example.org/registry/54)';
  const sample = Array(26).fill('Page header').concat(detail);
  const selected = await ranker.rerank('Harbor Tools', sample, 3);
  assert.equal(selected[0].text, detail);
  assert.equal(selected.length, 2);
  const cn = await ranker.rerank('南湖图书馆', ['首页', '公告', '南湖图书馆分馆'], 1);
  assert.equal(cn[0].text, '南湖图书馆分馆');
  await verifyFallback();
  if (!process.env.LIVE_SEARCH_TEST) return;
  let cfg;
  for (let attempt = 0; attempt < 20; attempt++) {
    try {
      const response = await fetch(`${origin}/config`, { signal: AbortSignal.timeout(3000) });
      cfg = await response.json();
      break;
    } catch {
      await new Promise((resolve) => setTimeout(resolve, 1000));
    }
  }
  assert.ok(cfg, 'SearXNG did not start');
  console.log('Categories:', cfg.categories.join(', '));
  const search = createSearchAPI(config);
  for (const [type, query, key] of [
    [undefined, original, 'organic'],
    ['images', 'Golden Gate Bridge', 'images'],
    ['videos', 'NASA Artemis launch', 'videos'],
    ['news', 'NASA Artemis', 'news'],
  ]) {
    const started = performance.now();
    const result = await search.getSources({ query, type, safeSearch: 1 });
    assert.equal(result.success, true, result.error);
    assert.ok(result.data[key].length > 0, `Empty ${key}`);
    console.log(`${key}: ${result.data[key].length} results in ${Math.round(performance.now() - started)} ms`);
  }
  for (const [query, domain] of [
    ['Python official documentation', 'docs.python.org'],
    ['GitHub LibreChat-AI LibreChat repository', 'github.com'],
    ['\u6545\u5bab\u535a\u7269\u9662 \u5b98\u7f51', 'dpm.org.cn'],
  ]) {
    const result = await search.getSources({ query, safeSearch: 1 });
    assert.equal(result.success, true, result.error);
    const found = result.data.organic.some(({ link }) => {
      const hostname = new URL(link).hostname;
      return hostname === domain || hostname.endsWith(`.${domain}`);
    });
    console.log(`Official-source spot check ${domain}: ${found ? 'found' : 'not found'}`);
  }
  const docs = await search.getSources({
    query: 'site:docs.python.org dict get default', safeSearch: 1,
  });
  assert.equal(docs.success, true, docs.error);
  assert.ok(docs.data.organic.length > 0, 'No scoped Python documentation results');
  assert.ok(docs.data.organic.every(({ link }) => new URL(link).hostname === 'docs.python.org'));
  console.log(`Strict official-source check: ${docs.data.organic.length} results from docs.python.org only`);
  const tool = createSearchTool({ ...config, rerankerType: 'none', scraperProvider: 'keenable' });
  assert.match(tool.description, /between rounds/i);
  assert.match(tool.description, /do not hand the search back to the user/i);
  assert.ok(!tool.description.includes('ONCE per reply'));
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
