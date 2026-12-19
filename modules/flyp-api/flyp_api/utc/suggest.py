"""Task suggestions: when a mail or chat message is taken in, decide whether it looks like a task and keep a suggestion
on the item ("This looks like a task: make it?"). The person makes the task (slice 4's call) or dismisses it; a task is
never made without them.

Rules (docs/guides/unified-threaded-communication.md, "Task suggestions"):

* Rule-based, on the server only: no outside service, no model; nothing leaves the server.
* Only incoming messages are read (never what the space sent itself, chat notices of bots, invitations or unreadable
  encrypted messages). A suggestion on an item in Junk or from a blocked person is kept but not shown.
* Conservative: a suggestion needs a request with an action ("could you send", "please pay", "remind me", "don't
  forget"), or a bill or an appointment together with a date. A date alone is not enough. One-time codes are never
  tasks; newsletters and automated notices (transaction alerts, deliveries) only when they carry a bill with its date.
* Quoted reply text in mails ("On … wrote:", lines starting with ">", "-----Original Message-----") and signatures
  are ignored; a forwarded message is read.
* A found date is resolved against the time the item was received, in the space's time zone; a date in the past, or
  more than `utc_suggest_days_ahead` days ahead, is not used.
* One suggestion per item, decided once: taking the item in again changes nothing; a dismissed suggestion stays
  dismissed; once a task is made from the item (from the suggestion or not) it is marked made.

The rules for one language live in one `Language`; English is the first. Numeric dates (2026-12-20, 20/12/2026,
20-12-2026, day first) are the same for every language.
"""
from __future__ import annotations

import calendar
import datetime as dt
import json
import re
from dataclasses import dataclass, field
from html import unescape
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy.ext.asyncio import AsyncSession

from ..models import (SUGGESTION_SUGGESTED, UtcItem, UtcItemSuggestion, aware)

TITLE_CHARS = 80          # a suggested title taken from a sentence (a mail's subject may be up to 250)
TITLE_MAX = 250           # Vikunja's limit (tasks.py)
READ_CHARS = 6000         # how much of a message's text (after quotes are cut) the rules read
PAST_GRACE_DAYS = 30      # a date without a year this many days back is a past date, not next year's
DEFAULT_TIME_ZONE = 'Asia/Kolkata'
# Fixed offsets for zones without daylight saving, used when the machine has no time zone database (zoneinfo).
FIXED_ZONES = {'UTC': 0, 'Etc/UTC': 0, 'Asia/Kolkata': 330, 'Asia/Calcutta': 330, 'Asia/Dubai': 240,
               'Asia/Singapore': 480, 'Asia/Tokyo': 540}


def zone(name: str) -> dt.tzinfo:
    """The time zone by its IANA name; a fixed offset when the machine has no time zone database for it."""
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        if name in FIXED_ZONES:
            return dt.timezone(dt.timedelta(minutes=FIXED_ZONES[name]), name)
        raise ValueError(f'unknown time zone: {name!r}') from None


# ---------------------------------------------------------------------------------------------------- one language
def _words(*alternatives: str) -> str:
    return '(?:' + '|'.join(alternatives) + ')'


@dataclass(frozen=True)
class Language:
    """The words of one language. Every pattern is matched on lower-case text."""
    code: str
    requests: re.Pattern            # a request with an action
    bills: re.Pattern               # bills, payments, renewals, expiries
    strong_bills: re.Pattern        # the bill phrases that count even in a newsletter or automated notice
    appointments: re.Pattern
    never: re.Pattern               # one-time codes: never a task
    bulk: re.Pattern                # newsletters and marketing
    automated: re.Pattern           # automated notices
    not_requests: re.Pattern        # what follows a request verb when it is not a request ("call us", "visit our")
    deadline_cues: re.Pattern       # words just before a date that make it a deadline ("by", "due on", "last date")
    soft_cues: re.Pattern           # words just before a date that tie it to the message ("on", "for")
    months: dict[str, int]
    weekdays: dict[str, int]
    relative: list[tuple[re.Pattern, str]]  # (pattern, what it means: today, tomorrow, ...)
    in_days: re.Pattern             # "in 3 days", "within two weeks"
    numbers: dict[str, int]
    weekday_next: tuple[str, ...]   # "next Friday": the Friday of next week
    day_only: re.Pattern            # "by the 22nd"
    times: re.Pattern
    quote_starts: re.Pattern        # a line where quoted reply text starts
    greeting: re.Pattern            # a greeting at the start of a sentence, left out of a title
    generic_subjects: frozenset[str]
    reply_prefix: re.Pattern


ACTIONS = _words(
    'send', 'share', 'bring', 'call', 'ring', 'pay', 'book', 'buy', 'get', 'pick(?: up)?', 'collect', 'drop(?: off)?',
    'check', 'review', 'look (?:into|at)', 'sign', 'submit', 'fill(?: in| out| up)?', 'complete', 'renew', 'update',
    'arrange', 'fix', 'repair', 'reply', 'respond', 'forward', 'transfer', 'deposit', 'schedule', 'reschedule',
    'prepare', 'file', 'approve', 'confirm', 'order', 'return', 'cancel', 'clean', 'visit', 'tell', 'ask', 'inform',
    'email', 'mail', 'message', 'text', 'whatsapp', 'print', 'scan', 'upload', 'register', 'apply', 'recharge',
    'top up', 'clear', 'settle', 'post', 'courier', 'deliver', 'take', 'make', 'write', 'draft', 'finish', 'organi[sz]e',
    'plan', 'ensure', 'make sure', 'remember', 'remind', 'handle', 'sort out', 'follow up', 'go through', 'note down',
    'keep aside', 'set up', 'install', 'feed', 'water', 'charge')

ENGLISH = Language(
    code='en',
    requests=re.compile(
        r'\b(?:(?:could|can|would|will) you(?: please| kindly| pls| plz)?(?: also| just| quickly)?\s+' + ACTIONS +
        r'|(?:please|pls|plz|kindly)\s+(?:do\s+)?(?:also\s+)?' + ACTIONS +
        r'|remind me(?: to| about| of)?|(?:don\'?t|do not|dont) forget(?: to)?|remember to|(?:i )?need you to'
        r'|make sure (?:you|to)|you (?:need|have) to ' + ACTIONS + r')\b'),
    bills=re.compile(
        r'\b(?:(?:total |minimum |min\.? )?amount due|total due|payment due|due amount|due date|pay(?:able)? by'
        r'|last date(?: of payment| for payment| to pay)?|bill (?:is )?due|(?:is|are|falls) due|premium due|emi due'
        r'|outstanding (?:amount|balance)|renewal(?: date| due)?|renew (?:by|before)|expires? on|expiry date'
        r'|will expire|expiring on|fee due|fees due|pay before)\b'),
    strong_bills=re.compile(
        r'\b(?:(?:total |minimum |min\.? )?amount due|payment due|due date|pay(?:able)? by|last date(?: of payment|'
        r' for payment| to pay)?|bill (?:is )?due|premium due|emi due|fee due|fees due|pay before)\b'),
    appointments=re.compile(
        r'\b(?:appointment|meeting (?:is )?(?:at|on|tomorrow|today)|scheduled (?:for|on|at)|interview (?:is )?(?:at|on)'
        r'|consultation|reservation|ptm|parent[- ]teacher meeting|check-?up|see you (?:at|on)|meet (?:at|on)'
        r'|reporting time|class (?:is )?(?:at|on)|exam (?:is )?(?:at|on))\b'),
    never=re.compile(
        r'\b(?:otp|one[- ]time (?:password|passcode|pin|code)|verification code|security code|login code'
        r'|auth(?:entication)? code|passcode|2fa|two[- ]factor)\b|\b\d{4,8} is your\b|\bdo not share (?:this|it|the|your)'
        r'|\bnever share\b'),
    bulk=re.compile(
        r'\bunsubscribe\b|view (?:this|it|the email|this email|in)? ?(?:in )?(?:your |a )?(?:web )?browser'
        r'|manage (?:your )?(?:email |subscription |notification )?preferences|you(?:\'re| are) receiving this'
        r'|\bnewsletter\b|\bopt[- ]out\b|\d{1,2}\s?% off|\bflat \d+\s?%|\bsale ends\b|\blimited[- ]time offer\b'
        r'|\bshop now\b|\buse (?:promo )?code\b|\bpromo code\b|\bcoupon\b|\bcashback offer\b|\bt&c apply\b'),
    automated=re.compile(
        r'\b(?:has been|is|was|were) (?:debited|credited)\b|\bdebited (?:from|by|with|for)\b|\bcredited (?:to|with)\b'
        r'|\btransaction (?:alert|of|id)\b|\bavl\.? bal|\bavailable balance\b|\btxn\b|\bupi ref|\bref no\b'
        r'|\bdo not reply\b|\bdon\'t reply\b|\bauto(?:matically|mated)?[- ]generated\b|\bsystem[- ]generated\b'
        r'|\bthis is an automated\b|\border (?:has been |is )?(?:shipped|delivered|placed|confirmed|dispatched)\b'
        r'|\bout for delivery\b|\byour order\b|\bdelivered successfully\b|\bpayment (?:of [^.]{0,30})?(?:received|'
        r'successful)\b|\bthank you for (?:your )?payment\b|\bwe have received your payment\b|\bnot you\?'),
    not_requests=re.compile(r'^\s*(?:us|our|me know|www\.|https?://|the link|this link|the website|the app)\b'),
    deadline_cues=re.compile(
        r'(?:\bby|\bbefore|\bdue(?: on| by| date)?|\bon or before|\bno later than|\blatest by|\btill|\buntil'
        r'|\bdeadline(?: is)?|\blast date(?: is| of payment| for payment| to pay)?|\bpay(?:able)? by|\bexpires? on'
        r'|\bexpiry(?: date)?|\brenew(?:al)?(?: date)?(?: is)?|\bscheduled (?:for|on)|\bappointment (?:on|for))'
        r'\s*(?:is\s*)?[:\-]?\s*(?:the\s+|this\s+|next\s+|coming\s+)?$'),
    soft_cues=re.compile(r'(?:\bon|\bfor|\bat|\bdate)\s*[:\-]?\s*(?:the\s+|this\s+|next\s+|coming\s+)?$'),
    months={**{m.lower(): i for i, m in enumerate(calendar.month_name) if m},
            **{m.lower(): i for i, m in enumerate(calendar.month_abbr) if m}, 'sept': 9},
    weekdays={d.lower(): i for i, d in enumerate(calendar.day_name)},
    relative=[(re.compile(r'\bday after tomorrow\b'), 'day_after'),
              (re.compile(r'\b(?:tomorrow|tmrw|tmr|tomorow|2moro)\b'), 'tomorrow'),
              (re.compile(r'\b(?:today|tonight|this (?:evening|afternoon|morning))\b'), 'today'),
              (re.compile(r'\bnext week\b'), 'next_week'),
              (re.compile(r'\b(?:end of (?:the |this )?week|this weekend|weekend)\b'), 'end_of_week'),
              (re.compile(r'\b(?:end of (?:the |this )?month|month[- ]end)\b'), 'end_of_month'),
              (re.compile(r'\bnext month\b'), 'next_month')],
    in_days=re.compile(r'\b(?:in|within)\s+(\d{1,3}|a|an|one|two|three|four|five|six|seven|ten|fifteen)\s+'
                       r'(days?|weeks?)\b'),
    numbers={'a': 1, 'an': 1, 'one': 1, 'two': 2, 'three': 3, 'four': 4, 'five': 5, 'six': 6, 'seven': 7, 'ten': 10,
             'fifteen': 15},
    weekday_next=('next',),
    day_only=re.compile(r'\b(?:on|by|before|till|until)\s+(?:the\s+)?(\d{1,2})(?:st|nd|rd|th)\b'),
    times=re.compile(r'\b(\d{1,2}):(\d{2})\s*(am|pm|a\.m\.|p\.m\.)?(?![\d:])|\b(\d{1,2})(?:\.(\d{2}))?\s*'
                     r'(am|pm|a\.m\.|p\.m\.)(?!\w)|\b(\d{1,2})\s*o\'?clock\b'),
    quote_starts=re.compile(
        r'^\s*(?:on .{4,200}wrote:\s*$|-{2,}\s*original message\s*-{2,}|_{8,}\s*$|from:\s.+\bsent:\s'
        r'|.{0,40}<[^>]+@[^>]+>\s*wrote:\s*$)', re.I),
    greeting=re.compile(r'^(?:(?:hi|hello|hey|dear|good (?:morning|afternoon|evening))\b[^,!.\n]{0,40}[,!.]\s*'
                        r'|(?:ok|okay|sure|thanks|thank you)[,!.]\s*)+', re.I),
    generic_subjects=frozenset({'', 'hi', 'hello', 'hey', 'reminder', 'request', 'urgent', 'important', 'fyi',
                                'query', 'question', 'help', 'follow up', 'follow-up', 'info', 'update', 'note',
                                'message', 'no subject', '(no subject)', 'quick question', 'small request'}),
    reply_prefix=re.compile(r'^\s*(?:(?:re|fwd?|aw|wg)\s*:\s*|\[[^\]]{1,30}\]\s*)+', re.I),
)

LANGUAGES: dict[str, Language] = {'en': ENGLISH}


# ---------------------------------------------------------------------------------------------------- reading the text
def mail_plain(email: dict) -> str:
    """A JMAP Email's text for the rules: the plain text part when there is one, else the HTML with its quoted parts
    (`<blockquote>`, Gmail's and Outlook's quote blocks) taken out, reduced to lines."""
    values = email.get('bodyValues') or {}
    out = []
    for part in email.get('textBody') or []:
        value = (values.get(part.get('partId')) or {}).get('value') or ''
        if (part.get('type') or '').lower() == 'text/html':
            value = re.sub(r'<(script|style)\b.*?</\1>', ' ', value, flags=re.S | re.I)
            value = re.sub(r'<blockquote\b.*?</blockquote>', '\n', value, flags=re.S | re.I)
            value = re.sub(r'<div[^>]*class="[^"]*(?:gmail_quote|moz-cite-prefix)[^"]*".*', '\n', value,
                           flags=re.S | re.I)
            value = re.sub(r'<div[^>]*id="(?:divRplyFwdMsg|appendonsend)".*', '\n', value, flags=re.S | re.I)
            value = re.sub(r'<(?:br|/p|/div|/li|/tr|/h\d)\b[^>]*>', '\n', value, flags=re.I)
            value = unescape(re.sub(r'<[^>]+>', ' ', value))
        out.append(value)
    return '\n'.join(out)


def own_text(text: str, language: Language = ENGLISH) -> str:
    """The message's own words: quoted reply text and the signature left out."""
    kept = []
    for line in (text or '').replace('\r\n', '\n').split('\n'):
        if line.strip() in ('--', '-- ') or language.quote_starts.match(line):
            break
        if line.lstrip().startswith('>'):
            continue
        kept.append(line)
    return '\n'.join(kept)[:READ_CHARS]


def sentence_around(text: str, start: int, end: int) -> str:
    """The sentence (or line) around a match."""
    left = max(text.rfind(c, 0, start) for c in '.!?\n')
    right = [i for i in (text.find(c, end) for c in '.!?\n') if i >= 0]
    stop = min(right) + 1 if right else len(text)
    return re.sub(r'\s+', ' ', text[left + 1:stop]).strip()


def tidy_title(text: str, language: Language, limit: int = TITLE_CHARS) -> str:
    text = language.greeting.sub('', re.sub(r'\s+', ' ', text).strip()).strip(' ,;:-')
    if len(text) > limit:
        cut = text[:limit - 1]
        text = (cut[:cut.rfind(' ')] if ' ' in cut else cut).rstrip(' ,;:-') + '…'
    return text[:1].upper() + text[1:]


# ---------------------------------------------------------------------------------------------------- dates
@dataclass
class FoundDate:
    start: int
    end: int
    text: str
    day: dt.date
    rank: int = 0      # 2: a deadline ("by Friday"), 1: tied to the message ("on Friday"), 0: just a date
    cue_start: int = -1  # where the deadline or tie word starts ("by" in "by Friday"), for the reason shown


def _valid(year: int, month: int, day: int) -> dt.date | None:
    try:
        return dt.date(year, month, day)
    except ValueError:
        return None


def _no_year(today: dt.date, month: int, day: int) -> dt.date | None:
    """A day and month without a year: this year's, unless that lies more than PAST_GRACE_DAYS back (then next
    year's). A date a few days back stays in the past (and is then not used)."""
    found = _valid(today.year, month, day)
    if found is None:
        return None
    if found < today - dt.timedelta(days=PAST_GRACE_DAYS):
        found = _valid(today.year + 1, month, day)
    return found


def _year(text: str) -> int | None:
    text = text.lstrip("'")
    if len(text) == 2:
        return 2000 + int(text)
    return int(text) if len(text) == 4 else None


def find_dates(text: str, today: dt.date, language: Language = ENGLISH) -> list[FoundDate]:
    """Every date in lower-case `text`, resolved against `today` (the day the item was received, in the space's time
    zone)."""
    found: list[FoundDate] = []
    taken: list[tuple[int, int]] = []

    def add(m: re.Match, day: dt.date | None) -> None:
        if day is None or any(a < m.end() and m.start() < b for a, b in taken):
            return
        taken.append((m.start(), m.end()))
        found.append(FoundDate(m.start(), m.end(), m.group(0).strip(), day))

    months = '|'.join(sorted(language.months, key=len, reverse=True))
    # 2026-12-20
    for m in re.finditer(r'(?<![\d/.-])(\d{4})-(\d{1,2})-(\d{1,2})(?![\d/-]|\.\d)', text):
        add(m, _valid(int(m[1]), int(m[2]), int(m[3])))
    # 20/12/2026, 20-12-2026, 20.12.2026, 20/12/26 (day first)
    for m in re.finditer(r'(?<![\d/.-])(\d{1,2})([/.-])(\d{1,2})\2(\d{4}|\d{2})(?![\d/-]|\.\d)', text):
        add(m, _valid(_year(m[4]), int(m[3]), int(m[1])))
    # 20 Dec, 20th December 2026, 20-Dec-2026, 20-DEC-26, 20 Dec '26
    for m in re.finditer(r'\b(\d{1,2})(?:st|nd|rd|th)?(?:\s+|-|\s*of\s+)(' + months + r')\.?'
                         r'(?:(?:,?\s+|-)(\d{4})|-(\d{2})|\s+(\'\d{2}))?\b', text):
        year = m[3] or m[4] or m[5]
        add(m, _valid(_year(year), language.months[m[2]], int(m[1])) if year
            else _no_year(today, language.months[m[2]], int(m[1])))
    # Dec 20, December 20th, 2026
    for m in re.finditer(r'\b(' + months + r')\.?\s+(\d{1,2})(?:st|nd|rd|th)?\b(?:,?\s+(\d{4})\b)?', text):
        add(m, _valid(int(m[3]), language.months[m[1]], int(m[2])) if m[3]
            else _no_year(today, language.months[m[1]], int(m[2])))
    # by 20/12 (day first, no year): only after a deadline word, so fractions and scores are left alone
    for m in re.finditer(r'(?<![\d/.-])(\d{1,2})/(\d{1,2})(?![\d/-]|\.\d)', text):
        if language.deadline_cues.search(text[max(0, m.start() - 40):m.start()]):
            add(m, _no_year(today, int(m[2]), int(m[1])))
    # by the 22nd
    for m in language.day_only.finditer(text):
        day = int(m[1])
        found_day = _valid(today.year, today.month, day)
        if found_day is not None and found_day < today:
            nxt = (today.replace(day=1) + dt.timedelta(days=32)).replace(day=1)
            found_day = _valid(nxt.year, nxt.month, day)
        add(m, found_day)
    # Friday, this Friday, next Friday
    weekdays = '|'.join(language.weekdays)
    for m in re.finditer(r'\b(?:(this|next|coming)\s+)?(' + weekdays + r')\b', text):
        wanted = language.weekdays[m[2]]
        if m[1] in language.weekday_next:
            monday = today + dt.timedelta(days=7 - today.weekday())
            add(m, monday + dt.timedelta(days=wanted))
        else:
            add(m, today + dt.timedelta(days=(wanted - today.weekday()) % 7))
    # today, tomorrow, next week, end of the month, ...
    for pattern, meaning in language.relative:
        for m in pattern.finditer(text):
            add(m, relative_day(today, meaning))
    for m in language.in_days.finditer(text):
        n = int(m[1]) if m[1].isdigit() else language.numbers[m[1]]
        add(m, today + dt.timedelta(days=n * (7 if m[2].startswith('week') else 1)))
    for f in found:
        window = max(0, f.start - 40)
        before = text[window:f.start]
        for rank, cues in ((2, language.deadline_cues), (1, language.soft_cues)):
            cue = cues.search(before)
            if cue:
                f.rank, f.cue_start = rank, window + cue.start()
                break
    return sorted(found, key=lambda f: f.start)


def relative_day(today: dt.date, meaning: str) -> dt.date:
    if meaning == 'today':
        return today
    if meaning == 'tomorrow':
        return today + dt.timedelta(days=1)
    if meaning == 'day_after':
        return today + dt.timedelta(days=2)
    if meaning == 'next_week':
        return today + dt.timedelta(days=7 - today.weekday())
    if meaning == 'end_of_week':
        return today + dt.timedelta(days=(4 - today.weekday()) % 7)
    if meaning == 'end_of_month':
        return today.replace(day=calendar.monthrange(today.year, today.month)[1])
    if meaning == 'next_month':
        return (today.replace(day=1) + dt.timedelta(days=32)).replace(day=1)
    raise ValueError(meaning)


def find_time(text: str, language: Language = ENGLISH) -> tuple[re.Match, dt.time] | None:
    for m in language.times.finditer(text):
        if m[1]:
            hour, minute, half = int(m[1]), int(m[2]), m[3]
        elif m[4]:
            hour, minute, half = int(m[4]), int(m[5] or 0), m[6]
        else:
            hour, minute, half = int(m[7]), 0, None
        if half:
            if not 1 <= hour <= 12:
                continue
            hour = hour % 12 + (12 if half.startswith('p') else 0)
        if hour > 23 or minute > 59:
            continue
        return m, dt.time(hour, minute)
    return None


# ---------------------------------------------------------------------------------------------------- the decision
@dataclass
class Suggestion:
    kind: str                      # request, bill or appointment
    title: str
    due: dt.date | None
    reason: list[tuple[str, str]] = field(default_factory=list)   # (request|bill|appointment|date|time, the words)

    def reason_json(self) -> str:
        return json.dumps([list(r) for r in self.reason])


AUTOMATED_SENDER = re.compile(
    r'^(?:no-?reply|do-?not-?reply|donotreply|alerts?|notifications?|notify|mailer-daemon|bounces?|news'
    r'|newsletters?|updates?|marketing|offers?|promo(?:tions)?|info|statements?|estatements?)\b', re.I)


def detect(text: str, subject: str, received: dt.datetime, tz: dt.tzinfo, days_ahead: int,
           sender: str = '', notice: bool = False, languages: tuple[str, ...] = ('en',)) -> Suggestion | None:
    """Whether a message looks like a task. `text` is the message's own text (quotes already cut for mail), `subject`
    the mail's subject ('' for chat), `received` when it arrived, `tz` the space's time zone, `sender` the mail
    address (automated senders are read like notices), `notice` a chat notice (bots)."""
    for code in languages:
        found = _detect(LANGUAGES[code], text, subject, received, tz, days_ahead, sender, notice)
        if found:
            return found
    return None


def _first_request(language: Language, low: str) -> re.Match | None:
    for m in language.requests.finditer(low):
        if not language.not_requests.match(low[m.end():m.end() + 20]):
            return m
    return None


def _detect(language: Language, text: str, subject: str, received: dt.datetime, tz: dt.tzinfo, days_ahead: int,
            sender: str, notice: bool) -> Suggestion | None:
    subject = (subject or '').strip()
    is_reply = bool(re.match(r'^\s*re\s*:', subject, re.I))
    own_subject = language.reply_prefix.sub('', subject).strip()
    # The subject is read too, unless it is the subject of a reply (it repeats someone else's words).
    whole = ((own_subject + '\n') if own_subject and not is_reply else '') + (text or '')
    low = whole.lower().replace('’', "'").replace('‘', "'")
    if not low.strip() or language.never.search(low):
        return None
    bulk = bool(language.bulk.search(low))
    automated = notice or bool(language.automated.search(low)) or bool(
        AUTOMATED_SENDER.match((sender or '').split('@')[0]))

    today = aware(received).astimezone(tz).date()
    last = today + dt.timedelta(days=days_ahead)
    dates = [d for d in find_dates(low, today, language) if today <= d.day <= last]
    clock = find_time(low, language)

    when = max(dates, key=lambda d: (d.rank, -d.start)) if dates else None
    request = _first_request(language, low)
    bill = (language.strong_bills if bulk or automated else language.bills).search(low)
    appointment = language.appointments.search(low)

    if bill and when:
        kind, match = 'bill', bill
    elif appointment and (when or clock) and not bulk:
        kind, match = 'appointment', appointment
        if when is None:  # a time alone: today, or tomorrow when that time has passed
            local = aware(received).astimezone(tz)
            day = today if clock[1] > local.time() else today + dt.timedelta(days=1)
            when = FoundDate(clock[0].start(), clock[0].end(), clock[0].group(0).strip(), day)
    elif request and not bulk and not automated:
        kind, match = 'request', request
    else:
        return None
    if dates:
        # The deadline first ("by Friday" before "on Friday" before a bare date), then the date nearest the phrase.
        when = max(dates, key=lambda d: (d.rank, -abs(d.start - match.start())))

    reason = [(kind, whole[match.start():match.end()].strip())]
    if when:
        reason.append(('date', whole[when.cue_start if when.rank == 2 else when.start:when.end].strip()))
    if clock and kind != 'bill' and (not when or clock[0].start() != when.start):
        reason.append(('time', whole[clock[0].start():clock[0].end()].strip()))
    sentence = sentence_around(whole, match.start(), match.end())
    if kind != 'request' and own_subject and own_subject.lower() not in language.generic_subjects \
            and len(own_subject) >= 4:
        title = tidy_title(own_subject, language, TITLE_MAX)
    else:
        title = tidy_title(sentence, language) or tidy_title(own_subject, language, TITLE_MAX)
    return Suggestion(kind=kind, title=title[:TITLE_MAX], due=when.day if when else None, reason=reason)


# ---------------------------------------------------------------------------------------------------- the index
@dataclass(frozen=True)
class Options:
    """What the rules need from the space and the settings."""
    on: bool
    tz: dt.tzinfo
    days_ahead: int


def options(config, space) -> Options:
    return Options(on=bool(config.utc_suggest_tasks) and space.suggest_tasks, tz=zone(space.time_zone),
                   days_ahead=config.utc_suggest_days_ahead)


async def consider(s: AsyncSession, item: UtcItem, text: str, opts: Options | None, sender: str = '',
                   notice: bool = False) -> UtcItemSuggestion | None:
    """Keep a suggestion on a newly read incoming message when it looks like a task. An item is decided once: one that
    already has a suggestion (suggested, made or dismissed) is left as it is."""
    if opts is None or not opts.on or item.direction != 'in' or item.kind not in ('message', 'document'):
        return None
    if await s.get(UtcItemSuggestion, item.id) is not None:
        return None
    subject = item.title if item.channel in ('mail', 'document') else ''  # a document's title reads like a subject
    found = detect(text, subject, item.sent_at, opts.tz, opts.days_ahead,
                   sender=sender, notice=notice)
    if found is None:
        return None
    row = UtcItemSuggestion(item_id=item.id, space=item.space, state=SUGGESTION_SUGGESTED, kind=found.kind,
                            reason=found.reason_json(), title=found.title, due=found.due)
    s.add(row)
    await s.flush()
    return row


def suggestion_out(row: UtcItemSuggestion) -> dict:
    return {'state': row.state, 'kind': row.kind, 'title': row.title, 'due': row.due.isoformat() if row.due else None,
            'reason': [{'kind': k, 'text': t} for k, t in json.loads(row.reason or '[]')],
            'task_id': str(row.task_id) if row.task_id else None}

