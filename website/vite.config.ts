import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';
import publication from './pages.json' with { type: 'json' };
// @ts-expect-error Shared with the command-line deployment checks.
import { gateway as productionGateway } from './scripts/pages.mjs';
import policy from '../deploy/cloudfront/security-headers.json' with { type: 'json' };

export default defineConfig(({ mode }) => {
  const pages = mode === 'pages';
  const gateway = process.env.PAGES_TEST_GATEWAY || productionGateway;
  if (pages && process.env.PAGES_TEST_GATEWAY && gateway !== 'https://localhost:8443') {
    throw new Error('The staging gateway must be local');
  }
  const headers = policy.SecurityHeadersConfig.ContentSecurityPolicy.ContentSecurityPolicy
    .replace("connect-src 'self'", "connect-src " + gateway)
    .replace("; frame-ancestors 'none'", ""); // Only HTTP response headers can set frame-ancestors.
  return {
    base: pages ? '/Wildfire-Platform/' : mode === 'accounts' ? '/' : './',
    publicDir: false,
    define: pages ? {
      'import.meta.env.VITE_ACCOUNTS': '"on"',
      'import.meta.env.VITE_PAGES_GATEWAY': JSON.stringify(gateway),
      'import.meta.env.VITE_CONTACT_EMAIL': JSON.stringify(process.env.PAGES_TEST_GATEWAY ? 'project@example.org' : publication.contactEmail),
    } : {},
    plugins: [react(), tailwindcss(), ...(pages ? [{
      name: 'pages-security',
      transformIndexHtml(html: string) {
        // OSM requires a Referer. Share the HTTPS origin without the route or query.
        return html.replace('<head>', `<head>
    <meta http-equiv="Content-Security-Policy" content="${headers}" />
    <meta name="referrer" content="strict-origin" />`);
      },
    }] : [])],
  };
});
