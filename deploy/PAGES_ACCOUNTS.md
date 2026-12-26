# Signed-in GitHub Pages

Keep the existing project URL and the GitHub Pages source `main /docs`. GitHub
serves the React application. The existing AWS accounts distribution handles
Cognito, sessions, the admin API and protected business requests. No frontend
files need to be copied to the backend host. Leave the existing same-origin
distribution available for rollback during the transition.

| Setting | Value |
|---|---|
| Frontend | `https://woody-zhu-group.github.io/Wildfire-Platform/` |
| AWS gateway | `https://d2mn6we9yadla.cloudfront.net` |
| Registered Cognito callback | `https://d2mn6we9yadla.cloudfront.net/auth/callback` |
| Administrator console | `https://woody-zhu-group.github.io/Wildfire-Platform/?view=admin` |

## Before switching

1. Confirm the organization controls **every site and script** on
   `woody-zhu-group.github.io`. Browser origins have no path component. Any
   project publishing JavaScript on that host has the same browser authority
   as this project. If there are untrusted publishers, isolate the origin
   before enabling authenticated access. Treat the signed-in site's source,
   compiled assets, demo and bundled data as public. Restrict any separate
   public API entry independently.
2. Keep the existing database, issuer, secret and `ACCOUNTS_PUBLIC_ORIGIN`
   unchanged. Deploy the updated accounts service. No schema migration or new
   Cognito redirect URI is needed. Set only the site URL in the service environment.

   ```dotenv
   ACCOUNTS_PAGES_URL=https://woody-zhu-group.github.io/Wildfire-Platform/
   ```

   Restart the accounts unit. Enabling the Pages URL changes outgoing links,
   so pause invitations and reviews until the frontend is live. Keep the old
   distribution serving existing invitation links during the transition.
3. Review the running Nginx configuration against
   [accounts-gateway.conf](nginx/accounts-gateway.conf). Preserve any existing
   AWS origin verification and upstream settings. Apply its optional location
   includes and install [accounts-pages.conf](nginx/accounts-pages.conf) as
   `/etc/nginx/wildfire/accounts-pages.conf`. Run `sudo nginx -t` before
   `sudo systemctl reload nginx`. Send `/auth/*` and `/api/*` through the
   gateway with caching disabled, including errors. Forward OPTIONS, Origin,
   cookies, CSRF, preflight headers and query strings. Pass Set-Cookie, CORS
   headers and redirects back unchanged. Never add wildcard or duplicate CORS.
4. From `website/` with Node 24, run `npm ci`, then `npm run check:pages`.
   It checks preflights, anonymous denials for every API, and a rejected
   login destination. A failure blocks the switch. No live sign-in or email
   is needed for these checks.

## Publish and verify

The `signedIn` flag in [pages.json](../website/pages.json) controls the
branch build. After the gateway checks pass, set `signedIn` to true. Leave `contactEmail`
empty until a public address is approved. Keep existing mail settings.
The first command below verifies the gateway without modifying the build.

```sh
cd website
npm run check:pages
npm run build
npm test
node ../deploy/cloudfront/check-csp.mjs ../docs/index.html
git add pages.json ../docs/index.html ../docs/assets/workspace
```

Review and land that change on main. Keep the current Pages source. Do not
run the legacy redirect workflow. Later `npm run build` and the freshness
test use the tracked setting. `npm run build:pages` always produces a signed
preview in `dist/pages/` without touching the publication.

Verify the published site in a new browser session. Sign in with MFA, open
the workspace and refresh the page. Test Ask only with an authorized budget. Check
invitation identity binding, suspension, sign-out and a direct console reload.
Check the deployed origin for any direct access to older public endpoints.
To roll back, revert the publication commit, unset `ACCOUNTS_PAGES_URL`,
restart accounts, remove the optional CORS snippet and test and reload Nginx.
This restores the previous **anonymous** Pages build. Preserve account data.

## Browser behavior

Pages uses `?view=...` routes. Login starts via a credentialed POST to
`/api/auth/pages/start`. The AWS callback sends a sealed response in a URL
fragment to the fixed Pages root. The client removes the fragment and POSTs
it to `/api/auth/pages/finish`. Only the browser that started the flow can
consume it, once, within the original flow expiry. The server verifies PKCE,
the nonce and identity before creating a session. The session and flow use
separate Secure, HttpOnly, SameSite=None, Partitioned cookies scoped to the
gateway. No session token is put in a URL or JavaScript storage. Browser
policies that block even partitioned cookies can prevent sign-in.
See [MDN on partitioned cookies](https://developer.mozilla.org/en-US/docs/Web/Privacy/Guides/Third-party_cookies/Partitioned_cookies)
and [credentialed CORS](https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/CORS).

The CI suite runs the regular same-origin browser tests and a separate
two-site test using `https://127.0.0.1:8444/Wildfire-Platform/` and
`https://localhost:8443`. Reproduce the latter by building both
`npm run build:accounts` and
`PAGES_TEST_GATEWAY=https://localhost:8443 npm run build:pages`, adding
`--pages website/dist/pages` to the [staging command](../services/accounts/README.md)
and running from the repository root with a fresh staging database.

```sh
ACCOUNTS_TEST_PAGES=1 ACCOUNTS_STAGING_URL=https://localhost:8443 \
  pytest tests/accounts/test_staging_flow.py -k pages_cross_site
```
