// Small stand-ins for matrix-js-sdk's MatrixEvent and Room, with the methods the hand-off reads.

export function ev({ id = '$1', type = 'm.room.message', sender = '@bob:chat.test', ts = 1765700000000, content = {},
  stateKey, encrypted = false, failed = false, roomId = '!r:chat.test' } = {}) {
  return {
    getId: () => id,
    getType: () => type,
    getSender: () => sender,
    getTs: () => ts,
    getContent: () => content,
    getStateKey: () => stateKey,
    getRoomId: () => roomId,
    isEncrypted: () => encrypted,
    isDecryptionFailure: () => failed,
    getDecryptionPromise: () => null,
  };
}

export function room(roomId, state = [], membership = 'join') {
  return {
    roomId,
    getMyMembership: () => membership,
    currentState: { getStateEvents: (type) => state.filter((e) => e.getType() === type) },
  };
}

export function member(user, name, membership = 'join', sender = user) {
  return ev({ id: `$m-${user}`, type: 'm.room.member', sender, stateKey: user, content: { membership, displayname: name } });
}
