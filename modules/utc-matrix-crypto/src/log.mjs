// One JSON line per event, as the Flyp API logs: names, counts and error kinds only, never a sender, a room's name,
// message text, a token or a key.

export function event(name, fields = {}, level = 'info') {
  const line = { time: new Date().toISOString(), level, event: name, ...fields };
  (level === 'info' ? process.stdout : process.stderr).write(JSON.stringify(line) + '\n');
}

export function errorKind(error) {
  return error?.errcode || error?.code || error?.name || 'Error';
}
