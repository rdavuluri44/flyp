// Plain-language text for the API's refusal codes and the browser's passkey errors.
import { ApiError } from './api';

const API: Record<string, string> = {
	username_taken: 'That name is already in use. Choose another.',
	username_invalid: 'Use 2 to 32 small letters, digits, dots, dashes or underscores, starting with a letter or digit.',
	passkey_not_verified: 'That passkey could not be checked. Try again, or use another passkey.',
	challenge_invalid: 'That took too long. Please try again.',
	not_signed_in: 'Please sign in.',
	session_expired: 'Your session has ended. Please sign in again.',
	prf_output_posted: 'The browser sent something it must not send. Please reload the page and try again.',
	passkey_not_proven: 'Please touch that passkey again.',
	wrapped_key_exists: 'That passkey already unlocks your space.',
	space_closed_by_duress: 'This space is closed. Only your key-trustees can help you recover it.',
	pin_invalid: 'The PIN must be digits only, at least 6 of them.',
	passkey_exists: 'That passkey is already registered.',
	too_many_passkeys: 'You have registered the most passkeys allowed.',
	origin_refused: 'This request was refused. Open Flyp from its own address.',
	unknown_passkey: 'That passkey is not registered to you.',
	bad_wrapped_key: 'Something went wrong while protecting your key. Please try again.',
	bad_encoding: 'Something went wrong. Please try again.',
	bad_credential: 'Something went wrong. Please try again.'
};

export function explain(error: unknown): string {
	if (error instanceof ApiError) return API[error.code] ?? 'The server could not do that. Please try again.';
	if (error instanceof DOMException) {
		if (error.name === 'NotAllowedError') return 'The passkey request was cancelled or timed out.';
		if (error.name === 'InvalidStateError') return 'That passkey is already registered here.';
		if (error.name === 'OperationError') return 'Your space could not be unlocked with that passkey.';
		if (error.name === 'SecurityError') return 'Passkeys need a secure (https) address.';
	}
	if (error instanceof Error) return error.message;
	return 'Something went wrong.';
}
