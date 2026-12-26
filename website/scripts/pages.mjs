import { writeFile } from 'node:fs/promises';
import { pathToFileURL } from 'node:url';
import pages from '../pages.json' with { type: 'json' };

export const gateway = 'https://d2mn6we9yadla.cloudfront.net';
export const origin = 'https://woody-zhu-group.github.io';

export function publicationMode() {
  if (process.env.PAGES_TEST_GATEWAY) throw new Error('A local test gateway cannot be published.');
  if (typeof pages.signedIn !== 'boolean') throw new Error('Set signedIn in pages.json.');
  return pages.signedIn ? 'pages' : 'production';
}

export async function checkGateway(send = fetch) {
  async function check(path, expected, options = {}) {
    const reply = await send(gateway + path, {
      redirect: 'error', signal: AbortSignal.timeout(15000), ...options,
      headers: { Origin: origin, ...options.headers },
    });
    const label = (options.method || 'GET') + ' ' + path;
    if (reply.status !== expected) throw new Error(`${label} returned ${reply.status}, expected ${expected}`);
    if (reply.headers.get('access-control-allow-origin') !== origin ||
        reply.headers.get('access-control-allow-credentials') !== 'true') {
      throw new Error(`${label} does not allow authenticated Pages requests`);
    }
    return reply;
  }
  for (const [path, method] of [['/api/auth/pages/start', 'POST'], ['/api/admin/users/test', 'PATCH'],
                               ['/auth/logout', 'POST'], ['/api/agent/ask/stream', 'POST']]) {
    const reply = await check(path, 204, { method: 'OPTIONS', headers: {
      'Access-Control-Request-Method': method, 'Access-Control-Request-Headers': 'content-type,x-csrf-token',
    } });
    const allowed = key => (reply.headers.get('access-control-allow-' + key) || '').toLowerCase().split(/,\s*/);
    if (!allowed('methods').includes(method.toLowerCase()) ||
        !['content-type', 'x-csrf-token'].every(name => allowed('headers').includes(name))) {
      throw new Error('Missing preflight permissions for ' + path);
    }
  }
  await check('/api/auth/me', 401);
  for (const service of ['data-query', 'visualization', 'agent', 'risk-forecasting']) {
    await check('/api/' + service + '/health', 401);
  }
  // An unsupported destination checks that Pages login is enabled without
  // creating a login flow, contacting the identity provider or sending mail.
  const reply = await check('/api/auth/pages/start', 422, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ return_to: '/invalid' }),
  });
  if ((await reply.json()).error?.code !== 'invalid_return_path') throw new Error('Unexpected login response');
}

if (import.meta.url === pathToFileURL(process.argv[1] || '').href) {
  const email = process.argv[2];
  try {
    publicationMode();
    if (email && !/^[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}$/i.test(email)) throw new Error('Invalid public contact address');
    await checkGateway();
    if (email) {
      const updated = JSON.stringify({ signedIn: true, contactEmail: email }, null, 2);
      await writeFile(new URL('../pages.json', import.meta.url), updated + '\n');
      console.log('Pages configured. Run npm run build and npm test before committing.');
    } else console.log('Gateway ready for Pages browser testing.');
  } catch (error) {
    console.error('Pages configuration unchanged.', error.message);
    process.exitCode = 1;
  }
}
