// The worker's internal calls, for the Flyp API only (internal network, no proxy route, the internal secret):
//   POST /v1/spaces/<space>/send  {room_id, text, reply_to}  -> {event_id}   (encrypted where the room is)
//   POST /v1/spaces/<space>/join  {room_id}                  -> {}
//   GET  /health                                             -> {spaces: {<space>: <state>}}
// Refusal codes (JSON {"error": code}) are listed in docs/guides/unified-threaded-communication.md.

import crypto from 'node:crypto';
import http from 'node:http';

import { errorKind, event } from './log.mjs';

const MAX_BODY = 512 * 1024;
const MAX_TEXT = 100000; // the API's longest reply setting (utc_reply_max_chars) can be at most this
const ROOM_ID = /^![^\s/]+$/; // room version 12 ids have no server part (!<hash>)
const EVENT_ID = /^\$\S+$/;

function same(a, b) {
  const x = Buffer.from(a);
  const y = Buffer.from(b);
  return x.length === y.length && crypto.timingSafeEqual(x, y);
}

function reply(res, status, body) {
  res.writeHead(status, { 'content-type': 'application/json', 'cache-control': 'no-store' });
  res.end(JSON.stringify(body));
}

async function readJson(req) {
  let size = 0;
  const chunks = [];
  for await (const chunk of req) {
    size += chunk.length;
    if (size > MAX_BODY) throw new Error('too large');
    chunks.push(chunk);
  }
  return JSON.parse(Buffer.concat(chunks).toString('utf8'));
}

export function createServer({ devices, secret }) {
  return http.createServer(async (req, res) => {
    try {
      if (req.method === 'GET' && req.url === '/health') {
        return reply(res, 200, { spaces: Object.fromEntries([...devices].map(([n, d]) => [n, d.state])) });
      }
      const match = /^\/v1\/spaces\/([a-z][a-z0-9]{1,19})\/(send|join)$/.exec(req.url || '');
      if (req.method !== 'POST' || !match) return reply(res, 404, { error: 'utc_crypto_not_found' });
      if (!secret || req.headers['x-forwarded-for'] || !same(req.headers.authorization || '', `Bearer ${secret}`)) {
        return reply(res, 401, { error: 'utc_crypto_refused' });
      }
      const device = devices.get(match[1]);
      if (!device) return reply(res, 404, { error: 'utc_crypto_unknown_space' });
      let body;
      try {
        body = await readJson(req);
      } catch {
        return reply(res, 400, { error: 'utc_crypto_bad_request' });
      }
      const roomId = body?.room_id;
      if (typeof roomId !== 'string' || !ROOM_ID.test(roomId)) return reply(res, 400, { error: 'utc_crypto_bad_request' });
      if (!device.ready()) return reply(res, 503, { error: 'utc_crypto_not_ready' });
      if (match[2] === 'join') {
        try {
          await device.join(roomId);
        } catch (error) {
          event('utc_join_failed', { space: device.name, source: 'matrix', code: errorKind(error) }, 'warn');
          return reply(res, 502, { error: 'utc_crypto_matrix_failed' });
        }
        return reply(res, 200, {});
      }
      const { text, reply_to: replyTo = '' } = body;
      if (typeof text !== 'string' || !text.trim() || text.length > MAX_TEXT
          || (replyTo && (typeof replyTo !== 'string' || !EVENT_ID.test(replyTo)))) {
        return reply(res, 400, { error: 'utc_crypto_bad_request' });
      }
      try {
        const eventId = await device.send(roomId, text, replyTo);
        event('utc_crypto_sent', { space: device.name });
        return reply(res, 200, { event_id: eventId });
      } catch (error) {
        event('utc_reply_failed', { space: device.name, source: 'matrix', code: errorKind(error) }, 'warn');
        return reply(res, 502, { error: 'utc_crypto_matrix_failed' });
      }
    } catch (error) {
      event('utc_crypto_request_failed', { code: errorKind(error) }, 'error');
      if (!res.headersSent) reply(res, 500, { error: 'utc_crypto_failed' });
    }
  });
}
