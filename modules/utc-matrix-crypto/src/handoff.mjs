// The hand-off to the Flyp API's intake: matrix-js-sdk events become plain JSON shaped like a Matrix /sync
// response's `rooms`, which the API reads with the same code as an unencrypted sync (flyp_api/utc/worker.py,
// take_rooms). Only what the index uses is handed on; ciphertext never is. Nothing here logs.

const TIMELINE_TYPES = new Set(['m.room.message', 'm.room.encrypted', 'm.room.member']);
const STATE_TYPES = ['m.room.member', 'm.room.name', 'm.room.encryption'];

function pick(content, keys) {
  const out = {};
  for (const k of keys) if (content && content[k] !== undefined) out[k] = content[k];
  return out;
}

function messageContent(content) {
  const out = pick(content, ['msgtype', 'body']);
  if (content && content['m.new_content'] !== undefined) out['m.new_content'] = true; // an edit: the index skips it
  return out;
}

/** One event as the intake reads it, or null for events the index does not use. */
export function eventJson(ev) {
  const encrypted = ev.isEncrypted();
  const waiting = encrypted && (ev.isDecryptionFailure() || ev.getType() === 'm.room.encrypted');
  const type = waiting ? 'm.room.encrypted' : ev.getType();
  if (!TIMELINE_TYPES.has(type) && !STATE_TYPES.includes(type)) return null;
  const out = { type, sender: ev.getSender() };
  const id = ev.getId();
  if (id && !id.startsWith('~')) out.event_id = id; // a local echo has no server id yet
  if (ev.getTs()) out.origin_server_ts = ev.getTs();
  const stateKey = ev.getStateKey();
  if (stateKey !== undefined) out.state_key = stateKey;
  const content = ev.getContent() || {};
  if (waiting) out.content = {};
  else if (type === 'm.room.message') out.content = messageContent(content);
  else if (type === 'm.room.member') out.content = pick(content, ['membership', 'displayname']);
  else if (type === 'm.room.name') out.content = pick(content, ['name']);
  else if (type === 'm.room.encryption') out.content = pick(content, ['algorithm']);
  if (encrypted) out.flyp_encrypted = true;
  return out;
}

/** The state the index needs of a room: members, name, encryption. */
export function roomState(room) {
  const events = [];
  for (const type of STATE_TYPES) {
    for (const ev of room.currentState.getStateEvents(type)) {
      const json = eventJson(ev);
      if (json) events.push(json);
    }
  }
  return events;
}

/**
 * One batch for the intake.
 *   joined:  Map room id -> { room, events: MatrixEvent[] }   (new or newly decrypted timeline events)
 *   invites: Map room id -> room                               (rooms the space is invited to)
 *   leaves:  room ids the space left
 */
export function batch({ joined = new Map(), invites = new Map(), leaves = [] }) {
  const rooms = { join: {}, invite: {}, leave: {} };
  for (const [roomId, { room, events }] of joined) {
    const timeline = events.map(eventJson).filter((e) => e && e.type !== 'm.room.name' && e.type !== 'm.room.encryption');
    rooms.join[roomId] = { state: { events: room ? roomState(room) : [] }, timeline: { events: timeline } };
  }
  for (const [roomId, room] of invites) rooms.invite[roomId] = { invite_state: { events: roomState(room) } };
  for (const roomId of leaves) rooms.leave[roomId] = {};
  return { rooms };
}

export function isEmpty({ rooms }) {
  return !Object.keys(rooms.join).length && !Object.keys(rooms.invite).length && !Object.keys(rooms.leave).length;
}
