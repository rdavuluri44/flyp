// Unified Threaded Communication in the browser: typed calls to /api/utc and small helpers for the screens.
// All the work (taking in, the screener, sending replies) happens on the server; the browser only shows and asks.
import type { Api } from './api';

export type Channel = 'mail' | 'matrix' | 'whatsapp' | 'telegram';

export type PersonRef = { id: string; name: string; state: 'known' | 'request' | 'blocked' };

/** An attachment, kept as a link: the file itself lives in the space's Nextcloud or Paperless. */
export type Attachment = {
	id: string;
	name: string;
	media_type: string;
	size: number;
	kind: 'photo' | 'document' | 'file';
	state: 'waiting' | 'processing' | 'filed' | 'skipped' | 'failed';
	target: '' | 'nextcloud' | 'paperless';
	link: string;
	reason: string;
};

/** A task made from an item, in the space's Vikunja; its title, due date and done state as last read from there. */
export type Task = {
	id: number;
	title: string;
	due: string | null;
	done: boolean;
	gone: boolean;
	link: string;
	checked_at: string;
};

/** A task suggestion the server found on an incoming message: made into a task only when the person says so. */
export type Suggestion = {
	state: 'suggested' | 'made' | 'dismissed';
	kind: 'request' | 'bill' | 'appointment';
	title: string;
	due: string | null;
	reason: { kind: 'request' | 'bill' | 'appointment' | 'date' | 'time'; text: string }[];
	task_id: string | null;
};

export type Item = {
	id: string;
	channel: Channel;
	kind: 'message' | 'invite' | 'encrypted';
	direction: 'in' | 'out';
	source: 'jmap' | 'matrix';
	sent_at: string;
	title: string;
	preview: string;
	folder: string;
	sender_name: string;
	identity: { id: string; kind: string; value: string } | null;
	person: PersonRef | null;
	subjects: { id: string; name: string }[];
	tags: string[];
	attachments: Attachment[];
	tasks: Task[];
	suggestion: Suggestion | null;
	can_reply: boolean;
};

export type SearchResult = {
	query: string;
	items: Item[];
	people: PersonRef[];
	subjects: { id: string; name: string; count: number }[];
};

export type Card = PersonRef & {
	identities: { id: string; kind: string; value: string; display_name: string }[];
	suggestions: { id: string; name: string }[];
};

export type ContactThread = { person: PersonRef; count: number; channels: Channel[]; last: Item };
export type SubjectThread = {
	subject: { id: string; name: string };
	count: number;
	people: number;
	channels: Channel[];
	last: Item | null;
};
export type UtcSpace = {
	name: string;
	kind: string;
	channels: { mail: boolean; chat: boolean };
	tasks: boolean;
	suggestions: boolean;
};

export const CHANNEL_LABEL: Record<Channel, string> = {
	mail: 'Mail',
	matrix: 'Chat',
	whatsapp: 'WhatsApp',
	telegram: 'Telegram'
};

export const IDENTITY_LABEL: Record<string, string> = {
	email: 'Mail address',
	phone: 'Phone number',
	matrix: 'Chat account',
	whatsapp: 'WhatsApp',
	telegram: 'Telegram'
};

/** Newest first, for lists of threads. */
export function newestFirst<T extends { last: Item | null }>(threads: T[]): T[] {
	return [...threads].sort((a, b) => (b.last?.sent_at ?? '').localeCompare(a.last?.sent_at ?? ''));
}

/** Oldest first, for the items of one thread, the way a conversation reads. */
export function inOrder(items: Item[]): Item[] {
	return [...items].sort((a, b) => a.sent_at.localeCompare(b.sent_at));
}

/** Who wrote an item, in words: "You", or the sender's name. */
export function author(item: Item): string {
	if (item.direction === 'out') return 'You';
	return item.sender_name || item.person?.name || item.identity?.value || 'Unknown';
}

/** How a reply to this item will travel, shown next to the reply box. */
export function replyRoute(item: Item): string {
	if (item.source === 'jmap') return `by mail to ${item.identity?.value ?? 'the sender'}`;
	return `in the same ${CHANNEL_LABEL[item.channel]} chat`;
}

export function when(iso: string, now: Date = new Date()): string {
	const d = new Date(iso);
	const sameDay = d.toDateString() === now.toDateString();
	return sameDay
		? d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
		: d.toLocaleDateString([], { day: 'numeric', month: 'short', year: d.getFullYear() === now.getFullYear() ? undefined : 'numeric' });
}

/** A size in words: "820 bytes", "14 KB", "3.2 MB". */
export function size(bytes: number): string {
	if (bytes < 1024) return `${bytes} bytes`;
	if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
	return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

/** Where an attachment is, or why it is not filed, in words for the thread. */
export function attachmentStatus(a: Attachment, folder = 'inbox'): string {
	if (a.state === 'filed') return a.target === 'paperless' ? 'in Documents' : a.kind === 'photo' ? 'in Photos' : 'in Files';
	if (a.state === 'processing') return 'being filed in Documents';
	if (a.state === 'waiting') return folder === 'inbox' ? 'being filed' : 'filed once you accept the sender';
	if (a.reason === 'too_large') return 'too large to file: open it in the original message';
	if (a.state === 'skipped') return 'not filed: this space has no place for it';
	return 'could not be filed: open it in the original message';
}

/** A task chip in the thread, in words: "To do: Book the hall, due 24 Dec", "Done: …". */
export function taskLabel(t: Task, now: Date = new Date()): string {
	if (t.gone) return `${t.title} (no longer in your task list)`;
	const due = t.due ? `, due ${when(t.due, now)}` : '';
	return `${t.done ? 'Done' : 'To do'}: ${t.title}${due}`;
}

/** Why a message looks like a task, in words: 'It says “could you book” and “by Friday”.' */
export function suggestionReason(s: Suggestion): string {
	const words = s.reason.map((r) => `“${r.text}”`);
	if (!words.length) return '';
	const list = words.length === 1 ? words[0] : `${words.slice(0, -1).join(', ')} and ${words[words.length - 1]}`;
	return `It says ${list}.`;
}

/** A suggested due date (a day, `2026-12-18`) in words, read as that calendar day wherever the browser is. */
export function dayLabel(day: string | null | undefined, now: Date = new Date()): string {
	const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(day ?? '');
	if (!m) return '';
	const d = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
	return d.toLocaleDateString([], { day: 'numeric', month: 'short', year: d.getFullYear() === now.getFullYear() ? undefined : 'numeric' });
}

/** Whether the suggestion bar shows on an item: an open suggestion, in a space with a task list. */
export function showsSuggestion(item: Item, spaceHasTasks: boolean): boolean {
	return spaceHasTasks && item.kind === 'message' && item.suggestion?.state === 'suggested';
}

/** The thread to open when the page was opened from a task's link back (`/?utc=<space>&item=<id>`). */
export function linkedItem(search: string): { space: string; item: string } | null {
	const params = new URLSearchParams(search);
	const space = params.get('utc') ?? '';
	const item = params.get('item') ?? '';
	if (!/^[a-z][a-z0-9]{1,19}$/.test(space) || !/^[0-9a-f-]{36}$/i.test(item)) return null;
	return { space, item };
}

/** A search query the server accepts: 2 to 200 characters with at least one letter or digit. */
export function searchable(query: string): boolean {
	const q = query.trim();
	return q.length >= 2 && q.length <= 200 && /[\p{L}\p{N}]/u.test(q);
}

/** Which identity kind a typed value most likely is, for the "add an address or number" field. */
export function guessKind(value: string): string {
	const v = value.trim();
	if (/^@[^:\s]+:\S+$/.test(v)) return 'matrix';
	if (/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(v)) return 'email';
	if (/^\+?[0-9 ()-]{6,}$/.test(v)) return 'phone';
	return '';
}

export function utc(api: Api) {
	const base = (space: string) => `utc/${encodeURIComponent(space)}`;
	return {
		spaces: () => api.get<{ spaces: UtcSpace[] }>('utc/spaces'),
		contacts: (s: string) => api.get<{ threads: ContactThread[] }>(`${base(s)}/threads/contacts`),
		subjects: (s: string) => api.get<{ threads: SubjectThread[] }>(`${base(s)}/threads/subjects`),
		requests: (s: string) => api.get<{ requests: ContactThread[] }>(`${base(s)}/requests`),
		junk: (s: string) => api.get<{ items: Item[]; kept_days: number }>(`${base(s)}/junk`),
		person: (s: string, id: string) => api.get<{ person: Card; items: Item[] }>(`${base(s)}/people/${id}/items`),
		subject: (s: string, id: string) =>
			api.get<{ subject: { id: string; name: string }; items: Item[] }>(`${base(s)}/subjects/${id}/items`),
		accept: (s: string, id: string) => api.post<Card>(`${base(s)}/people/${id}/accept`),
		block: (s: string, id: string) => api.post<Card>(`${base(s)}/people/${id}/block`),
		unblock: (s: string, id: string) => api.post<Card>(`${base(s)}/people/${id}/unblock`),
		file: (s: string, id: string, name: string) => api.post(`${base(s)}/people/${id}/file`, { name }),
		notJunk: (s: string, id: string) => api.post<Item>(`${base(s)}/items/${id}/not-junk`),
		rename: (s: string, id: string, name: string) => api.put<Card>(`${base(s)}/people/${id}`, { name }),
		link: (s: string, id: string, otherPerson: string) =>
			api.post<Card>(`${base(s)}/people/${id}/link`, { person_id: otherPerson }),
		addIdentity: (s: string, id: string, kind: string, value: string) =>
			api.post<Card>(`${base(s)}/people/${id}/identities`, { kind, value }),
		unlink: (s: string, identity: string) => api.post<Card>(`${base(s)}/identities/${identity}/unlink`),
		addSubject: (s: string, item: string, name: string) => api.post<Item>(`${base(s)}/items/${item}/subjects`, { name }),
		removeSubject: (s: string, item: string, subject: string) =>
			api.del<Item>(`${base(s)}/items/${item}/subjects/${subject}`),
		addTag: (s: string, item: string, tag: string) => api.post<Item>(`${base(s)}/items/${item}/tags`, { tag }),
		reply: (s: string, item: string, text: string) => api.post<Item>(`${base(s)}/items/${item}/reply`, { text }),
		item: (s: string, id: string) => api.get<Item>(`${base(s)}/items/${id}`),
		makeTask: (s: string, item: string, task: { title?: string; due?: string; again?: boolean }) =>
			api.post<{ task: Task; created: boolean }>(`${base(s)}/items/${item}/task`, task),
		dismissSuggestion: (s: string, item: string) => api.post<Item>(`${base(s)}/items/${item}/suggestion/dismiss`),
		suggestions: (s: string) => api.get<{ items: Item[]; on: boolean }>(`${base(s)}/suggestions`),
		search: (s: string, q: string) => api.get<SearchResult>(`${base(s)}/search?q=${encodeURIComponent(q.trim())}`)
	};
}

export type Utc = ReturnType<typeof utc>;
