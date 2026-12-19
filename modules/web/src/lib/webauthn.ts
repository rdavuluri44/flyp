// Passkeys with the browser's own WebAuthn API (no library). Options arrive as JSON from the API (binary values in
// base64url); responses go back as JSON with the PRF output removed (see stripPrf).
import { fromB64url, stripPrf, toB64url } from './crypto';

type Json = Record<string, any>;

function bytes(text: string): ArrayBuffer {
	const b = fromB64url(text);
	const out = new ArrayBuffer(b.byteLength);
	new Uint8Array(out).set(b);
	return out;
}

function prfInput(ext: Json | undefined): AuthenticationExtensionsClientInputs {
	const first = ext?.prf?.eval?.first;
	if (!first) throw new Error('the server sent no PRF input');
	return { prf: { eval: { first: bytes(first) } } } as AuthenticationExtensionsClientInputs;
}

function descriptors(list: Json[] | undefined): PublicKeyCredentialDescriptor[] | undefined {
	return list?.map((c) => ({ type: 'public-key', id: bytes(c.id), transports: c.transports }));
}

export function creationOptions(o: Json): PublicKeyCredentialCreationOptions {
	return {
		rp: o.rp,
		user: { id: bytes(o.user.id), name: o.user.name, displayName: o.user.displayName },
		challenge: bytes(o.challenge),
		pubKeyCredParams: o.pubKeyCredParams,
		timeout: o.timeout,
		excludeCredentials: descriptors(o.excludeCredentials),
		authenticatorSelection: o.authenticatorSelection,
		attestation: o.attestation,
		// PRF is always asked for at creation: some passkeys only offer it later if asked now.
		extensions: prfInput(o.extensions)
	};
}

export function requestOptions(o: Json): PublicKeyCredentialRequestOptions {
	return {
		challenge: bytes(o.challenge),
		timeout: o.timeout,
		rpId: o.rpId,
		allowCredentials: descriptors(o.allowCredentials),
		userVerification: o.userVerification,
		extensions: prfInput(o.extensions)
	};
}

export type PasskeyResult = { credential: Json; credentialId: Uint8Array; prfOutput: Uint8Array | null };

/** Turns a PublicKeyCredential into the JSON the API verifies, without the PRF output. */
export function serialize(cred: PublicKeyCredential): PasskeyResult {
	const r = cred.response as AuthenticatorAttestationResponse & AuthenticatorAssertionResponse;
	const response: Json = { clientDataJSON: toB64url(r.clientDataJSON) };
	if ('attestationObject' in r && r.attestationObject) {
		response.attestationObject = toB64url(r.attestationObject);
		response.transports = typeof r.getTransports === 'function' ? r.getTransports() : [];
	} else {
		response.authenticatorData = toB64url(r.authenticatorData);
		response.signature = toB64url(r.signature);
		response.userHandle = r.userHandle ? toB64url(r.userHandle) : null;
	}
	const { posted, prfOutput } = stripPrf(cred.getClientExtensionResults() as Record<string, unknown>);
	const rawId = new Uint8Array(cred.rawId);
	return {
		credential: {
			id: cred.id,
			rawId: toB64url(rawId),
			type: cred.type,
			response,
			authenticatorAttachment: cred.authenticatorAttachment ?? null,
			clientExtensionResults: posted
		},
		credentialId: rawId,
		prfOutput
	};
}

export async function createPasskey(options: Json): Promise<PasskeyResult> {
	const cred = (await navigator.credentials.create({ publicKey: creationOptions(options) })) as PublicKeyCredential;
	if (!cred) throw new Error('no passkey was made');
	return serialize(cred);
}

export async function usePasskey(options: Json): Promise<PasskeyResult> {
	const cred = (await navigator.credentials.get({ publicKey: requestOptions(options) })) as PublicKeyCredential;
	if (!cred) throw new Error('no passkey was used');
	return serialize(cred);
}

export function passkeysAvailable(): boolean {
	return typeof window !== 'undefined' && window.isSecureContext && 'PublicKeyCredential' in window;
}
