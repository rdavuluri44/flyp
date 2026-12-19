import adapter from '@sveltejs/adapter-static';
import { sveltekit } from '@sveltejs/kit/vite';
import { defineConfig } from 'vitest/config';

// In development the API runs on port 8000 and the client on 5173; `localhost` counts as a secure origin for
// passkeys. In deployment both are served from one origin.
export default defineConfig({
	// A static single-page app: no server-side rendering, all server logic in the Flyp API.
	plugins: [sveltekit({ adapter: adapter({ fallback: 'index.html', strict: true }) })],
	server: {
		port: 5173,
		strictPort: true,
		proxy: { '/api': { target: 'http://127.0.0.1:8000', changeOrigin: false } }
	},
	test: {
		include: ['src/**/*.test.ts'],
		environment: 'node'
	}
});
