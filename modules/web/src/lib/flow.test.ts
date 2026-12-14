import { describe, expect, it } from 'vitest';
import type { Api } from './api';
import { toB64url } from './crypto';
import { createFlow, NO_PRF, type Passkeys } from './flow';

/** A pretend server and passkeys: enough to follow the browser's side of the workflow. */
function world(opts: { prf?: boolean } = {}) {
	const posted: unknown[] = [];
	const wrapped = new Map<string, any>();
	let next = 1;
	const keyOf = (id: string) => Uint8Array.from({ length: 32 }, (_, i) => (i * 7 + id.length + id.charCodeAt(0)) & 255);
	let lastUsed = '';
	const passkeys: Passkeys = {
		async create() {
			const id = new Uint8Array(16).fill(next++);
			return { credential: { id: toB64url(id), clientExtensionResults: {} }, credentialId: id, prfOutput: null };
		},
		async use(options) {
			const id = options.only ?? lastUsed;
			const raw = Uint8Array.from(atob(id.replace(/-/g, '+').replace(/_/g, '/')), (c) => c.charCodeAt(0));
			return {
				credential: { id, clientExtensionResults: {} },
				credentialId: raw,
				prfOutput: opts.prf === false ? null : keyOf(id)
			};
		}
	};
	let created = '';
	const api = {
		async post(path: string, body: any = {}) {
			posted.push(body);
			if (path === 'register/options' || path === 'passkeys/options') return { challenge_id: 'c', options: {} };
			if (path === 'register/verify' || path === 'passkeys/verify') {
				created = body.credential.id;
				return { user: { username: 'asha', display_name: 'Asha' } };
			}
			if (path === 'prove/options') return { challenge_id: 'c', options: { only: body.credential_id || created } };
			if (path === 'prove/verify') return { wrapped_key: wrapped.get(body.credential.id) ?? null };
			if (path === 'signin/options') return { challenge_id: 'c', options: { only: lastUsed } };
			if (path === 'signin/verify') {
				if (body.pin === '999999') return { status: 'key_deleted', message: 'deleted' };
				return { status: 'signed_in', space: {}, user: {}, wrapped_key: wrapped.get(body.credential.id) ?? null };
			}
			return {};
		},
		async put(path: string, body: any) {
			posted.push(body);
			wrapped.set(path.split('/').pop()!, body);
			return { state: wrapped.size >= 2 ? 'ready' : 'setting_up' };
		},
		async get() {
			return {};
		},
		async del() {
			return {};
		}
	} as unknown as Api;
	return { api, passkeys, posted, wrapped, use: (id: string) => (lastUsed = id) };
}

describe('the browser workflow', () => {
	it('registers, adds a second passkey and unlocks with either; nothing posted carries a key', async () => {
		const w = world();
		const flow = createFlow(w.api, w.passkeys);
		const { space } = await flow.register('asha', 'Asha');
		expect(space.state).toBe('setting_up');
		expect((await flow.addPasskey('Laptop')).state).toBe('ready');
		const ids = [...w.wrapped.keys()];
		for (const id of ids) {
			flow.lock();
			w.use(id);
			const out = await flow.signIn('asha', '');
			expect(out.kind === 'signed_in' && out.unlocked).toBe(true);
		}
		const text = JSON.stringify(w.posted);
		expect(text.toLowerCase()).not.toContain('prf');
		for (const id of ids) expect(text).not.toContain(toB64url(Uint8Array.from({ length: 32 }, (_, i) => (i * 7 + id.length + id.charCodeAt(0)) & 255)));
	});

	it('a duress answer locks the space and returns the message', async () => {
		const w = world();
		const flow = createFlow(w.api, w.passkeys);
		await flow.register('asha', 'Asha');
		w.use([...w.wrapped.keys()][0]);
		const out = await flow.signIn('asha', '999999');
		expect(out).toEqual({ kind: 'key_deleted', message: 'deleted' });
		expect(flow.isUnlocked()).toBe(false);
	});

	it('a passkey without PRF is refused with a plain message', async () => {
		const w = world({ prf: false });
		const flow = createFlow(w.api, w.passkeys);
		await expect(flow.register('asha', 'Asha')).rejects.toThrow(NO_PRF);
		expect(w.wrapped.size).toBe(0);
	});

	it('adding a passkey needs an unlocked space', async () => {
		const flow = createFlow(world().api, world().passkeys);
		await expect(flow.addPasskey('x')).rejects.toThrow();
	});
});
