# Mail front (`flyp-mail-front`)

One Stalwart 1.3.0 per server that **receives every message for the Flyp mail domain and hands it to the
recipient's own Stalwart** inside their locked space (P3). It holds no mailboxes. Started and configured by
`flyp_apps.py shared up` (and `mail sync`, which `new-space` runs). Guide:
[`docs/guides/apps-and-spaces.md`](../../../docs/guides/apps-and-spaces.md).

**What it accepts (Stalwart's RCPT stage, `allowRelaying`):** a recipient only when (1) it is the address of an
existing space or one of its plus-addresses, and (2) the sender connects from the home network
(`FLYP_HOME_NETWORK`) or from a space on the `flyp` network, and (3) a sender address of the Flyp domain comes
from a space, so the spaces can trust it and skip their spam filter for it. Every other recipient is refused at RCPT with 5xx, so
the front is no open relay and sends no bounces for unknown addresses. Docker's published port bypasses the host
firewall, so this check is the one that counts.

**Where it sends (`MtaOutboundStrategy.route`):** each space's address to `space-<name>` (a Relay route to
`flyp-space-<name>-stalwart:25`). Anything else goes to `pipe` (the rented server, `FLYP_MAIL_PIPE_HOST`) when there
is one, and otherwise to `nowhere` (`127.0.0.1:9`, where nothing listens): mail waits in the queue and expires,
so **the test system never sends mail to the internet**. Mail between spaces goes space, front, space.

**Listeners:** SMTP 25 (published on the host as `FLYP_MAIL_FRONT_BIND:FLYP_MAIL_FRONT_SMTP_PORT`) and HTTP 8080
for the admin API (not published; reached from the host on the `flyp` network). All others are removed.

**Not yet:** mail with the internet waits for the rented server's pipe (PROXY protocol, the sender's real address),
DKIM signing, and spam filtering decisions at the front (the spaces' Stalwart filters for now).

**Admin:** the recovery administrator, its password in `/opt/flyp/secrets/apps/mail-front/admin`, through the
private network only. The first-start administrator Stalwart generates is not kept.

Settings: [`deployment/apps/README.md`](../README.md#settings).
