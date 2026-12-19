import { describe, expect, it } from 'vitest';
import {
	forget,
	fromB64url,
	newSpaceKey,
	stripPrf,
	toB64url,
	unwrapSpaceKey,
	wrapSpaceKey
} from './crypto';

const range = (start: number, n: number) => Uint8Array.from({ length: n }, (_, i) => start + i);
const hex = (b: Uint8Array) => Array.from(b, (x) => x.toString(16).padStart(2, '0')).join('');

describe('base64url', () => {
	it('round-trips and has no padding', () => {
		const data = range(0, 255);
		const text = toB64url(data);
		expect(text).not.toMatch(/[=+/]/);
		expect(fromB64url(text)).toEqual(data);
	});
	it('refuses other alphabets', () => {
		expect(() => fromB64url('ab+/')).toThrow();
	});
});

describe('space key wrapping', () => {
	const prf = range(0, 32);
	const credentialId = range(100, 16);

	it('matches the Python construction used by the API tests (fixed vector)', async () => {
		// Made with cryptography 51.0.1: HKDF-SHA256(salt=credentialId, info="flyp/space-key-wrap/v1"), AES-256-GCM,
		// additional data "flyp/space-key/v1".
		const wrapped = await wrapSpaceKey(range(50, 32), prf, credentialId, range(200, 12));
		expect(hex(fromB64url(wrapped.ciphertext))).toBe(
			'4fcda950377fb96bbc80429482138a2564c998a95b7fe23d6aa7b68473082f522dfb690c2101eb0486f73bd25bf78296'
		);
		expect(await unwrapSpaceKey(wrapped, prf, credentialId)).toEqual(range(50, 32));
	});

	it('round-trips a new random key with a random IV', async () => {
		const key = newSpaceKey();
		const a = await wrapSpaceKey(key, prf, credentialId);
		const b = await wrapSpaceKey(key, prf, credentialId);
		expect(a.iv).not.toBe(b.iv);
		expect(fromB64url(a.ciphertext).byteLength).toBe(48);
		expect(await unwrapSpaceKey(b, prf, credentialId)).toEqual(key);
	});

	it('another passkey (other PRF output or other credential id) cannot unwrap', async () => {
		const wrapped = await wrapSpaceKey(newSpaceKey(), prf, credentialId);
		await expect(unwrapSpaceKey(wrapped, range(1, 32), credentialId)).rejects.toThrow();
		await expect(unwrapSpaceKey(wrapped, prf, range(101, 16))).rejects.toThrow();
	});

	it('a changed copy is refused', async () => {
		const wrapped = await wrapSpaceKey(newSpaceKey(), prf, credentialId);
		const ct = fromB64url(wrapped.ciphertext);
		ct[0] ^= 1;
		await expect(unwrapSpaceKey({ ...wrapped, ciphertext: toB64url(ct) }, prf, credentialId)).rejects.toThrow();
	});

	it('refuses wrong sizes and versions', async () => {
		await expect(wrapSpaceKey(range(0, 16), prf, credentialId)).rejects.toThrow();
		await expect(wrapSpaceKey(newSpaceKey(), range(0, 16), credentialId)).rejects.toThrow();
		const wrapped = await wrapSpaceKey(newSpaceKey(), prf, credentialId);
		await expect(unwrapSpaceKey({ ...wrapped, version: 2 }, prf, credentialId)).rejects.toThrow();
	});
});

describe('stripPrf', () => {
	it('takes the PRF output out of what is posted', () => {
		const first = range(9, 32).buffer;
		const { posted, prfOutput } = stripPrf({ prf: { enabled: true, results: { first } }, credProps: { rk: true } });
		expect(posted).toEqual({ credProps: { rk: true } });
		expect(JSON.stringify(posted)).not.toContain('prf');
		expect(prfOutput).toEqual(range(9, 32));
	});
	it('handles results without PRF', () => {
		expect(stripPrf({})).toEqual({ posted: {}, prfOutput: null });
		expect(stripPrf({ prf: { enabled: false } })).toEqual({ posted: {}, prfOutput: null });
	});
});

describe('forget', () => {
	it('zeroes a secret', () => {
		const s = range(1, 8);
		forget(s);
		expect(s.every((b) => b === 0)).toBe(true);
	});
});
