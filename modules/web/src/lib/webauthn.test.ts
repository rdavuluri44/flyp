import { describe, expect, it } from 'vitest';
import { fromB64url, toB64url } from './crypto';
import { creationOptions, requestOptions, serialize } from './webauthn';

const ab = (n: number, fill: number) => new Uint8Array(n).fill(fill).buffer;

describe('options from the API', () => {
	it('turn base64url into bytes, PRF salt included', () => {
		const o = requestOptions({
			challenge: toB64url(new Uint8Array(32).fill(1)),
			rpId: 'localhost',
			allowCredentials: [{ id: toB64url(new Uint8Array(16).fill(2)), type: 'public-key' }],
			userVerification: 'required',
			extensions: { prf: { eval: { first: toB64url(new Uint8Array(32).fill(3)) } } }
		});
		expect(new Uint8Array(o.challenge as ArrayBuffer)[0]).toBe(1);
		expect(new Uint8Array(o.allowCredentials![0].id as ArrayBuffer)[0]).toBe(2);
		expect(new Uint8Array((o.extensions as any).prf.eval.first)[31]).toBe(3);
	});
	it('refuse options without a PRF input', () => {
		expect(() =>
			creationOptions({ rp: {}, user: { id: 'AA', name: 'a', displayName: 'a' }, challenge: 'AA' })
		).toThrow();
	});
});

describe('serialize', () => {
	it('posts no PRF output and keeps it for the browser', () => {
		const fake = {
			id: toB64url(new Uint8Array(ab(16, 7))),
			rawId: ab(16, 7),
			type: 'public-key',
			authenticatorAttachment: 'platform',
			response: {
				clientDataJSON: ab(10, 1),
				authenticatorData: ab(37, 2),
				signature: ab(70, 3),
				userHandle: null
			},
			getClientExtensionResults: () => ({ prf: { results: { first: ab(32, 9) } } })
		} as unknown as PublicKeyCredential;
		const { credential, prfOutput, credentialId } = serialize(fake);
		expect(JSON.stringify(credential).toLowerCase()).not.toContain('prf');
		expect(credential.clientExtensionResults).toEqual({});
		expect(prfOutput).toEqual(new Uint8Array(32).fill(9));
		expect(credentialId).toEqual(new Uint8Array(16).fill(7));
		expect(fromB64url(credential.response.signature)).toEqual(new Uint8Array(70).fill(3));
	});
});
