// Calls to the Flyp API on the same origin. The session is an HttpOnly cookie the browser sends by itself.

export class ApiError extends Error {
	constructor(
		public code: string,
		public status: number
	) {
		super(code);
	}
}

export type Space = {
	state: 'new' | 'setting_up' | 'ready' | 'closed_by_duress';
	min_passkeys: number;
	wrapped_count: number;
	duress_pin: boolean;
	passkeys: { credential_id: string; label: string; has_wrapped_key: boolean }[];
};

export type Fetch = typeof fetch;

export function client(fetcher: Fetch = (...a) => fetch(...a)) {
	async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
		const res = await fetcher('/api/' + path, {
			method,
			credentials: 'same-origin',
			headers: body === undefined ? {} : { 'Content-Type': 'application/json' },
			body: body === undefined ? undefined : JSON.stringify(body)
		});
		let data: any = null;
		try {
			data = await res.json();
		} catch {
			/* not JSON */
		}
		if (!res.ok) throw new ApiError(data?.error ?? 'server_error', res.status);
		return data as T;
	}
	return {
		get: <T>(path: string) => call<T>('GET', path),
		post: <T>(path: string, body: unknown = {}) => call<T>('POST', path, body),
		put: <T>(path: string, body: unknown) => call<T>('PUT', path, body),
		del: <T>(path: string) => call<T>('DELETE', path)
	};
}

export type Api = ReturnType<typeof client>;
