"""In-memory stand-ins for a space's mail server (JMAP) and for Matrix, served through httpx's MockTransport, so the
UTC tests run the real clients against predictable answers."""
from __future__ import annotations

import hashlib
import json
import re
import uuid
from urllib.parse import unquote

import httpx

ME = 'me@example.test'


class FakeMailServer:
    def __init__(self):
        self.boxes = {'mb-in': 'inbox', 'mb-junk': 'junk', 'mb-sent': 'sent', 'mb-drafts': 'drafts'}
        self.emails: dict[str, dict] = {}
        self.state = 0
        self.log: list[tuple[str, list[str], str]] = []  # (state, changed, destroyed) history
        self.history: list[tuple[int, list[str], list[str]]] = []
        self.contacts: list[str] = []
        self.sent: list[dict] = []
        self.logins: list[str] = []
        self.blobs: dict[str, bytes] = {}
        self.downloads: list[str] = []

    # --- building the mailbox
    def deliver(self, sender: str, name: str, subject: str, text: str, box: str = 'mb-in', to: str = ME,
                when: str = '2026-12-14T09:00:00Z', keywords: dict | None = None, body: str | None = None,
                files: list[tuple[str, str, bytes]] | None = None, inline: list[tuple[str, str, bytes]] | None = None
                ) -> str:
        """`files`: (name, type, content) attached; `inline`: the same, shown inside the text (with a Content-ID)."""
        email_id = 'e' + uuid.uuid4().hex[:8]
        attachments = []
        for n, (fname, ftype, content) in enumerate((files or []) + (inline or [])):
            blob = 'b' + hashlib.sha256(content).hexdigest()[:12]
            self.blobs[blob] = content
            part = {'partId': str(n + 2), 'blobId': blob, 'size': len(content), 'name': fname, 'type': ftype,
                    'disposition': 'attachment', 'cid': None}
            if n >= len(files or []):
                part.update(disposition='inline', cid=f'img{n}@example.test')
            attachments.append(part)
        self.emails[email_id] = {
            'id': email_id, 'threadId': 't-' + subject.lower().removeprefix('re: '), 'mailboxIds': {box: True},
            'keywords': keywords or {}, 'from': [{'email': sender, 'name': name}], 'to': [{'email': to}], 'cc': [],
            'subject': subject, 'receivedAt': when, 'sentAt': when, 'preview': text,
            'messageId': [f'<{email_id}@example.test>'], 'inReplyTo': None, 'references': None,
            'textBody': [{'partId': '1', 'type': 'text/plain'}], 'bodyValues': {'1': {'value': body or text}},
            'attachments': attachments}
        self._changed([email_id], [])
        return email_id

    def move(self, email_id: str, box: str):
        self.emails[email_id]['mailboxIds'] = {box: True}
        self._changed([email_id], [])

    def destroy(self, email_id: str):
        del self.emails[email_id]
        self._changed([], [email_id])

    def _changed(self, changed, destroyed):
        self.state += 1
        self.history.append((self.state, changed, destroyed))

    # --- the protocol
    def handle(self, request: httpx.Request) -> httpx.Response:
        self.logins.append(request.headers.get('authorization', ''))
        if request.url.path == '/.well-known/jmap':
            return httpx.Response(200, json={'primaryAccounts': {'urn:ietf:params:jmap:mail': 'acc'},
                                             'apiUrl': 'https://public.example.test/jmap',
                                             'downloadUrl': 'https://public.example.test/jmap/download/{accountId}/'
                                                            '{blobId}/{name}?accept={type}'})
        m = re.match(r'^/jmap/download/acc/([^/]+)/', request.url.path)
        if m:
            self.downloads.append(m[1])
            if m[1] not in self.blobs:
                return httpx.Response(404)
            return httpx.Response(200, content=self.blobs[m[1]])
        body = json.loads(request.content)
        out = []
        results: dict[str, dict] = {}
        for method, args, tag in body['methodCalls']:
            args = dict(args)
            for key in list(args):
                if key.startswith('#'):
                    ref = args.pop(key)
                    args[key[1:]] = results[ref['resultOf']]['ids']
            name, result = self.method(method, args)
            results[tag] = result
            out.append([name, result, tag])
        return httpx.Response(200, json={'methodResponses': out})

    def method(self, method: str, args: dict):
        if method == 'Mailbox/get':
            return method, {'list': [{'id': i, 'role': r, 'name': r} for i, r in self.boxes.items()]}
        if method == 'Email/query':
            ids = sorted((e for e in self.emails.values() if e['receivedAt'] > args['filter']['after']),
                         key=lambda e: e['receivedAt'], reverse=True)
            return method, {'ids': [e['id'] for e in ids][:args.get('limit', 500)]}
        if method == 'Email/get':
            listed = [dict(self.emails[i]) for i in args['ids'] if i in self.emails]
            if not args.get('fetchTextBodyValues'):
                for e in listed:
                    e['bodyValues'] = {}
            return method, {'list': listed, 'state': str(self.state)}
        if method == 'Email/changes':
            since = int(args['sinceState'])
            changed, destroyed = [], []
            for state, c, d in self.history:
                if state > since:
                    changed += c
                    destroyed += d
            return method, {'created': [], 'updated': sorted(set(changed) - set(destroyed)),
                            'destroyed': destroyed, 'newState': str(self.state), 'hasMoreChanges': False}
        if method == 'ContactCard/get':
            return method, {'list': [{'id': f'c{i}', 'emails': {'e': {'address': a}}}
                                     for i, a in enumerate(self.contacts)], 'state': str(len(self.contacts))}
        if method == 'Identity/get':
            return method, {'list': [{'id': 'id1', 'email': ME}]}
        if method == 'Email/set':
            email = args['create']['e']
            email_id = 'e' + uuid.uuid4().hex[:8]
            self.sent.append(email)
            return method, {'created': {'e': {'id': email_id}}}
        if method == 'EmailSubmission/set':
            return method, {'created': {'s': {'id': 'sub1'}}}
        return 'error', {'type': 'unknownMethod'}

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)


class FakeMatrix:
    def __init__(self, me: str = '@me:chat.test'):
        self.me = me
        self.syncs: list[dict] = []
        self.sent: list[tuple[str, dict]] = []
        self.joined: list[str] = []
        self.media: dict[str, bytes] = {}
        self.media_gets = 0

    def handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.startswith('/_matrix/client/v1/media/download/'):
            self.media_gets += 1
            if request.headers.get('authorization') != 'Bearer not-a-real-token':
                return httpx.Response(401, json={'errcode': 'M_MISSING_TOKEN'})
            media_id = path.rsplit('/', 1)[1]
            if media_id not in self.media:
                return httpx.Response(404, json={'errcode': 'M_NOT_FOUND'})
            return httpx.Response(200, content=self.media[media_id])
        if path.endswith('/account/whoami'):
            return httpx.Response(200, json={'user_id': self.me})
        if path.endswith('/sync'):
            data = self.syncs.pop(0) if self.syncs else {'next_batch': 'empty'}
            return httpx.Response(200, json=data)
        if '/join/' in path:
            self.joined.append(httpx.URL(str(request.url)).path.split('/join/')[1])
            return httpx.Response(200, json={'room_id': 'x'})
        if '/send/m.room.message/' in path:
            room = path.split('/rooms/')[1].split('/send/')[0]
            self.sent.append((room, json.loads(request.content)))
            return httpx.Response(200, json={'event_id': '$sent' + uuid.uuid4().hex[:6]})
        return httpx.Response(404, json={'errcode': 'M_NOT_FOUND'})

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)


def member(user: str, name: str, membership: str = 'join', sender: str | None = None) -> dict:
    return {'type': 'm.room.member', 'state_key': user, 'sender': sender or user,
            'content': {'membership': membership, 'displayname': name}}


def message(event_id: str, sender: str, text: str, ts: int = 1_765_700_000_000) -> dict:
    return {'type': 'm.room.message', 'event_id': event_id, 'sender': sender, 'origin_server_ts': ts,
            'content': {'msgtype': 'm.text', 'body': text}}


def joined_room(state: list[dict], timeline: list[dict]) -> dict:
    return {'state': {'events': state}, 'timeline': {'events': timeline}}


class FakeNextcloud:
    """WebDAV and the sharing API of one Nextcloud account, in memory."""

    def __init__(self, user: str):
        self.user = user
        self.folders: set[str] = set()
        self.files: dict[str, tuple[int, bytes]] = {}
        self.puts = 0
        self.shares: list[tuple[str, str]] = []
        self.next_id = 100

    def handle(self, request: httpx.Request) -> httpx.Response:
        path = unquote(request.url.path)
        if '/ocs/v2.php/apps/files_sharing/api/v1/shares' in path:
            if request.method == 'GET':
                folder = request.url.params['path']
                return httpx.Response(200, json={'ocs': {'data': [{'share_with': who} for f, who in self.shares
                                                                  if f == folder]}})
            form = dict(x.split('=', 1) for x in request.content.decode().split('&'))
            self.shares.append((unquote(form['path']).replace('+', ' '), form['shareWith']))
            return httpx.Response(200, json={'ocs': {'data': {}}})
        prefix = f'/remote.php/dav/files/{self.user}/'
        assert path.startswith(prefix), path
        rel = path[len(prefix):].strip('/')
        if request.method == 'MKCOL':
            if rel in self.folders:
                return httpx.Response(405)
            parent = rel.rsplit('/', 1)[0] if '/' in rel else ''
            if parent and parent not in self.folders:
                return httpx.Response(409)
            self.folders.add(rel)
            return httpx.Response(201)
        if request.method == 'PUT':
            parent = rel.rsplit('/', 1)[0]
            if parent not in self.folders:
                return httpx.Response(409)
            self.puts += 1
            self.next_id += 1
            self.files[rel] = (self.next_id, request.content)
            return httpx.Response(201)
        if request.method == 'PROPFIND':
            if rel not in self.files:
                return httpx.Response(404)
            return httpx.Response(207, text=f'<d:multistatus><oc:fileid>{self.files[rel][0]}</oc:fileid>'
                                            '</d:multistatus>')
        return httpx.Response(405)


class FakePaperless:
    """Paperless-ngx's document API, in memory: uploads become documents when `consume()` runs; documents can also be
    added as if scanned (`scan`); correspondents, tags, document types, users, groups and permissions as in 3.6."""

    def __init__(self):
        self.documents: dict[int, dict] = {}
        self.tasks: dict[str, dict] = {}
        self.uploads = 0
        self.pending: list[tuple[str, bytes, str]] = []
        self.correspondents: dict[int, dict] = {}
        self.tags: dict[int, dict] = {}
        self.types: dict[int, dict] = {}
        self.users: dict[int, dict] = {1: {'id': 1, 'username': 'flyp-admin', 'groups': []}}
        self.groups: dict[int, dict] = {}
        self.perms: dict[int, dict] = {}   # document id -> {'view': {'users', 'groups'}, 'change': {...}}
        self.clock = 0
        self.list_calls: list[dict] = []

    def tick(self) -> str:
        self.clock += 1
        return f'2026-12-16T10:{self.clock // 60:02d}:{self.clock % 60:02d}.000000+05:30'

    def new_id(self) -> int:
        return max(self.documents, default=0) + 1

    def consume(self) -> None:
        for task_id, data, title in self.pending:
            sha = hashlib.sha256(data).hexdigest()  # Paperless 3.x
            if any(d['checksum'] == sha for d in self.documents.values()):
                self.tasks[task_id] = {'status': 'FAILURE', 'related_document': None, 'result': 'It is a duplicate'}
                continue
            doc_id = self.new_id()
            self.documents[doc_id] = self.row(doc_id, sha, title, owner=1)
            self.tasks[task_id] = {'status': 'SUCCESS', 'related_document': str(doc_id), 'result': 'ok'}
        self.pending = []

    def row(self, doc_id, checksum, title, owner=None, content='', correspondent=None, tags=(), document_type=None,
            created='2026-12-10', added='2026-12-16T09:00:00+05:30', name='scan.pdf') -> dict:
        return {'id': doc_id, 'checksum': checksum, 'title': title, 'owner': owner, 'content': content,
                'correspondent': correspondent, 'tags': list(tags), 'document_type': document_type,
                'created': created, 'added': added, 'modified': self.tick(), 'original_file_name': name,
                'mime_type': 'application/pdf'}

    def scan(self, title: str, content: str, correspondent: str | None = None, tags=(), document_type=None,
             owner=None, added='2026-12-16T09:00:00+05:30') -> int:
        """A document taken in from the scanner or an upload, not through the UTC."""
        cid = self.correspondent(correspondent) if correspondent else None
        doc_id = self.new_id()
        self.documents[doc_id] = self.row(doc_id, hashlib.sha256(title.encode()).hexdigest(), title, owner, content,
                                          cid, [self.tag(t) for t in tags],
                                          self.named(self.types, document_type) if document_type else None,
                                          added=added)
        return doc_id

    def touch(self, doc_id: int, **changes) -> None:
        if 'correspondent' in changes and isinstance(changes['correspondent'], str):
            changes['correspondent'] = self.correspondent(changes['correspondent'])
        self.documents[doc_id].update(changes, modified=self.tick())

    @staticmethod
    def named(table: dict, name: str, **extra) -> int:
        for k, v in table.items():
            if v['name'] == name:
                return k
        k = max(table, default=0) + 1
        table[k] = {'id': k, 'name': name, **extra}
        return k

    def correspondent(self, name: str) -> int:
        return self.named(self.correspondents, name)

    def tag(self, name: str, inbox: bool = False) -> int:
        return self.named(self.tags, name, is_inbox_tag=inbox)

    def sign_in(self, username: str) -> int:
        """An owner's first sign-in through authentik: Paperless makes the account (no permissions, no groups)."""
        k = max(self.users) + 1
        self.users[k] = {'id': k, 'username': username, 'groups': []}
        return k

    def can_view(self, user_id: int, doc_id: int) -> bool:
        """As Paperless decides: the model permission (through a group) and then owner or object permission."""
        user = self.users[user_id]
        model = any('view_document' in self.groups[g]['permissions'] for g in user['groups'])
        doc = self.documents[doc_id]
        if not model:
            return False
        if doc['owner'] is None or doc['owner'] == user_id:
            return True
        view = self.perms.get(doc_id, {}).get('view', {})
        return user_id in view.get('users', []) or bool(set(user['groups']) & set(view.get('groups', [])))

    @staticmethod
    def page(rows: list, params) -> httpx.Response:
        size = int(params.get('page_size', 25))
        number = int(params.get('page', 1))
        chunk = rows[(number - 1) * size:number * size]
        more = number * size < len(rows)
        return httpx.Response(200, json={'count': len(rows), 'next': 'https://public/next' if more else None,
                                         'results': chunk})

    def handle(self, request: httpx.Request) -> httpx.Response:
        path, params = request.url.path, request.url.params
        if path == '/api/documents/' and request.method == 'GET':
            if 'checksum__iexact' in params:
                wanted = params['checksum__iexact']
                found = [{'id': d['id']} for d in self.documents.values() if d['checksum'] == wanted]
                return httpx.Response(200, json={'count': len(found), 'results': found})
            self.list_calls.append(dict(params))
            rows = sorted(self.documents.values(), key=lambda d: (d.get('modified', ''), d['id']))
            if 'modified__gte' in params:
                since = params['modified__gte']
                import datetime as _dt
                limit = _dt.datetime.fromisoformat(since)
                rows = [d for d in rows if _dt.datetime.fromisoformat(d['modified']) >= limit]
            fields = params.get('fields', '').split(',')
            out = []
            for d in rows:
                full = {**d, 'permissions': self.perms.get(d['id'], {'view': {'users': [], 'groups': []},
                                                                      'change': {'users': [], 'groups': []}})}
                out.append({k: full.get(k) for k in fields} if fields != [''] else full)
            return self.page(out, params)
        for kind, table in (('correspondents', self.correspondents), ('tags', self.tags),
                            ('document_types', self.types)):
            if path == f'/api/{kind}/':
                return self.page([{'is_inbox_tag': False, **v} for v in table.values()], params)
        if path == '/api/users/':
            wanted = params.get('username__iexact', '').lower()
            found = [u for u in self.users.values() if u['username'].lower() == wanted]
            return httpx.Response(200, json={'count': len(found), 'results': found})
        m = re.match(r'^/api/users/(\d+)/$', path)
        if m and request.method == 'PATCH':
            self.users[int(m[1])].update(json.loads(request.content))
            return httpx.Response(200, json=self.users[int(m[1])])
        if path == '/api/groups/' and request.method == 'GET':
            wanted = params.get('name__iexact', '').lower()
            found = [g for g in self.groups.values() if g['name'].lower() == wanted]
            return httpx.Response(200, json={'count': len(found), 'results': found})
        if path == '/api/groups/' and request.method == 'POST':
            body = json.loads(request.content)
            k = max(self.groups, default=0) + 1
            self.groups[k] = {'id': k, 'name': body['name'], 'permissions': list(body['permissions'])}
            return httpx.Response(201, json=self.groups[k])
        m = re.match(r'^/api/groups/(\d+)/$', path)
        if m and request.method == 'PATCH':
            self.groups[int(m[1])].update(json.loads(request.content))
            return httpx.Response(200, json=self.groups[int(m[1])])
        if path == '/api/documents/bulk_edit/':
            body = json.loads(request.content)
            assert body['method'] == 'set_permissions' and body['parameters']['merge'] is True
            for doc_id in body['documents']:
                self.merge_perms(doc_id, body['parameters']['set_permissions'])
                self.documents[doc_id]['modified'] = self.tick()
            return httpx.Response(200, json={'result': 'OK'})
        if path == '/api/documents/post_document/':
            self.uploads += 1
            task_id = uuid.uuid4().hex
            body = request.content
            m = re.search(rb'name="document"[^\r]*\r\n(?:[^\r]+\r\n)*\r\n(.*?)\r\n--', body, re.S)
            data = m[1] if m else b''
            self.pending.append((task_id, data, 'upload'))
            self.tasks[task_id] = {'status': 'PENDING', 'related_document': None, 'result': ''}
            return httpx.Response(200, json=task_id)
        if path == '/api/tasks/':
            task = self.tasks.get(request.url.params['task_id'])
            return httpx.Response(200, json=[task] if task else [])
        m = re.match(r'^/api/documents/(\d+)/$', path)
        if m and request.method == 'PATCH':
            body = json.loads(request.content)
            doc_id = int(m[1])
            if 'set_permissions' in body:
                self.perms[doc_id] = body.pop('set_permissions')
            self.documents[doc_id].update(body, modified=self.tick())
            return httpx.Response(200, json=self.documents[doc_id])
        return httpx.Response(404)

    def merge_perms(self, doc_id: int, spec: dict) -> None:
        have = self.perms.setdefault(doc_id, {'view': {'users': [], 'groups': []},
                                              'change': {'users': [], 'groups': []}})
        for action in ('view', 'change'):
            for who in ('users', 'groups'):
                have[action][who] = sorted(set(have[action][who]) | set(spec.get(action, {}).get(who, [])))


class FakeVikunja:
    """Vikunja 2.8's API (v1) as the UTC's account `flyp-utc`, in memory: projects, tasks, users, project shares."""

    TOKEN = 'tk_' + '0' * 40

    def __init__(self, me: str = 'flyp-utc'):
        self.me = me
        self.users: dict[str, int] = {me: 1}
        self.projects: dict[int, dict] = {1: {'id': 1, 'title': 'Inbox', 'owner': {'username': me},
                                              'is_archived': False}}
        self.tasks: dict[int, dict] = {}
        self.shares: dict[int, list[str]] = {}
        self.next_task = 40
        self.down = False
        self.calls: list[tuple[str, str]] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError('down', request=request)
        if request.headers.get('authorization') != 'Bearer ' + self.TOKEN:
            return httpx.Response(401, json={'code': 11})
        path, method = request.url.path, request.method
        self.calls.append((method, path))
        body = json.loads(request.content) if request.content else {}
        if path == '/api/v1/projects' and method == 'GET':
            return httpx.Response(200, json=list(self.projects.values()))
        if path == '/api/v1/projects' and method == 'PUT':
            pid = max(self.projects) + 1
            self.projects[pid] = {'id': pid, 'title': body['title'], 'owner': {'username': self.me},
                                  'is_archived': False}
            return httpx.Response(201, json=self.projects[pid])
        m = re.match(r'^/api/v1/projects/(\d+)/(tasks|users)$', path)
        if m:
            pid = int(m[1])
            if pid not in self.projects:
                return httpx.Response(404, json={'code': 3001})
            if m[2] == 'tasks' and method == 'PUT':
                self.next_task += 1  # ids are never used again, as in Vikunja
                tid = self.next_task
                self.tasks[tid] = {'id': tid, 'project_id': pid, 'title': body['title'],
                                   'description': body.get('description', ''), 'done': False,
                                   'due_date': body.get('due_date', '0001-01-01T00:00:00Z')}
                return httpx.Response(201, json=self.tasks[tid])
            if m[2] == 'users' and method == 'GET':
                return httpx.Response(200, json=[{'username': u} for u in self.shares.get(pid, [])])
            if m[2] == 'users' and method == 'PUT':
                assert body['permission'] == 1
                self.shares.setdefault(pid, []).append(body['username'])
                return httpx.Response(201, json=body)
        m = re.match(r'^/api/v1/tasks/(\d+)$', path)
        if m and method == 'GET':
            task = self.tasks.get(int(m[1]))
            return httpx.Response(200, json=task) if task else httpx.Response(404, json={'code': 4002})
        if path == '/api/v1/users' and method == 'GET':
            wanted = request.url.params['s'].lower()
            return httpx.Response(200, json=[{'id': i, 'username': u} for u, i in self.users.items()
                                             if u.lower() == wanted])
        return httpx.Response(404, json={'code': 404})

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)
