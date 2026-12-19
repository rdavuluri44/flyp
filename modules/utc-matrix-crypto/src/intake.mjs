// The client of the Flyp API's UTC intake (POST /internal/utc/<space>/chat on the internal network).

export class IntakeError extends Error {
  constructor(code, status = 0) {
    super(code);
    this.code = code;
    this.status = status;
  }
}

/** Hand one batch to the intake; returns { count, join }. The batch's content is never put into an error. */
export async function hand({ url, secret, space, body, fetchImpl = fetch, timeoutMs = 30000 }) {
  let response;
  try {
    response = await fetchImpl(`${url}/internal/utc/${encodeURIComponent(space)}/chat`, {
      method: 'POST',
      headers: { 'content-type': 'application/json', authorization: `Bearer ${secret}` },
      body: JSON.stringify(body),
      signal: AbortSignal.timeout(timeoutMs),
    });
  } catch (error) {
    throw new IntakeError(error?.name === 'TimeoutError' ? 'intake_timeout' : 'intake_unreachable');
  }
  let data = {};
  try {
    data = await response.json();
  } catch {
    data = {};
  }
  if (!response.ok) throw new IntakeError(data.error || 'intake_failed', response.status);
  return { count: data.count || 0, join: Array.isArray(data.join) ? data.join : [] };
}
