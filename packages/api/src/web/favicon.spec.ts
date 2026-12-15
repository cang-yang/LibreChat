import express from 'express';
import request from 'supertest';
import { createSourceIconHandler } from './favicon';

function serve(upstream: Parameters<typeof createSourceIconHandler>[0]) {
  return express().get('/icon/:domain', createSourceIconHandler(upstream));
}

describe('source icons', () => {
  it('uses a fixed origin, strips client context, and caches by normalized domain', async () => {
    const png = Uint8Array.from([137, 80, 78, 71, 13, 10, 26, 10, 0]);
    const upstream = jest.fn(
      async (_url: URL | RequestInfo, _init?: RequestInit) =>
        new Response(png, { headers: { 'Content-Type': 'image/png' } }),
    );
    const app = serve(upstream);
    await request(app)
      .get('/icon/GitHub.com')
      .set('Cookie', 'test=value')
      .expect(200)
      .expect('Content-Type', /image\/png/);
    await request(app).get('/icon/github.com').expect(200);
    expect(upstream).toHaveBeenCalledTimes(1);
    const [input, init] = upstream.mock.calls[0];
    const url = new URL(String(input));
    expect(url.origin).toBe('https://t3.gstatic.com');
    expect(url.searchParams.get('fallback_opts')).toBe('TYPE,SIZE,URL');
    expect(url.searchParams.get('url')).toBe('https://github.com');
    expect(init?.headers).toBeUndefined();
    expect(init?.redirect).toBe('error');
  });

  it('does not fetch private addresses, malformed names or URLs', async () => {
    const upstream = jest.fn();
    const app = serve(upstream);
    for (const value of ['localhost', '127.0.0.1', 'thing.local', 'a@host.com', 'site.com/path']) {
      await request(app)
        .get(`/icon/${encodeURIComponent(value)}`)
        .expect(404);
    }
    expect(upstream).not.toHaveBeenCalled();
  });

  it('caches missing icons but lets temporary outages recover', async () => {
    const upstream = jest
      .fn()
      .mockRejectedValueOnce(new Error('offline'))
      .mockResolvedValueOnce(new Response(null, { status: 404 }));
    const app = serve(upstream);
    await request(app).get('/icon/sample.org').expect(503);
    await request(app).get('/icon/sample.org').expect(404);
    await request(app).get('/icon/sample.org').expect(404);
    expect(upstream).toHaveBeenCalledTimes(2);
  });

  it('never serves an oversized or non-PNG response', async () => {
    for (const body of ['<html>', 'x'.repeat(20000)]) {
      const app = serve(
        async () => new Response(body, { headers: { 'Content-Type': 'image/png' } }),
      );
      expect((await request(app).get('/icon/sample.org')).status).toBe(404);
    }
  });
});
