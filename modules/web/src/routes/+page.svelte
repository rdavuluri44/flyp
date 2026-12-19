<script lang="ts">
	import { onMount, tick } from 'svelte';
	import { ApiError, client, type Space } from '../lib/api';
	import { createFlow, NO_PRF } from '../lib/flow';
	import { explain } from '../lib/messages';
	import { createPasskey, passkeysAvailable, usePasskey } from '../lib/webauthn';

	type View = 'loading' | 'signin' | 'register' | 'setup' | 'locked' | 'home' | 'duress' | 'unsupported';

	const api = client();
	const flow = createFlow(api, { create: createPasskey, use: usePasskey });

	let view: View = $state('loading');
	let busy = $state(false);
	let error = $state('');
	let notice = $state('');
	let user: { username: string; display_name: string } | null = $state(null);
	let space: Space | null = $state(null);
	let duressMessage = $state('');

	let username = $state('');
	let displayName = $state('');
	let pin = $state('');
	let newLabel = $state('');
	let duressPin = $state('');
	let heading: HTMLElement | undefined = $state();

	async function show(next: View) {
		view = next;
		await tick();
		heading?.focus();
	}

	function place(s: Space | null) {
		space = s;
		if (!s) return show('signin');
		if (s.state === 'closed_by_duress') return show('home');
		if (s.state !== 'ready') return show('setup');
		return show(flow.isUnlocked() ? 'home' : 'locked');
	}

	async function run(task: () => Promise<void>) {
		busy = true;
		error = '';
		notice = '';
		try {
			await task();
		} catch (e) {
			error = explain(e);
			if (e instanceof ApiError && e.status === 401) {
				flow.lock();
				user = null;
				await show('signin');
			}
		} finally {
			busy = false;
		}
	}

	onMount(async () => {
		if (!passkeysAvailable()) return show('unsupported');
		try {
			const s = await api.get<any>('session');
			user = s.user;
			await place(s.space);
		} catch {
			await show('signin');
		}
	});

	const signIn = () =>
		run(async () => {
			const out = await flow.signIn(username, pin);
			pin = '';
			if (out.kind === 'key_deleted') {
				user = null;
				space = null;
				duressMessage = out.message;
				return show('duress');
			}
			user = out.user;
			await place(out.space);
		});

	const register = () =>
		run(async () => {
			try {
				const out = await flow.register(username, displayName || username);
				user = out.user;
				await place(out.space);
			} catch (e) {
				// The account may exist even if the first passkey could not unlock a space.
				try {
					const s = await api.get<any>('session');
					user = s.user;
					await place(s.space);
				} catch {
					/* not signed in */
				}
				throw e;
			}
		});

	const addPasskey = () =>
		run(async () => {
			const s = await flow.addPasskey(newLabel || 'Passkey', space?.state === 'new');
			newLabel = '';
			notice = 'Passkey added. It can now unlock your space.';
			await place(s);
		});

	const unlock = () =>
		run(async () => {
			if (!(await flow.unlock())) throw new Error('No key for that passkey. Use another of your passkeys.');
			await show('home');
		});

	const setDuressPin = () =>
		run(async () => {
			await api.put('duress-pin', { pin: duressPin });
			duressPin = '';
			notice = 'Duress PIN saved.';
			if (space) space.duress_pin = true;
		});

	const clearDuressPin = () =>
		run(async () => {
			await api.del('duress-pin');
			notice = 'Duress PIN switched off.';
			if (space) space.duress_pin = false;
		});

	const signOut = () =>
		run(async () => {
			await flow.signOut();
			user = null;
			space = null;
			await show('signin');
		});
</script>

<header class="bar">
	<img src="/brand/logo.svg" alt="Flyp" class="logo" />
	{#if user}
		<span class="who">{user.display_name}</span>
		<button class="link" onclick={signOut} disabled={busy}>Sign out</button>
	{/if}
</header>

<main>
	<p class="status" role="status" aria-live="polite">{busy ? 'Working…' : notice}</p>
	{#if error}<p class="error" role="alert">{error}</p>{/if}

	{#if view === 'loading'}
		<p>Loading…</p>
	{:else if view === 'unsupported'}
		<h1 tabindex="-1" bind:this={heading}>This browser cannot use passkeys here</h1>
		<p>Flyp signs you in with a passkey, which needs a secure (https) address and a current browser.</p>
	{:else if view === 'signin'}
		<h1 tabindex="-1" bind:this={heading}>Sign in</h1>
		<form onsubmit={(e) => { e.preventDefault(); signIn(); }}>
			<label for="u">Your Flyp name</label>
			<input id="u" bind:value={username} autocomplete="username webauthn" required autocapitalize="none" />
			<label for="p">PIN <span class="hint">(only if you use one)</span></label>
			<input id="p" bind:value={pin} inputmode="numeric" autocomplete="off" type="password" />
			<button type="submit" disabled={busy}>Sign in with a passkey</button>
		</form>
		<p>New here? <button class="link" onclick={() => show('register')}>Create an account</button></p>
	{:else if view === 'register'}
		<h1 tabindex="-1" bind:this={heading}>Create your account</h1>
		<p>
			You sign in with passkeys, not a password. Your space is locked with a key that only your passkeys can open;
			nobody running this server can open it.
		</p>
		<form onsubmit={(e) => { e.preventDefault(); register(); }}>
			<label for="ru">Flyp name</label>
			<input id="ru" bind:value={username} autocomplete="username" required autocapitalize="none" />
			<label for="rd">Your name, as others see it</label>
			<input id="rd" bind:value={displayName} autocomplete="name" />
			<button type="submit" disabled={busy}>Create a passkey</button>
		</form>
		<p><button class="link" onclick={() => show('signin')}>I already have an account</button></p>
	{:else if view === 'setup' && space}
		<h1 tabindex="-1" bind:this={heading}>Register a second passkey</h1>
		<p>
			Each passkey holds its own copy of your space key. Register at least {space.min_passkeys}, for example your
			phone and a security key, so that losing one does not lock you out. Your space is set up with
			{space.wrapped_count} of {space.min_passkeys}.
		</p>
		{#if space.state === 'new'}
			<p class="hint">Your first passkey could not unlock a space. {NO_PRF}</p>
		{/if}
		<form onsubmit={(e) => { e.preventDefault(); addPasskey(); }}>
			<label for="nl">Name for this passkey</label>
			<input id="nl" bind:value={newLabel} placeholder="for example: Security key" maxlength="64" />
			<button type="submit" disabled={busy}>Add a passkey</button>
		</form>
	{:else if view === 'locked'}
		<h1 tabindex="-1" bind:this={heading}>Your space is locked</h1>
		<p>Touch one of your passkeys to open it. The key is unlocked in this browser only.</p>
		<button onclick={unlock} disabled={busy}>Unlock with a passkey</button>
	{:else if view === 'home' && space}
		<h1 tabindex="-1" bind:this={heading}>Welcome{user ? `, ${user.display_name}` : ''}</h1>
		{#if space.state === 'closed_by_duress'}
			<p>This space is closed. If you nominated key-trustees, you can ask them to help you recover it.</p>
		{:else}
			<p class="next">Unified Threaded Communication comes next.</p>
			<section aria-labelledby="pk">
				<h2 id="pk">Your passkeys</h2>
				<ul>
					{#each space.passkeys as p (p.credential_id)}
						<li>{p.label || 'Passkey'} — {p.has_wrapped_key ? 'unlocks your space' : 'cannot unlock your space'}</li>
					{/each}
				</ul>
				<form onsubmit={(e) => { e.preventDefault(); addPasskey(); }}>
					<label for="nl2">Add another passkey</label>
					<input id="nl2" bind:value={newLabel} placeholder="Name for it" maxlength="64" />
					<button type="submit" disabled={busy}>Add a passkey</button>
				</form>
			</section>
			<section aria-labelledby="dp">
				<h2 id="dp">Duress PIN</h2>
				<p>
					If someone forces you to sign in, enter this PIN at sign-in. Your key is then deleted from this server,
					every session ends and your data can no longer be opened; only your key-trustees can help you recover it.
				</p>
				<p>Status: {space.duress_pin ? 'on' : 'off'}</p>
				<form onsubmit={(e) => { e.preventDefault(); setDuressPin(); }}>
					<label for="dpin">New duress PIN (digits, at least 6)</label>
					<input id="dpin" bind:value={duressPin} inputmode="numeric" type="password" autocomplete="off" />
					<button type="submit" disabled={busy}>Save duress PIN</button>
				</form>
				{#if space.duress_pin}
					<button class="link" onclick={clearDuressPin} disabled={busy}>Switch the duress PIN off</button>
				{/if}
			</section>
		{/if}
	{:else if view === 'duress'}
		<h1 tabindex="-1" bind:this={heading}>Signed out</h1>
		<p class="duress">{duressMessage}</p>
	{/if}
</main>

<style>
	:global(body) {
		margin: 0;
		font-family: system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif;
		font-size: 1.05rem;
		line-height: 1.5;
		color: #1a1a1a;
		background: #fafafa;
	}
	.bar {
		display: flex;
		align-items: center;
		gap: 1rem;
		padding: 0.75rem 1.25rem;
		background: var(--brand-primary, #1f3a5f);
		color: #fff;
	}
	.logo {
		height: 2rem;
		background: #fff;
		border-radius: 4px;
		padding: 2px 6px;
	}
	.who {
		margin-left: auto;
	}
	.bar .link {
		color: #fff;
	}
	main {
		max-width: 36rem;
		margin: 2rem auto;
		padding: 0 1.25rem;
	}
	h1:focus {
		outline: none;
	}
	form {
		display: grid;
		gap: 0.5rem;
		margin: 1rem 0;
	}
	input {
		font: inherit;
		padding: 0.6rem;
		border: 1px solid #767676;
		border-radius: 4px;
	}
	button {
		font: inherit;
		padding: 0.6rem 1rem;
		border: 0;
		border-radius: 4px;
		background: var(--brand-primary, #1f3a5f);
		color: #fff;
		cursor: pointer;
		justify-self: start;
	}
	button:focus-visible,
	input:focus-visible {
		outline: 3px solid var(--brand-accent, #e8731a);
		outline-offset: 2px;
	}
	button:disabled {
		opacity: 0.6;
		cursor: progress;
	}
	button.link {
		background: none;
		color: var(--brand-primary, #1f3a5f);
		padding: 0;
		text-decoration: underline;
	}
	.hint {
		color: #555;
		font-size: 0.95rem;
	}
	.status {
		min-height: 1.5rem;
		color: #2d5a2d;
	}
	.error {
		color: #a40000;
		border-left: 4px solid #a40000;
		padding-left: 0.75rem;
	}
	.next {
		font-size: 1.2rem;
		border-left: 4px solid var(--brand-accent, #e8731a);
		padding-left: 0.75rem;
	}
	.duress {
		font-size: 1.15rem;
	}
	section {
		margin-top: 2rem;
	}
</style>
