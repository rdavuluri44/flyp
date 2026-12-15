import { describe, expect, it } from 'vitest';
import { client } from './api';
import { explain } from './messages';
import { ApiError } from './api';
import {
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
	type Attachment,
	type Item,
	type Suggestion,
	type Task
} from './utc';

function item(over: Partial<Item> = {}): Item {
	return {
		id: 'i1',
		channel: 'mail',
		kind: 'message',
		direction: 'in',
		source: 'jmap',
		sent_at: '2026-12-14T09:00:00+00:00',
		title: 'Trip',
		preview: 'Hello',
		folder: 'inbox',
		sender_name: 'Ann',
		identity: { id: 'x', kind: 'email', value: 'ann@example.test' },
		person: { id: 'p', name: 'Ann', state: 'known' },
		subjects: [],
		tags: [],
		attachments: [],
		tasks: [],
		suggestion: null,
		can_reply: true,
		...over
	};
}

describe('UTC helpers', () => {
	it('sorts threads newest first and items in reading order', () => {
		const a = { last: item({ sent_at: '2026-12-13T09:00:00Z' }) };
		const b = { last: item({ sent_at: '2026-12-14T09:00:00Z' }) };
		expect(newestFirst([a, b])).toEqual([b, a]);
		expect(inOrder([b.last, a.last])).toEqual([a.last, b.last]);
	});

	it('names the author and the way a reply goes back', () => {
		expect(author(item())).toBe('Ann');
		expect(author(item({ direction: 'out' }))).toBe('You');
		expect(replyRoute(item())).toBe('by mail to ann@example.test');
		expect(replyRoute(item({ source: 'matrix', channel: 'whatsapp' }))).toBe('in the same WhatsApp chat');
		expect(replyRoute(item({ source: 'matrix', channel: 'matrix' }))).toBe('in the same Chat chat');
	});

	it('guesses what kind of address was typed', () => {
		expect(guessKind('ann@example.test')).toBe('email');
		expect(guessKind('@ann:chat.example.test')).toBe('matrix');
		expect(guessKind('+91 98000 00001')).toBe('phone');
		expect(guessKind('ann')).toBe('');
	});

	it('explains the UTC refusals in plain words', () => {
		expect(explain(new ApiError('utc_person_blocked', 409))).toMatch(/blocked/);
		expect(explain(new ApiError('utc_source_unavailable', 502))).toMatch(/could not be sent/);
	});
});

describe('UTC calls', () => {
	it('calls the space-scoped paths with the reply text', async () => {
		const seen: { url: string; method: string; body: unknown }[] = [];
		const fake = async (url: RequestInfo | URL, init?: RequestInit) => {
			seen.push({ url: String(url), method: init?.method ?? 'GET', body: init?.body ? JSON.parse(String(init.body)) : null });
			return new Response(JSON.stringify(item({ direction: 'out' })), { status: 200 });
		};
		const u = utc(client(fake as typeof fetch));
		await u.reply('home', 'i1', 'Thanks');
		await u.file('home', 'p1', 'Trip');
		await u.link('home', 'p1', 'p2');
		expect(seen).toEqual([
			{ url: '/api/utc/home/items/i1/reply', method: 'POST', body: { text: 'Thanks' } },
			{ url: '/api/utc/home/people/p1/file', method: 'POST', body: { name: 'Trip' } },
			{ url: '/api/utc/home/people/p1/link', method: 'POST', body: { person_id: 'p2' } }
		]);
	});

	it('turns a refusal into an ApiError with its code', async () => {
		const fake = async () => new Response(JSON.stringify({ error: 'utc_reply_empty' }), { status: 400 });
		const u = utc(client(fake as typeof fetch));
		await expect(u.reply('home', 'i1', ' ')).rejects.toMatchObject({ code: 'utc_reply_empty', status: 400 });
	});
});

describe('UTC search and attachments', () => {
	it('accepts only searchable queries', () => {
		expect(searchable('tickets')).toBe(true);
		expect(searchable(' a ')).toBe(false);
		expect(searchable('!!')).toBe(false);
		expect(searchable('x'.repeat(201))).toBe(false);
		expect(searchable('टिकट')).toBe(true);
	});

	it('says where an attachment is, or why it is not filed', () => {
		const a: Attachment = { id: 'a', name: 'x.png', media_type: 'image/png', size: 2048, kind: 'photo', state: 'filed',
			target: 'nextcloud', link: 'https://files.example.test/f/1', reason: '' };
		expect(attachmentStatus(a)).toBe('in Photos');
		expect(attachmentStatus({ ...a, kind: 'document', target: 'paperless' })).toBe('in Documents');
		expect(attachmentStatus({ ...a, state: 'waiting', link: '' }, 'requests')).toMatch(/accept the sender/);
		expect(attachmentStatus({ ...a, state: 'skipped', reason: 'too_large' })).toMatch(/too large/);
		expect(size(820)).toBe('820 bytes');
		expect(size(2048)).toBe('2 KB');
		expect(size(3 * 1024 * 1024)).toBe('3.0 MB');
	});

	it('searches inside one space, with the query encoded', async () => {
		const seen: string[] = [];
		const fake = async (url: RequestInfo | URL) => {
			seen.push(String(url));
			return new Response(JSON.stringify({ query: 'a&b', items: [], people: [], subjects: [] }), { status: 200 });
		};
		await utc(client(fake as typeof fetch)).search('home', ' train & tickets ');
		expect(seen).toEqual(['/api/utc/home/search?q=train%20%26%20tickets']);
	});
});

describe('UTC tasks from messages', () => {
	const t: Task = { id: 41, title: 'Book the hall', due: null, done: false, gone: false,
		link: 'https://tasks.example.test/tasks/41', checked_at: '2026-12-16T09:00:00+00:00' };

	it('labels a task chip with its state and due date', () => {
		const now = new Date('2026-12-16T10:00:00Z');
		expect(taskLabel(t, now)).toBe('To do: Book the hall');
		expect(taskLabel({ ...t, done: true }, now)).toBe('Done: Book the hall');
		expect(taskLabel({ ...t, due: '2026-12-24T12:00:00+00:00' }, now)).toMatch(/^To do: Book the hall, due .*24/);
		expect(taskLabel({ ...t, gone: true }, now)).toBe('Book the hall (no longer in your task list)');
	});

	it('reads the link back from a task', () => {
		expect(linkedItem('?utc=home&item=0f8fad5b-d9cb-469f-a165-70867728950e')).toEqual({
			space: 'home', item: '0f8fad5b-d9cb-469f-a165-70867728950e' });
		expect(linkedItem('?utc=Home&item=x')).toBeNull();
		expect(linkedItem('')).toBeNull();
	});

	it('asks for a task on the item, with the optional title and due date', async () => {
		const seen: { url: string; method: string; body: unknown }[] = [];
		const fake = async (url: RequestInfo | URL, init?: RequestInit) => {
			seen.push({ url: String(url), method: init?.method ?? 'GET', body: init?.body ? JSON.parse(String(init.body)) : null });
			return new Response(JSON.stringify({ task: t, created: true }), { status: 200 });
		};
		const r = await utc(client(fake as typeof fetch)).makeTask('home', 'i1', { due: '2026-12-24' });
		expect(r.created).toBe(true);
		expect(seen).toEqual([{ url: '/api/utc/home/items/i1/task', method: 'POST', body: { due: '2026-12-24' } }]);
	});

	it('explains the task refusals in plain words', () => {
		expect(explain(new ApiError('utc_tasks_unreachable', 502))).toMatch(/did not answer/);
		expect(explain(new ApiError('utc_task_due_invalid', 400))).toMatch(/due date/);
	});
});

describe('UTC task suggestions', () => {
	const s: Suggestion = { state: 'suggested', kind: 'request', title: 'Could you book the hall by Friday?',
		due: '2026-12-18', reason: [{ kind: 'request', text: 'could you book' }, { kind: 'date', text: 'by Friday' }],
		task_id: null };

	it('says why a message looks like a task', () => {
		expect(suggestionReason(s)).toBe('It says “could you book” and “by Friday”.');
		expect(suggestionReason({ ...s, reason: [{ kind: 'bill', text: 'amount due' }, { kind: 'date', text: '20/12/2026' },
			{ kind: 'time', text: '5 pm' }] })).toBe('It says “amount due”, “20/12/2026” and “5 pm”.');
		expect(suggestionReason({ ...s, reason: [] })).toBe('');
	});

	it('shows the bar only for an open suggestion on a message, in a space with a task list', () => {
		expect(showsSuggestion(item({ suggestion: s }), true)).toBe(true);
		expect(showsSuggestion(item({ suggestion: s }), false)).toBe(false);
		expect(showsSuggestion(item({ suggestion: { ...s, state: 'dismissed' } }), true)).toBe(false);
		expect(showsSuggestion(item({ suggestion: { ...s, state: 'made' } }), true)).toBe(false);
		expect(showsSuggestion(item(), true)).toBe(false);
	});

	it('shows a suggested due date as its calendar day', () => {
		const now = new Date(2026, 11, 16, 10);
		expect(dayLabel('2026-12-18', now)).toMatch(/18/);
		expect(dayLabel('2027-01-05', now)).toMatch(/2027/);
		expect(dayLabel(null, now)).toBe('');
		expect(dayLabel('friday', now)).toBe('');
	});

	it('dismisses a suggestion and lists the open ones', async () => {
		const seen: { url: string; method: string }[] = [];
		const fake = async (url: RequestInfo | URL, init?: RequestInit) => {
			seen.push({ url: String(url), method: init?.method ?? 'GET' });
			return new Response(JSON.stringify(String(url).endsWith('/suggestions') ? { items: [], on: true }
				: item({ suggestion: { ...s, state: 'dismissed' } })), { status: 200 });
		};
		const api = utc(client(fake as typeof fetch));
		expect((await api.dismissSuggestion('home', 'i1')).suggestion?.state).toBe('dismissed');
		expect((await api.suggestions('home')).on).toBe(true);
		expect(seen).toEqual([{ url: '/api/utc/home/items/i1/suggestion/dismiss', method: 'POST' },
			{ url: '/api/utc/home/suggestions', method: 'GET' }]);
	});

	it('explains the suggestion refusals in plain words', () => {
		expect(explain(new ApiError('utc_suggestion_made', 409))).toMatch(/already made/);
		expect(explain(new ApiError('utc_suggestion_not_found', 404))).toMatch(/no task suggestion/);
	});
});
