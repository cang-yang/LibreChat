const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const { test } = require('node:test');

const endpoint = 'http://image-proxy.invalid/v1';
const path = require('node:path');
const source = fs.readFileSync(path.join(__dirname, '../../api/app/clients/tools/structured/OpenAIImageTools.js'), 'utf8');
const callbacks = fs.readFileSync(path.join(__dirname, '../../api/server/controllers/agents/callbacks.js'), 'utf8');

function load(code, deps, env = {}) {
  const module = { exports: {} };
  vm.runInNewContext(code, {
    module, exports: module.exports, AbortSignal, process: { env },
    require: (key) => {
      if (!(key in deps)) throw new Error(`Unexpected import ${key}`);
      return deps[key];
    },
  });
  return module.exports;
}

function fixture(opts = {}) {
  const calls = { generate: [], edit: [], save: [], warnings: [], source: [] };
  const file = { file_id: 'test-id', filepath: '/files/image.png', width: 640, height: 320 };
  const deps = {
    axios: {
      post: async (...args) => {
        calls.edit.push(args);
        if (opts.editError) throw opts.editError;
        return { data: { data: [{ b64_json: 'abcd' }] } };
      },
    },
    uuid: { v4: () => 'test-id' },
    openai: class {
      images = {
        generate: async (...args) => {
          calls.generate.push(args);
          if (opts.error) throw opts.error;
          return { data: opts.empty ? [] : [{ b64_json: 'abcd' }] };
        },
      };
    },
    'form-data': class {
      fields = [];
      append(...args) { this.fields.push(args); }
      getHeaders() { return {}; }
    },
    '@librechat/data-schemas': {
      logger: { warn: (...args) => calls.warnings.push(args), debug: () => {} },
    },
    '@librechat/agents/langchain/tools': { tool: (invoke, definition) => ({ invoke, definition }) },
    'librechat-data-provider': {
      ContentTypes: { TEXT: 'text', IMAGE_URL: 'image_url' },
      EImageOutputType: { PNG: 'png' },
      FileContext: { image_generation: 'image_generation' },
    },
    '@librechat/api': {
      oaiToolkit: {
        image_gen_oai: { description: 'Generate', schema: { properties: { background: { enum: ['auto', 'opaque'] } } } },
        image_edit_oai: { description: 'Edit', schema: {} },
      },
      extractBaseURL: (url) => url,
      isCodexImageRoute: () => true,
      imageReferenceLabel: (id) => `ref_${id.slice(-12)}`,
      assertImagePrompt: (prompt) => { if (!prompt) throw Error('Missing prompt'); },
      getImageGenClientOptions: () => ({}),
      configuredRequestBudget: () => ({}),
      resolveImageOutputFormat: (_background, format) => format,
      appendImageEditOptions: (form, opts) => {
        for (const key of ['quality', 'size']) form.append(key, opts[key]);
        form.append('output_format', opts.configuredOutputFormat);
        return opts.configuredOutputFormat;
      },
      getOutboundDispatcher: () => null,
      applyAxiosProxyConfig: () => {},
    },
    '~/server/services/Files/strategies': {
      getStrategyFunctions: () => ({
        getDownloadStream: async (_req, path) => {
          calls.source.push(path);
          if (opts.badReference) throw new Error('cannot read');
          return { bytes: 'original reference' };
        },
      }),
    },
    '~/models': { getFiles: async () => [] },
    '~/server/services/Files/process': {
      saveBase64Image: async (...args) => {
        calls.save.push(args);
        if (opts.saveError) throw new Error('do not log secret bytes');
        return file;
      },
    },
  };
  const filesKey = '~/server/services/Files/process';
  const initializedFiles = deps[filesKey];
  deps[filesKey] = {}; // CommonJS exposes partial exports while the file service initializes.
  const create = load(source, deps, {
    LC_CODEX_IMAGE_CHAT_ENDPOINT: 'New API',
    LC_CODEX_IMAGE_BASE_URL: endpoint,
    IMAGE_GEN_OAI_BASEURL: endpoint,
    IMAGE_GEN_OAI_MODEL: 'gpt-image-2',
    IMAGE_GEN_OAI_API_KEY: 'mock',
  });
  deps[filesKey] = initializedFiles;
  const [gen, edit] = create({
    req: { id: 'chat-request-id', user: { id: 'a' } }, isAgent: true,
    imageFiles: [{ file_id: 'reference', source: 'local', filename: 'ref.png', filepath: '/ref.png' }],
  });
  return { calls, gen, edit, file };
}

test('generation preserves the existing model/size/quality and awaits saved attachment', async () => {
  const { calls, gen, file } = fixture();
  assert.deepEqual(Array.from(gen.definition.schema.properties.background.enum), ['auto', 'opaque']);
  const [message, artifact] = await gen.invoke({ prompt: 'original prompt', quality: 'high', size: '1536x1024' });
  assert.equal(calls.generate.length, 1);
  const [args, options] = calls.generate[0];
  assert.equal(args.prompt, 'original prompt');
  assert.equal(args.model, 'gpt-image-2');
  assert.equal(args.quality, 'hd');
  assert.equal(args.size, '1536x1024');
  assert.equal(options.maxRetries, 0);
  assert.equal(artifact.persistedCodexImage, file);
  assert.match(message[0].text, /generated_image_id: "test-id"/);
  assert.match(calls.save[0][0], /^data:image\/png;base64,/);
  assert.equal(calls.save[0][1].context, 'image_generation');
});

test('unsupported transparent backgrounds do not issue a degraded request', async () => {
  const { calls, gen } = fixture();
  const [message] = await gen.invoke({ prompt: 'requires transparency', background: 'transparent' });
  assert.match(message, /^Error processing tool:.*transparent/);
  assert.equal(calls.generate.length, 0);
});

for (const [label, opts, reason] of [
  ['successful HTTP response with no image', { empty: true }, 'invalid_image'],
  ['upstream 502', { error: { status: 502, request_id: 'proxy-id' } }, 'provider_unavailable'],
  ['provider result stream had no image', { error: { status: 502, code: 'image_generation_failed' } }, 'invalid_image'],
  ['storage failure after generation', { saveError: true }, 'attachment_save_failed'],
]) {
  test(`reports ${label} visibly without an attachment or retry`, async () => {
    const { calls, gen } = fixture(opts);
    const [message, artifact] = await gen.invoke({ prompt: 'draw an image' });
    assert.match(message, /^Error processing tool:/);
    assert.equal(artifact.persistedCodexImage, undefined);
    assert.equal(calls.warnings[0][1].reason, reason);
    assert.equal(calls.generate.length, 1);
    assert.equal(JSON.stringify(calls.warnings).includes('secret bytes'), false);
  });
}

test('edit sends the actual reference as multipart and returns a stored file', async () => {
  const { calls, edit, file } = fixture();
  const [, artifact] = await edit.invoke({ prompt: 'change color', image_ids: ['reference'] });
  const [path, form] = calls.edit[0];
  assert.equal(path, '/images/edits');
  assert.equal(form.fields.find(([key]) => key === 'image[]')[1].bytes, 'original reference');
  assert.equal(artifact.persistedCodexImage, file);
  assert.equal(calls.generate.length, 0);
});

test('blocks all further image calls in the turn after confirmed provider moderation', async () => {
  const editError = {
    response: { status: 400, data: { error: { code: 'moderation_blocked', message: 'private detail' } } },
  };
  const { calls, gen, edit } = fixture({ editError });
  const args = { prompt: 'edit an image', image_ids: ['reference'] };
  const [error] = await edit.invoke(args);
  assert.match(error, /\[moderation_blocked\]/);
  assert.doesNotMatch(error, /private detail/);
  assert.equal(calls.warnings[0][1].reason, 'moderation_blocked');
  assert.match((await edit.invoke(args))[0], /\[moderation_blocked\]/);
  assert.match((await gen.invoke({ prompt: 'create another image' }))[0], /\[moderation_blocked\]/);
  assert.equal(calls.edit.length, 1);
  assert.equal(calls.generate.length, 0);
  assert.equal(calls.save.length, 0);
});

test('missing or unreadable reference never downgrades to text-only generation', async () => {
  for (const [image_ids, opts] of [
    [['reference', 'missing'], {}],
    [['reference'], { badReference: true }],
  ]) {
    const { calls, edit } = fixture(opts);
    const [message] = await edit.invoke({ prompt: 'change color', image_ids });
    assert.match(message, /^Error processing tool:/);
    assert.equal(calls.edit.length + calls.generate.length, 0);
  }
});

test('invented references are not resolved account-wide; a listed label can correct the call', async () => {
  const { calls, edit } = fixture();
  const [error] = await edit.invoke({ prompt: 'edit', image_ids: ['not-in-this-branch'] });
  assert.match(error, /No edit was sent.*reference.*No reupload/);
  assert.equal(calls.edit.length, 0);
  await edit.invoke({ prompt: 'edit', image_ids: ['ref_reference'] });
  assert.equal(calls.edit.length, 1);
  assert.equal(calls.source[0], '/ref.png');
});

test('a failed provider response blocks additional edit or generate submissions in this turn', async () => {
  const { calls, gen, edit } = fixture({ error: { status: 502 } });
  await gen.invoke({ prompt: 'draw' });
  await gen.invoke({ prompt: 'draw again' });
  const [message] = await edit.invoke({ prompt: 'edit', image_ids: ['reference'] });
  assert.match(message, /may have reached the provider/);
  assert.equal(calls.generate.length, 1);
  assert.equal(calls.edit.length, 0);
});

test('two invalid reference attempts exhaust the correction budget without making a provider call', async () => {
  const { calls, edit, gen } = fixture();
  await edit.invoke({ prompt: 'edit', image_ids: ['missing'] });
  await edit.invoke({ prompt: 'edit', image_ids: ['still-missing'] });
  await gen.invoke({ prompt: 'do not silently redraw from text' });
  assert.equal(calls.generate.length + calls.edit.length, 0);
});

test('closed image request has a distinct cancellation reason', async () => {
  const { calls, gen } = fixture();
  const cancel = new AbortController();
  cancel.abort();
  await gen.invoke({ prompt: 'draw an image' }, { signal: cancel.signal });
  assert.equal(calls.warnings[0][1].reason, 'cancelled');
  assert.equal(calls.save.length, 0);
});

test('both callback paths emit the saved image without saving twice', async () => {
  const calls = [];
  const exports = load(callbacks, {
    nanoid: {},
    './hostedSearch': require('../../api/server/controllers/agents/hostedSearch'),
    '@librechat/data-schemas': {},
    'librechat-data-provider': {},
    '@librechat/agents': {},
    '@librechat/api': {},
    '~/server/services/Files/Citations': {},
    '~/server/services/Files/Code/process': {},
    '~/server/services/Files/Code/preflight': {},
    '~/server/services/Files/process': { saveBase64Image: () => calls.push('save') },
  });
  for (const callback of [exports.createToolEndCallback, exports.createResponsesToolEndCallback]) {
    const artifactPromises = [];
    await callback({ req: {}, res: { headersSent: false }, artifactPromises })(
      { output: { name: 'image_gen_oai', tool_call_id: 'tool-id', artifact: {
        persistedCodexImage: { file_id: 'image-id', filepath: '/files/image.png' },
      } } },
      { run_id: 'message-id', thread_id: 'conversation-id' },
    );
    assert.equal(artifactPromises.length, 1);
    const attachment = await artifactPromises[0];
    assert.equal(attachment.file_id, 'image-id');
    assert.equal(attachment.toolCallId, 'tool-id');
    assert.equal(attachment.conversationId, 'conversation-id');
  }
  assert.deepEqual(calls, []);
});
