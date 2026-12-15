import { hostedSearchAvailable, noteSearchRejection } from './hostedSearch';

describe('hosted search capabilities', () => {
  beforeEach(() => {
    jest.replaceProperty(process, 'env', {
      ...process.env,
      LC_NATIVE_SEARCH_MODELS: 'New API/old',
      LC_RESEARCH_GATEWAY: 'true',
      LC_DISCOVERY_ENDPOINT: 'New API',
      LC_RESEARCH_URL: 'http://lc-discovery:8090',
      SEARCH_SERVICE_TOKEN: 'fixture',
    });
  });

  it('does not leak the token or inherit a different endpoint capability', async () => {
    const request = jest.spyOn(globalThis, 'fetch');
    expect(await hostedSearchAvailable('Other', 'old')).toBe(false);
    process.env.LC_RESEARCH_URL = 'https://example.org';
    expect(await hostedSearchAvailable('New API', 'new')).toBe(false);
    expect(request).not.toHaveBeenCalled();
  });

  it('accepts verified new names and revokes old ones, including on timeout', async () => {
    const request = jest.spyOn(globalThis, 'fetch');
    request.mockResolvedValueOnce(new Response('{"native":true}'));
    expect(await hostedSearchAvailable('New API', 'new')).toBe(true);
    expect(request.mock.calls[0][1]?.body).toEqual('{"model":"new"}');
    request.mockResolvedValueOnce(new Response('{"native":false}'));
    expect(await hostedSearchAvailable('New API', 'old')).toBe(false);
    request.mockRejectedValueOnce(new Error('timeout'));
    expect(await hostedSearchAvailable('New API', 'old')).toBe(false);
  });

  it('suspends only the rejected route, not generic errors or other models', async () => {
    const request = jest.spyOn(globalThis, 'fetch').mockResolvedValue(new Response('{"native":true}'));
    const agent = { endpoint: 'New API', model: 'changed', model_parameters: { useResponsesApi: true } };
    noteSearchRejection(agent, Object.assign(new Error('unsupported web_search'), { status: 400 }));
    expect(await hostedSearchAvailable('New API', 'changed')).toBe(false);
    expect(request).not.toHaveBeenCalled();
    noteSearchRejection({ ...agent, model: 'other' }, Object.assign(new Error('busy'), { status: 429 }));
    expect(await hostedSearchAvailable('New API', 'other')).toBe(true);
  });
});
