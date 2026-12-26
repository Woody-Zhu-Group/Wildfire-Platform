import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
// @ts-expect-error: plain ES module script without type declarations
import { checkGateway, gateway, origin } from '../scripts/pages.mjs';

const nginx = readFileSync(new URL('../../deploy/nginx/accounts-pages.conf', import.meta.url), 'utf8');
const headers = Object.fromEntries([...nginx.matchAll(/add_header (Access-Control-[\w-]+) "([^"]+)" always;/g)]
  .map(match => [match[1], match[2]]));

test('the Pages readiness check requires credentialed access, protected services and a working login route', async () => {
  const calls: string[] = [];
  const stub = async (url: string, init: RequestInit) => {
    assert.equal(new URL(url).origin, gateway);
    assert.equal(new Headers(init.headers).get('origin'), origin);
    assert.equal(init.redirect, 'error');
    calls.push(url);
    if (init.method === 'OPTIONS') return new Response(null, { status: 204, headers });
    if (init.method === 'POST') {
      assert.equal(url, gateway + '/api/auth/pages/start');
      assert.deepEqual(JSON.parse(String(init.body)), { return_to: '/invalid' });
      return Response.json({ error: { code: 'invalid_return_path' } }, { status: 422, headers });
    }
    return new Response(null, { status: 401, headers });
  };
  await checkGateway(stub);
  assert.equal(calls.length, 10);
  await assert.rejects(checkGateway(async () => new Response(null, { status: 404 })), /returned 404/);
  await assert.rejects(checkGateway(async () => new Response(null, { status: 204, headers: {
    ...headers, 'Access-Control-Allow-Origin': '*',
  } })), /authenticated Pages/);
  await assert.rejects(checkGateway(async (url: string, init: RequestInit) =>
    url.endsWith('/health') ? new Response(null, { status: 200, headers }) : stub(url, init)), /expected 401/);
});
