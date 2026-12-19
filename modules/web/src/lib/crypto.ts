// The space key in the browser (WebCrypto only).
//
// Each user's space key is 32 random bytes made here. For every passkey, the browser derives a wrapping key from
// that passkey's PRF output with HKDF-SHA-256 (salt: the passkey's credential id; info: "flyp/space-key-wrap/v1")
// and encrypts the space key with AES-256-GCM (random 12-byte IV; additional data "flyp/space-key/v1"). Only that
// wrapped copy goes to the server. The PRF output and the space key never leave the browser.
// The same construction is used by the API's tests (modules/flyp-api/tests/conftest.py).

export const WRAP_INFO = 'flyp/space-key-wrap/v1';
export const WRAP_AAD = 'flyp/space-key/v1';
export const SPACE_KEY_BYTES = 32;

export type WrappedKey = { iv: string; ciphertext: string; version: number };

const enc = new TextEncoder();

/** Copies into a fresh ArrayBuffer, which every WebCrypto call accepts. */
function buf(data: Uint8Array): ArrayBuffer {
	const out = new ArrayBuffer(data.byteLength);
	new Uint8Array(out).set(data);
	return out;
}

export function toB64url(data: ArrayBuffer | Uint8Array): string {
	const bytes = data instanceof Uint8Array ? data : new Uint8Array(data);
	let s = '';
	for (const b of bytes) s += String.fromCharCode(b);
	return btoa(s).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

export function fromB64url(text: string): Uint8Array {
	if (!/^[A-Za-z0-9_-]*$/.test(text)) throw new Error('not base64url');
	const s = atob(text.replace(/-/g, '+').replace(/_/g, '/') + '='.repeat((4 - (text.length % 4)) % 4));
	const out = new Uint8Array(s.length);
	for (let i = 0; i < s.length; i++) out[i] = s.charCodeAt(i);
	return out;
}

export function newSpaceKey(): Uint8Array {
	return crypto.getRandomValues(new Uint8Array(SPACE_KEY_BYTES));
}

/** The AES-GCM key that wraps the space key for one passkey. Not extractable. */
export async function wrappingKey(prfOutput: Uint8Array, credentialId: Uint8Array): Promise<CryptoKey> {
	if (prfOutput.byteLength !== 32) throw new Error('PRF output must be 32 bytes');
	const ikm = await crypto.subtle.importKey('raw', buf(prfOutput), 'HKDF', false, ['deriveKey']);
	return crypto.subtle.deriveKey(
		{ name: 'HKDF', hash: 'SHA-256', salt: buf(credentialId), info: buf(enc.encode(WRAP_INFO)) },
		ikm,
		{ name: 'AES-GCM', length: 256 },
		false,
		['encrypt', 'decrypt']
	);
}

export async function wrapSpaceKey(
	spaceKey: Uint8Array,
	prfOutput: Uint8Array,
	credentialId: Uint8Array,
	iv: Uint8Array = crypto.getRandomValues(new Uint8Array(12))
): Promise<WrappedKey> {
	if (spaceKey.byteLength !== SPACE_KEY_BYTES) throw new Error('space key must be 32 bytes');
	const key = await wrappingKey(prfOutput, credentialId);
	const ct = await crypto.subtle.encrypt(
		{ name: 'AES-GCM', iv: buf(iv), additionalData: buf(enc.encode(WRAP_AAD)) },
		key,
		buf(spaceKey)
	);
	return { iv: toB64url(iv), ciphertext: toB64url(ct), version: 1 };
}

/** Throws if the passkey is not the one this copy was wrapped for, or the copy was changed. */
export async function unwrapSpaceKey(
	wrapped: WrappedKey,
	prfOutput: Uint8Array,
	credentialId: Uint8Array
): Promise<Uint8Array> {
	if (wrapped.version !== 1) throw new Error('unknown wrapped key version');
	const key = await wrappingKey(prfOutput, credentialId);
	const plain = await crypto.subtle.decrypt(
		{ name: 'AES-GCM', iv: buf(fromB64url(wrapped.iv)), additionalData: buf(enc.encode(WRAP_AAD)) },
		key,
		buf(fromB64url(wrapped.ciphertext))
	);
	return new Uint8Array(plain);
}

/** Removes every `prf` entry from the extension results and returns the PRF output (if any) separately. The API
 * refuses any posted response that still contains `prf`. */
export function stripPrf(extensionResults: Record<string, unknown>): {
	posted: Record<string, unknown>;
	prfOutput: Uint8Array | null;
} {
	const posted: Record<string, unknown> = {};
	let prfOutput: Uint8Array | null = null;
	for (const [name, value] of Object.entries(extensionResults ?? {})) {
		if (name.toLowerCase() === 'prf') {
			const first = (value as { results?: { first?: ArrayBuffer | Uint8Array } })?.results?.first;
			if (first) prfOutput = new Uint8Array(first instanceof Uint8Array ? first : new Uint8Array(first));
			continue;
		}
		posted[name] = value;
	}
	return { posted, prfOutput };
}

/** Overwrites a secret in memory once it is no longer needed (best effort: JavaScript may hold copies). */
export function forget(secret: Uint8Array | null | undefined): void {
	if (secret) secret.fill(0);
}
