// The sign-in and locked-space workflow in the browser (docs/guides/sign-in-and-locked-spaces.md).
// The space key lives only in this module's memory: a page reload locks the space again until a passkey is used.
import type { Api, Space } from './api';
import { ApiError } from './api';
import { forget, newSpaceKey, toB64url, unwrapSpaceKey, wrapSpaceKey, type WrappedKey } from './crypto';
import type { PasskeyResult } from './webauthn';

export type Passkeys = {
	create: (options: any) => Promise<PasskeyResult>;
	use: (options: any) => Promise<PasskeyResult>;
};

export const NO_PRF =
	'This passkey cannot unlock a Flyp space (it does not offer the PRF feature). Use a different passkey ' +
	'or browser; see the guide for those known to work.';

export type Outcome =
	| { kind: 'signed_in'; space: Space; unlocked: boolean; user: { username: string; display_name: string } }
	| { kind: 'key_deleted'; message: string };

export function createFlow(api: Api, passkeys: Passkeys) {
	let spaceKey: Uint8Array | null = null;

	/** Touch a passkey in a signed-in session; the server records the proof, the browser keeps the PRF output. */
	async function prove(credentialId = ''): Promise<{ result: PasskeyResult; wrapped: WrappedKey | null }> {
		const o = await api.post<any>('prove/options', { credential_id: credentialId });
		const result = await passkeys.use(o.options);
		const r = await api.post<any>('prove/verify', { challenge_id: o.challenge_id, credential: result.credential });
		return { result, wrapped: r.wrapped_key };
	}

	async function storeWrapped(credentialId: Uint8Array, prfOutput: Uint8Array): Promise<Space> {
		if (!spaceKey) throw new Error('the space is locked');
		const wrapped = await wrapSpaceKey(spaceKey, prfOutput, credentialId);
		forget(prfOutput);
		return api.put<Space>('space/wrapped-keys/' + toB64url(credentialId), wrapped);
	}

	async function prfFor(created: PasskeyResult): Promise<Uint8Array> {
		// Some passkeys give the PRF output at creation; most only when used. Then the same passkey is touched once
		// more, which also proves it to the server.
		const { result } = await prove(toB64url(created.credentialId));
		forget(created.prfOutput);
		if (!result.prfOutput) throw new Error(NO_PRF);
		return result.prfOutput;
	}

	return {
		isUnlocked: () => spaceKey !== null,

		async register(username: string, displayName: string) {
			const o = await api.post<any>('register/options', { username, display_name: displayName });
			const created = await passkeys.create(o.options);
			const r = await api.post<any>('register/verify', {
				challenge_id: o.challenge_id,
				credential: created.credential,
				label: 'Passkey 1'
			});
			const prf = await prfFor(created);
			spaceKey = newSpaceKey();
			const space = await storeWrapped(created.credentialId, prf);
			return { user: r.user, space };
		},

		/** `startNew`: only for a space that has no wrapped copy yet (its first passkey offered no PRF). */
		async addPasskey(label: string, startNew = false): Promise<Space> {
			if (!spaceKey && !startNew) throw new Error('Unlock your space first.');
			const o = await api.post<any>('passkeys/options');
			const created = await passkeys.create(o.options);
			await api.post('passkeys/verify', { challenge_id: o.challenge_id, credential: created.credential, label });
			const prf = await prfFor(created);
			if (!spaceKey) spaceKey = newSpaceKey();
			return storeWrapped(created.credentialId, prf);
		},

		async signIn(username: string, pin: string): Promise<Outcome> {
			const o = await api.post<any>('signin/options', { username });
			const used = await passkeys.use(o.options);
			const r = await api.post<any>('signin/verify', { challenge_id: o.challenge_id, credential: used.credential, pin });
			if (r.status === 'key_deleted') {
				forget(used.prfOutput);
				this.lock();
				return { kind: 'key_deleted', message: r.message };
			}
			const unlocked = await this.open(r.wrapped_key, used);
			return { kind: 'signed_in', space: r.space, unlocked, user: r.user };
		},

		/** Unwraps the space key with the PRF output of the passkey just used. */
		async open(wrapped: WrappedKey | null, used: PasskeyResult): Promise<boolean> {
			if (!wrapped) {
				forget(used.prfOutput);
				return false;
			}
			if (!used.prfOutput) throw new Error(NO_PRF);
			try {
				forget(spaceKey);
				spaceKey = await unwrapSpaceKey(wrapped, used.prfOutput, used.credentialId);
				return true;
			} finally {
				forget(used.prfOutput);
			}
		},

		/** After a reload: touch any of the user's passkeys to open the space again. */
		async unlock(): Promise<boolean> {
			const { result, wrapped } = await prove();
			return this.open(wrapped, result);
		},

		/** Finish setting up a space whose first passkey has no wrapped copy (for example after an interrupted
		 * registration). Only for a new space: a closed space cannot be set up again. */
		async startSpace(): Promise<Space> {
			const { result } = await prove();
			if (!result.prfOutput) throw new Error(NO_PRF);
			spaceKey = newSpaceKey();
			return storeWrapped(result.credentialId, result.prfOutput);
		},

		lock() {
			forget(spaceKey);
			spaceKey = null;
		},

		async signOut() {
			this.lock();
			try {
				await api.post('signout');
			} catch (e) {
				if (!(e instanceof ApiError)) throw e;
			}
		}
	};
}

export type Flow = ReturnType<typeof createFlow>;
