const test = require('node:test');
const assert = require('node:assert/strict');
const { hostedSearchObserver } = require('../../api/server/controllers/agents/hostedSearch');

test('native search progress and final annotations merge without occupying local turns', async () => {
  const artifacts = [];
  const streamed = [];
  const observe = hostedSearchObserver({ artifacts, publish: (a) => streamed.push(a) });
  const meta = { run_id: 'response', thread_id: 'chat' };
  const search = { type: 'web_search_call', status: 'completed', id: 'ws_123' };
  const chunk = { additional_kwargs: { tool_outputs: [search] } };
  observe(chunk, { ...meta, hide_sequential_outputs: true });
  observe({ content: [{ type: 'text', text: 'No search' }] }, meta);
  assert.equal(streamed.length, 0);
  observe(chunk, meta);
  observe(chunk, meta);
  const annotation = { type: 'url_citation', url: 'https://example.org/doc', title: 'Docs' };
  observe({ response_metadata: { output: [
    search, { ...search, id: 'ws_2' }, { ...search, id: 'fail', status: 'failed' },
    { type: 'message', content: [{ type: 'output_text', annotations: [
      annotation, annotation, { ...annotation, url: 'javascript:bad' }, { ...annotation, url: 'https://a:b@example.org/' },
    ] }] },
  ] } }, meta);
  assert.deepEqual(streamed.map((a) => a.web_search.hostedActions), [1, 2]);
  assert.equal(artifacts.length, 1);
  const saved = await artifacts[0];
  assert.equal(saved.web_search.turn, undefined);
  assert.equal(saved.toolCallId, streamed[0].toolCallId);
  assert.deepEqual(saved.web_search.organic.map((r) => r.link), [annotation.url]);
});
