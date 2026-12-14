import { describe, expect, it } from 'vitest';
import { client } from './api';
import { explain } from './messages';
import { ApiError } from './api';
import { author, guessKind, inOrder, newestFirst, replyRoute, utc, type Item } from './utc';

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
