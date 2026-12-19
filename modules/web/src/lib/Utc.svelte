<script lang="ts">
	// Unified Threaded Communication: threads by contact and by subject, one thread with mail and chat together,
	// Requests, Junk, the contact card, the reply box, search within the space, attachments as links and tasks made
	// from messages (into the space's own task list, Vikunja).
	// Guide: docs/guides/unified-threaded-communication.md.
	import { onMount } from 'svelte';
	import type { Api } from './api';
	import { explain } from './messages';
	import {
		CHANNEL_LABEL,
		IDENTITY_LABEL,
		attachmentStatus,
		author,
		dayLabel,
		guessKind,
		inOrder,
		linkedItem,
		newestFirst,
		replyRoute,
		searchable,
		showsSuggestion,
		size,
		suggestionReason,
		taskLabel,
		utc,
		when,
		type Card,
		type ContactThread,
		type Item,
		type SearchResult,
		type SubjectThread,
		type UtcSpace
	} from './utc';

	let { api }: { api: Api } = $props();
	const u = $derived(utc(api));

	type Tab = 'contacts' | 'subjects' | 'requests' | 'junk' | 'suggested';
	let spaces: UtcSpace[] = $state([]);
	let space = $state('');
	let tab: Tab = $state('contacts');
	let contacts: ContactThread[] = $state([]);
	let subjects: SubjectThread[] = $state([]);
	let requests: ContactThread[] = $state([]);
	let junk: Item[] = $state([]);
	let suggested: Item[] = $state([]);
	let keptDays = $state(30);
	let open: { kind: 'person'; card: Card; items: Item[] } | { kind: 'subject'; name: string; id: string; items: Item[] } | null =
		$state(null);
	let error = $state('');
	let busy = $state(false);
	let replyTo: Item | null = $state(null);
	let replyText = $state('');
	let subjectFor: Record<string, string> = $state({});
	let fileInto: Record<string, string> = $state({});
	let newIdentity = $state('');
	let newName = $state('');
	let query = $state('');
	let results: SearchResult | null = $state(null);
	let taskFor: Item | null = $state(null);
	let taskTitle = $state('');
	let taskDue = $state('');
	let taskNote = $state('');
	const hasTasks = $derived(spaces.find((s) => s.name === space)?.tasks ?? false);
	const hasSuggestions = $derived(hasTasks && (spaces.find((s) => s.name === space)?.suggestions ?? false));

	const runSearch = () =>
		run(async () => {
			results = await u.search(space, query);
		});
	const clearSearch = () => { query = ''; results = null; };

	async function run(task: () => Promise<void>) {
		busy = true;
		error = '';
		try {
			await task();
		} catch (e) {
			error = explain(e);
		} finally {
			busy = false;
		}
	}

	async function refresh() {
		if (!space) return;
		const on = spaces.find((x) => x.name === space);
		const [c, s, r, j, g] = await Promise.all([
			u.contacts(space),
			u.subjects(space),
			u.requests(space),
			u.junk(space),
			on?.tasks && on.suggestions ? u.suggestions(space) : Promise.resolve({ items: [] as Item[], on: false })
		]);
		suggested = g.items;
		contacts = newestFirst(c.threads);
		subjects = newestFirst(s.threads);
		requests = newestFirst(r.requests);
		junk = j.items;
		keptDays = j.kept_days;
	}

	onMount(() =>
		run(async () => {
			spaces = (await u.spaces()).spaces;
			const linked = linkedItem(window.location.search);
			space = linked && spaces.some((s) => s.name === linked.space) ? linked.space : (spaces[0]?.name ?? '');
			await refresh();
			if (linked && linked.space === space) {
				// Opened from a task's link back: show the message's thread.
				const it = await u.item(space, linked.item);
				if (it.person) await openPerson(it.person.id);
			}
		})
	);

	const switchSpace = () => run(async () => { open = null; results = null; await refresh(); });

	const openPerson = (id: string) =>
		run(async () => {
			const r = await u.person(space, id);
			open = { kind: 'person', card: r.person, items: inOrder(r.items) };
			newName = r.person.name;
			replyTo = null;
		});

	const openSubject = (id: string) =>
		run(async () => {
			const r = await u.subject(space, id);
			open = { kind: 'subject', name: r.subject.name, id: r.subject.id, items: inOrder(r.items) };
			replyTo = null;
		});

	async function reopen() {
		if (open?.kind === 'person') await openPerson(open.card.id);
		else if (open?.kind === 'subject') await openSubject(open.id);
		await refresh();
	}

	const accept = (id: string) => run(async () => { await u.accept(space, id); await refresh(); });
	const block = (id: string) => run(async () => { await u.block(space, id); await refresh(); if (open?.kind === 'person') await openPerson(id); });
	const unblock = (id: string) => run(async () => { await u.unblock(space, id); await reopen(); });
	const file = (id: string) =>
		run(async () => {
			await u.file(space, id, fileInto[id] ?? '');
			fileInto[id] = '';
			await refresh();
		});
	const notJunk = (id: string) => run(async () => { await u.notJunk(space, id); await refresh(); });
	const tagIntoSubject = (item: Item) =>
		run(async () => {
			await u.addSubject(space, item.id, subjectFor[item.id] ?? '');
			subjectFor[item.id] = '';
			await reopen();
		});
	const untag = (item: Item, subject: string) => run(async () => { await u.removeSubject(space, item.id, subject); await reopen(); });
	const sendReply = () =>
		run(async () => {
			if (!replyTo) return;
			await u.reply(space, replyTo.id, replyText);
			replyText = '';
			replyTo = null;
			await reopen();
		});
	const startTask = (item: Item, fromSuggestion = false) => {
		taskFor = item;
		// Made from a suggestion: the form comes filled in with its title and due date, both can be changed.
		taskTitle = fromSuggestion ? (item.suggestion?.title ?? '') : '';
		taskDue = fromSuggestion ? (item.suggestion?.due ?? '') : '';
		taskNote = '';
		replyTo = null;
	};
	const dismiss = (item: Item) =>
		run(async () => {
			await u.dismissSuggestion(space, item.id);
			if (taskFor?.id === item.id) taskFor = null;
			await reopen();
		});
	const openItem = (item: Item) => (item.person ? openPerson(item.person.id) : undefined);
	const makeTask = () =>
		run(async () => {
			if (!taskFor) return;
			const again = taskFor.tasks.some((t) => !t.gone);
			const r = await u.makeTask(space, taskFor.id, { title: taskTitle.trim() || undefined, due: taskDue || undefined, again });
			taskNote = r.created ? `Task made: ${r.task.title}` : `This message already has the task “${r.task.title}”.`;
			taskFor = null;
			await reopen();
		});
	const link = (other: string) => run(async () => { if (open?.kind === 'person') { await u.link(space, open.card.id, other); await reopen(); } });
	const unlink = (identity: string) => run(async () => { await u.unlink(space, identity); await reopen(); });
	const addIdentity = () =>
		run(async () => {
			if (open?.kind !== 'person') return;
			await u.addIdentity(space, open.card.id, guessKind(newIdentity) || 'email', newIdentity);
			newIdentity = '';
			await reopen();
		});
	const rename = () => run(async () => { if (open?.kind === 'person') { await u.rename(space, open.card.id, newName); await reopen(); } });
</script>

<section class="utc" aria-labelledby="utc-h">
	<h2 id="utc-h">Messages</h2>
	{#if error}<p class="error" role="alert">{error}</p>{/if}
	{#if taskNote}<p class="note" role="status">{taskNote}</p>{/if}
	{#if spaces.length === 0}
		<p class="hint">No space with mail or chat is set up for you yet.</p>
	{:else}
		{#if spaces.length > 1}
			<label for="utc-space">Space</label>
			<select id="utc-space" bind:value={space} onchange={switchSpace}>
				{#each spaces as s (s.name)}<option value={s.name}>{s.name}{s.kind === 'family' ? ' (family)' : ''}</option>{/each}
			</select>
		{/if}
		<form class="search" role="search" onsubmit={(e) => { e.preventDefault(); runSearch(); }}>
			<label for="utc-search" class="sr-only">Search this space</label>
			<input id="utc-search" type="search" placeholder="Search subjects, people and messages in {space}" bind:value={query} maxlength="200" />
			<button type="submit" disabled={busy || !searchable(query)}>Search</button>
			{#if results}<button type="button" class="link" onclick={clearSearch}>Clear</button>{/if}
		</form>

		{#if results}
			<section class="results" aria-label="Search results">
				<h3>Results for “{results.query}”</h3>
				{#if results.people.length}
					<p class="label">People</p>
					<ul class="list">
						{#each results.people as p (p.id)}
							<li><button class="row" onclick={() => openPerson(p.id)}><strong>{p.name}</strong>{#if p.state !== 'known'}<span class="meta">{p.state === 'blocked' ? 'blocked' : 'in Requests'}</span>{/if}</button></li>
						{/each}
					</ul>
				{/if}
				{#if results.subjects.length}
					<p class="label">Subjects</p>
					<ul class="list">
						{#each results.subjects as sub (sub.id)}
							<li><button class="row" onclick={() => openSubject(sub.id)}><strong>{sub.name}</strong><span class="meta">{sub.count} items</span></button></li>
						{/each}
					</ul>
				{/if}
				<p class="label">Messages</p>
				<ul class="list">
					{#each results.items as it (it.id)}
						<li>
							<button class="row" onclick={() => it.person && openPerson(it.person.id)} disabled={!it.person}>
								<strong>{author(it)}</strong>
								<span class="meta"><span class="chip {it.channel}">{CHANNEL_LABEL[it.channel]}</span> {when(it.sent_at)}{it.folder === 'requests' ? ' · in Requests' : ''}</span>
								<span class="preview">{it.title ? it.title + ': ' : ''}{it.preview}</span>
							</button>
						</li>
					{:else}
						<li class="hint">No messages match.</li>
					{/each}
				</ul>
			</section>
		{/if}

		<div class="tabs" role="tablist">
			<button role="tab" aria-selected={tab === 'contacts'} onclick={() => (tab = 'contacts')}>By contact</button>
			<button role="tab" aria-selected={tab === 'subjects'} onclick={() => (tab = 'subjects')}>By subject</button>
			<button role="tab" aria-selected={tab === 'requests'} onclick={() => (tab = 'requests')}>Requests ({requests.length})</button>
			<button role="tab" aria-selected={tab === 'junk'} onclick={() => (tab = 'junk')}>Junk ({junk.length})</button>
			{#if hasSuggestions}
				<button role="tab" aria-selected={tab === 'suggested'} onclick={() => (tab = 'suggested')}>Suggested tasks ({suggested.length})</button>
			{/if}
			<button class="link" onclick={() => run(refresh)} disabled={busy}>Refresh</button>
		</div>

		{#if tab === 'contacts'}
			<ul class="list">
				{#each contacts as t (t.person.id)}
					<li>
						<button class="row" onclick={() => openPerson(t.person.id)}>
							<strong>{t.person.name}</strong>
							<span class="chips">{#each t.channels as c}<span class="chip {c}">{CHANNEL_LABEL[c]}</span>{/each}</span>
							<span class="meta">{t.count} · {when(t.last.sent_at)}</span>
							<span class="preview">{author(t.last)}: {t.last.preview}</span>
						</button>
					</li>
				{:else}
					<li class="hint">No conversations yet.</li>
				{/each}
			</ul>
		{:else if tab === 'subjects'}
			<ul class="list">
				{#each subjects as t (t.subject.id)}
					<li>
						<button class="row" onclick={() => openSubject(t.subject.id)}>
							<strong>{t.subject.name}</strong>
							<span class="chips">{#each t.channels as c}<span class="chip {c}">{CHANNEL_LABEL[c]}</span>{/each}</span>
							<span class="meta">{t.count} items from {t.people} {t.people === 1 ? 'person' : 'people'}</span>
						</button>
					</li>
				{:else}
					<li class="hint">No subjects yet. Put a message into a subject from its thread.</li>
				{/each}
			</ul>
		{:else if tab === 'requests'}
			<p class="hint">People you do not know yet. Their messages wait here until you accept them.</p>
			<ul class="list">
				{#each requests as r (r.person.id)}
					<li class="request">
						<strong>{r.person.name}</strong>
						<span class="chips">{#each r.channels as c}<span class="chip {c}">{CHANNEL_LABEL[c]}</span>{/each}</span>
						<span class="preview">{r.last.title ? r.last.title + ': ' : ''}{r.last.preview}</span>
						<span class="actions">
							<button onclick={() => accept(r.person.id)} disabled={busy}>Accept</button>
							<span class="inline">
								<input aria-label="Subject to file into" placeholder="Subject" bind:value={fileInto[r.person.id]} list="utc-subjects" />
								<button onclick={() => file(r.person.id)} disabled={busy || !fileInto[r.person.id]}>File</button>
							</span>
							<button class="danger" onclick={() => block(r.person.id)} disabled={busy}>Block</button>
						</span>
					</li>
				{:else}
					<li class="hint">No requests.</li>
				{/each}
			</ul>
		{:else if tab === 'suggested'}
			<p class="hint">Messages that look like a task. Nothing becomes a task until you make it.</p>
			<ul class="list">
				{#each suggested as it (it.id)}
					<li>
						<button class="row" onclick={() => openItem(it)} disabled={!it.person}>
							<strong>{it.suggestion?.title}</strong>
							<span class="meta"><span class="chip {it.channel}">{CHANNEL_LABEL[it.channel]}</span> {author(it)} · {when(it.sent_at)}{it.suggestion?.due ? ` · due ${dayLabel(it.suggestion?.due)}` : ''}{it.folder === 'requests' ? ' · in Requests' : ''}</span>
							<span class="preview">{it.suggestion ? suggestionReason(it.suggestion) : ''}</span>
						</button>
					</li>
				{:else}
					<li class="hint">No suggested tasks.</li>
				{/each}
			</ul>
		{:else}
			<p class="hint">Spam, as the mail server judged it. It leaves this list after {keptDays} days.</p>
			<ul class="list">
				{#each junk as j (j.id)}
					<li class="request">
						<strong>{author(j)}</strong> <span class="chip {j.channel}">{CHANNEL_LABEL[j.channel]}</span>
						<span class="preview">{j.title}: {j.preview}</span>
						<span class="actions"><button onclick={() => notJunk(j.id)} disabled={busy}>Not junk</button></span>
					</li>
				{:else}
					<li class="hint">Junk is empty.</li>
				{/each}
			</ul>
		{/if}

		<datalist id="utc-subjects">{#each subjects as t (t.subject.id)}<option value={t.subject.name}></option>{/each}</datalist>

		{#if open}
			<article class="thread" aria-label="Thread">
				{#if open.kind === 'person'}
					{@const card = open.card}
					<header>
						<h3>{card.name}</h3>
						{#if card.state === 'blocked'}
							<p class="error">Blocked on every channel below. <button class="link" onclick={() => unblock(card.id)}>Unblock</button></p>
						{/if}
					</header>
					<details class="card">
						<summary>Contact card</summary>
						<form onsubmit={(e) => { e.preventDefault(); rename(); }}>
							<label for="utc-name">Name</label>
							<input id="utc-name" bind:value={newName} maxlength="200" />
							<button type="submit" disabled={busy}>Save name</button>
						</form>
						<ul>
							{#each card.identities as i (i.id)}
								<li>{IDENTITY_LABEL[i.kind] ?? i.kind}: {i.value}
									{#if card.identities.length > 1}<button class="link" onclick={() => unlink(i.id)}>Not this person</button>{/if}
								</li>
							{/each}
						</ul>
						{#if card.suggestions.length}
							<p>Maybe the same person:</p>
							<ul>
								{#each card.suggestions as sug (sug.id)}
									<li>{sug.name} <button class="link" onclick={() => link(sug.id)}>Same person: link</button></li>
								{/each}
							</ul>
						{/if}
						<form onsubmit={(e) => { e.preventDefault(); addIdentity(); }}>
							<label for="utc-id">Add a mail address, phone number or chat account</label>
							<input id="utc-id" bind:value={newIdentity} maxlength="320" />
							<button type="submit" disabled={busy || !newIdentity}>Add</button>
						</form>
						{#if card.state !== 'blocked'}
							<button class="danger" onclick={() => block(card.id)} disabled={busy}>Block on every channel</button>
						{/if}
					</details>
				{:else}
					<header><h3>{open.name}</h3></header>
				{/if}

				<ol class="items">
					{#each open.items as it (it.id)}
						<li class:out={it.direction === 'out'}>
							<div class="meta">
								<strong>{author(it)}</strong>
								<span class="chip {it.channel}">{CHANNEL_LABEL[it.channel]}</span>
								<time datetime={it.sent_at}>{when(it.sent_at)}</time>
								{#if it.folder === 'requests'}<span class="chip">waiting in Requests</span>{/if}
							</div>
							{#if it.title && it.channel === 'mail'}<div class="title">{it.title}</div>{/if}
							<p class:muted={it.kind !== 'message'}>{it.preview}</p>
							{#if showsSuggestion(it, hasTasks) && it.suggestion}
								<div class="suggestion" role="note" aria-label="Task suggestion">
									<strong>This looks like a task: make it?</strong>
									<span class="meta">{suggestionReason(it.suggestion)}{it.suggestion.due ? ` Due ${dayLabel(it.suggestion.due)}.` : ''}</span>
									<span class="inline">
										<button onclick={() => startTask(it, true)} disabled={busy}>Make</button>
										<button class="link" onclick={() => dismiss(it)} disabled={busy}>Dismiss</button>
									</span>
								</div>
							{/if}
							{#if it.tasks.length}
								<ul class="tasks" aria-label="Tasks">
									{#each it.tasks as t (t.id)}
										<li class:done={t.done} class:gone={t.gone}>
											{#if t.link && !t.gone}<a href={t.link} target="_blank" rel="noopener noreferrer">{taskLabel(t)}</a>{:else}{taskLabel(t)}{/if}
										</li>
									{/each}
								</ul>
							{/if}
							{#if it.attachments.length}
								<ul class="files" aria-label="Attachments">
									{#each it.attachments as a (a.id)}
										<li>
											{#if a.link}<a href={a.link} target="_blank" rel="noopener noreferrer">{a.name}</a>{:else}{a.name}{/if}
											<span class="meta">{size(a.size)}, {attachmentStatus(a, it.folder)}</span>
										</li>
									{/each}
								</ul>
							{/if}
							<div class="chips">
								{#each it.subjects as sub (sub.id)}
									<span class="chip subject">{sub.name} <button class="link" aria-label="Remove from {sub.name}" onclick={() => untag(it, sub.id)}>×</button></span>
								{/each}
								{#each it.tags as tag}<span class="chip">#{tag}</span>{/each}
							</div>
							<span class="inline">
								<input aria-label="Subject" placeholder="Add to subject" bind:value={subjectFor[it.id]} list="utc-subjects" />
								<button onclick={() => tagIntoSubject(it)} disabled={busy || !subjectFor[it.id]}>Add</button>
								{#if it.can_reply}<button class="link" onclick={() => (replyTo = it)}>Reply</button>{/if}
								{#if hasTasks && it.kind === 'message'}
									<button class="link" onclick={() => startTask(it)}>{it.tasks.some((t) => !t.gone) ? 'Make another task' : 'Make a task'}</button>
								{/if}
							</span>
							{#if taskFor?.id === it.id}
								<form class="task" onsubmit={(e) => { e.preventDefault(); makeTask(); }}>
									<label for="utc-task-title">Task title (leave empty to use {it.channel === 'mail' && it.title ? 'the subject' : 'the first line'})</label>
									<input id="utc-task-title" bind:value={taskTitle} maxlength="250" />
									<label for="utc-task-due">Due date (optional)</label>
									<input id="utc-task-due" type="date" bind:value={taskDue} min="2000-01-01" max="2100-12-31" />
									<span class="inline">
										<button type="submit" disabled={busy}>Make task</button>
										<button type="button" class="link" onclick={() => (taskFor = null)}>Cancel</button>
									</span>
								</form>
							{/if}
						</li>
					{/each}
				</ol>

				{#if replyTo}
					<form class="reply" onsubmit={(e) => { e.preventDefault(); sendReply(); }}>
						<label for="utc-reply">Reply to {author(replyTo)}, {replyRoute(replyTo)}</label>
						<textarea id="utc-reply" bind:value={replyText} rows="4"></textarea>
						<span class="inline">
							<button type="submit" disabled={busy || !replyText.trim()}>Send</button>
							<button type="button" class="link" onclick={() => (replyTo = null)}>Cancel</button>
						</span>
					</form>
				{/if}
			</article>
		{/if}
	{/if}
</section>

<style>
	.tabs { display: flex; flex-wrap: wrap; gap: 0.5rem; margin: 1rem 0; }
	.tabs button[aria-selected='false'] { background: #e6e6e6; color: #1a1a1a; }
	.list { list-style: none; padding: 0; margin: 0; }
	.list li { border-bottom: 1px solid #ddd; padding: 0.5rem 0; }
	.row { display: grid; width: 100%; text-align: left; background: none; color: inherit; padding: 0.25rem 0; gap: 0.1rem; }
	.preview { color: #444; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; display: block; }
	.meta { color: #555; font-size: 0.9rem; display: flex; gap: 0.5rem; align-items: center; flex-wrap: wrap; }
	.chips { display: inline-flex; gap: 0.25rem; flex-wrap: wrap; }
	.chip { font-size: 0.8rem; padding: 0 0.4rem; border-radius: 3px; background: #eee; color: #222; }
	.chip.mail { background: #dde8f5; }
	.chip.matrix { background: #e2f0e2; }
	.chip.whatsapp { background: #d4f5dc; }
	.chip.telegram { background: #dcecf8; }
	.chip.subject { background: #fbe9d7; }
	.actions, .inline { display: inline-flex; gap: 0.5rem; align-items: center; flex-wrap: wrap; margin-top: 0.25rem; }
	.request { display: grid; gap: 0.25rem; }
	.thread { margin-top: 1.5rem; border-top: 3px solid var(--brand-accent, #e8731a); padding-top: 0.5rem; }
	.items { list-style: none; padding: 0; }
	.items li { margin: 0.75rem 0; padding: 0.5rem 0.75rem; background: #fff; border: 1px solid #ddd; border-radius: 6px; }
	.items li.out { background: #f1f6fc; margin-left: 2rem; }
	.title { font-weight: 600; }
	.muted { color: #666; font-style: italic; }
	.reply { display: grid; gap: 0.5rem; }
	textarea, select { font: inherit; padding: 0.5rem; border: 1px solid #767676; border-radius: 4px; }
	.danger { background: #a40000; }
	.card { margin: 0.5rem 0 1rem; }
	.hint { color: #555; }
	.search { display: flex; gap: 0.5rem; align-items: center; margin: 1rem 0 0; }
	.search input { flex: 1; font: inherit; padding: 0.5rem; border: 1px solid #767676; border-radius: 4px; }
	.results { margin: 1rem 0; padding: 0.5rem 0.75rem; border: 1px solid #ddd; border-radius: 6px; }
	.label { font-weight: 600; margin: 0.75rem 0 0.25rem; }
	.files { list-style: none; padding: 0; margin: 0.25rem 0; }
	.files li { display: flex; gap: 0.5rem; flex-wrap: wrap; align-items: baseline; }
	.sr-only { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }
	.error { color: #a40000; }
	.note { color: #1d5e20; }
	.tasks { list-style: none; padding: 0; margin: 0.25rem 0; display: flex; gap: 0.25rem; flex-wrap: wrap; }
	.tasks li { font-size: 0.85rem; padding: 0 0.4rem; border-radius: 3px; background: #efe6f7; }
	.tasks li.done { text-decoration: line-through; background: #e6e6e6; }
	.tasks li.gone { font-style: italic; background: #f3f3f3; }
	.task { display: grid; gap: 0.25rem; margin-top: 0.5rem; max-width: 30rem; }
	.suggestion { display: grid; gap: 0.25rem; margin: 0.5rem 0; padding: 0.4rem 0.6rem; border-left: 4px solid #7a4bb0; background: #f6f1fb; border-radius: 4px; }
	.task input { font: inherit; padding: 0.4rem; border: 1px solid #767676; border-radius: 4px; }
</style>
