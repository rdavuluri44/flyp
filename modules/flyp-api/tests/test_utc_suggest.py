"""UTC task suggestions: the rules (requests, deadlines, bills, appointments; one-time codes, newsletters and automated
notices left alone; quotes ignored), dates resolved against the received time in the space's time zone, and the
suggestion on the item (shown, dismissed for good, marked made by the task call, decided once at intake)."""
from __future__ import annotations

import datetime as dt
import json

import pytest

from flyp_api.settings import Config
from flyp_api.utc import suggest
from flyp_api.utc.spaces import Space, parse
from test_utc_tasks import BOB_CHAT, ME_CHAT, alice, home, thread  # noqa: F401 - fixtures
from utc_fakes import joined_room, member, message

IST = suggest.zone('Asia/Kolkata')
# Wednesday 16 December 2026, 09:00 in India.
RECEIVED = dt.datetime(2026, 12, 16, 3, 30, tzinfo=dt.timezone.utc)
D = dt.date


def look(text, subject='', received=RECEIVED, sender='', notice=False, days=365, tz=IST):
    return suggest.detect(suggest.own_text(text), subject, received, tz, days, sender=sender, notice=notice)


# ---------------------------------------------------------------------------------------------------- the rules
@pytest.mark.parametrize('text, due', [
    ('Could you send me the rent receipt by Friday?', D(2026, 12, 18)),
    ('Can you please pick up the kids at 4 pm tomorrow?', D(2026, 12, 17)),
    ('Please pay the school fees by 20/12/2026.', D(2026, 12, 20)),
    ('Kindly submit the form before 24-12-2026', D(2026, 12, 24)),
    ('Remind me to call the plumber next week', D(2026, 12, 21)),
    ("Don't forget mom's birthday on the 22nd!", D(2026, 12, 22)),
    ('I need you to sign the papers by end of the week', D(2026, 12, 18)),
    ('Hi Ravi, could you review the draft and share comments?', None),
    ('Can you book the hall for 2026-12-28?', D(2026, 12, 28)),
    ('Pls check the car tyres tmrw', D(2026, 12, 17)),
    ('please call the bank in 3 days', D(2026, 12, 19)),
    ('Could you renew the insurance before Dec 30?', D(2026, 12, 30)),
    ('Please transfer the rent before 5 pm today', D(2026, 12, 16)),
    ('Can you collect the parcel next Friday?', D(2026, 12, 25)),
    ('Please send the photos within two weeks', D(2026, 12, 30)),
    ('Could you fix the tap? The plumber said Friday works, but by Monday at the latest.', D(2026, 12, 21)),
    ('please pay the maid by 5/1', D(2027, 1, 5)),
])
def test_requests(text, due):
    found = look(text)
    assert found and found.kind == 'request', text
    assert found.due == due, text
    assert found.reason[0][0] == 'request'


@pytest.mark.parametrize('subject, text, sender, due', [
    ('Your electricity bill for December',
     'Dear Customer, your electricity bill of Rs 1,240 is due on 20/12/2026. Pay now to avoid a late fee.',
     'billing@power.example', D(2026, 12, 20)),
    ('Credit card statement', 'Total Amount Due: Rs. 12,345.00\nMinimum Amount Due: Rs. 600.00\n'
     'Payment Due Date: 05-01-2027\nTo unsubscribe from e-statements, click here.',
     'estatement@bank.example', D(2027, 1, 5)),
    ('', 'Your mobile postpaid bill of Rs 499 is generated. Due date 25-Dec-2026.', '', D(2026, 12, 25)),
    ('', 'Life insurance premium due on 28/12/2026 for policy 12345678. Ignore if paid.', '', D(2026, 12, 28)),
    ('Licence', 'Your driving licence expires on 20/01/2027. Renew it in time.', '', D(2027, 1, 20)),
    ('Property tax', 'Last date for payment of property tax is 31 December 2026.', '', D(2026, 12, 31)),
    ('', 'Your broadband subscription renewal is due on 2 Jan', '', D(2027, 1, 2)),
    ('Invoice 2041', 'Please find attached invoice 2041. Payment due by 30/12/2026.', 'accounts@shop.example',
     D(2026, 12, 30)),
])
def test_bills(subject, text, sender, due):
    found = look(text, subject, sender=sender)
    assert found and found.kind == 'bill', text
    assert found.due == due
    if subject:
        assert found.title == subject


@pytest.mark.parametrize('text, sender, received, due', [
    ('Your appointment with Dr. Rao is confirmed for 18 Dec 2026 at 10:30 AM', 'noreply@clinic.example', RECEIVED,
     D(2026, 12, 18)),
    ('Reminder: dentist appointment tomorrow at 10', '', RECEIVED, D(2026, 12, 17)),
    ('PTM is scheduled for Saturday, 9 am', '', RECEIVED, D(2026, 12, 19)),
    ('Meeting at 5 pm', '', RECEIVED, D(2026, 12, 16)),
    ('Meeting at 5 pm', '', dt.datetime(2026, 12, 16, 12, 30, tzinfo=dt.timezone.utc), D(2026, 12, 17)),
])
def test_appointments(text, sender, received, due):
    found = look(text, sender=sender, received=received)
    assert found and found.kind == 'appointment', text
    assert found.due == due


@pytest.mark.parametrize('subject, text, sender', [
    # one-time codes: never
    ('', '123456 is your OTP for login. Do not share it with anyone.', ''),
    ('', 'Use 482913 as your verification code. Valid till 20/12/2026.', ''),
    ('', 'Your one-time password is 4567 for a payment of Rs 2,000 due by 20/12/2026.', ''),
    ('Login code', 'Your login code is 99812. Please enter it within 10 minutes.', 'no-reply@app.example'),
    # bank and shop notices
    ('', 'Rs.5000 debited from A/c XX1234 on 15-12-26. Avl Bal Rs.20000. Not you? Call 18001234567', ''),
    ('', 'Your a/c is credited with Rs 10,000 on 16-12-2026 by NEFT. Please check your balance.', ''),
    ('Shipped', 'Your order has been shipped and will arrive tomorrow. Please keep the code ready.', ''),
    ('', 'Thank you for your payment of Rs 1,240. Please keep this receipt.', 'billing@power.example'),
    # newsletters and marketing
    ('Weekly digest', "This week's top stories. Please register by Friday for our free webinar.\nUnsubscribe", ''),
    ('Big sale', 'Flat 50% off! Sale ends 20 Dec. Shop now.', 'offers@shop.example'),
    ('', 'Renew your plan before 31/12/2026 and get 20% off. Use code SAVE20.', ''),
    ('Update', 'Please update your KYC before 31/12/2026.', 'noreply@bank.example'),
    # polite phrases, dates alone, past talk
    ('Minutes', 'Please find attached the minutes of the meeting.', ''),
    ('', 'Please let me know if you have any questions.', ''),
    ('', 'Please do not reply to this email.', ''),
    ('', 'Thanks, see you!', ''),
    ('Trip', 'Train tickets for Friday.', ''),
    ('', 'We met on 10 Dec, it was great.', ''),
    ('', 'Can you believe the match yesterday?', ''),
    ('', 'Please visit our website for the new menu.', ''),
    ('', 'For any help, please call us at 1800 123 456.', ''),
    ('', 'Kindly ignore this message if already paid.', ''),
    ('Happy birthday', 'Happy birthday! Have a great day.', ''),
    ('Re: Could you call me tomorrow?', 'Sure.', ''),
])
def test_not_tasks(subject, text, sender):
    assert look(text, subject, sender=sender) is None, text


def test_quotes_and_signatures_are_ignored():
    mail = ('Sounds good, thanks.\n\nOn Mon, 14 Dec 2026 at 10:00, Asha <asha@example.test> wrote:\n'
            '> Could you send the report by Friday?\n')
    assert look(mail) is None
    assert look('Done!\n> can you pay the bill by Friday?') is None
    assert look('See you.\n-- \nPlease call me any time on my mobile.') is None
    assert look('Fine.\n-----Original Message-----\nFrom: A\nPlease pay by 20/12/2026') is None
    # A forwarded message is read: someone forwards a bill and asks.
    fwd = 'Please pay this by Friday.\n\n---------- Forwarded message ---------\nYour bill is due on 20/12/2026.'
    found = look(fwd, 'Fwd: Water bill')
    assert found.kind == 'bill' and found.due == D(2026, 12, 20) and found.title == 'Water bill'


def test_html_mail_quotes_are_cut():
    email = {'textBody': [{'partId': '1', 'type': 'text/html'}], 'bodyValues': {'1': {'value':
             '<div>Thanks!</div><div class="gmail_quote">On Mon wrote:<blockquote>Could you pay by Friday?'
             '</blockquote></div>'}}}
    assert look(suggest.mail_plain(email)) is None
    email['bodyValues']['1']['value'] = '<p>Hi,</p><p>Could you <b>pay the rent</b> by Friday?</p>'
    assert look(suggest.mail_plain(email)).due == D(2026, 12, 18)


def test_notices_from_bots_and_far_or_past_dates():
    assert look('Please check the server by tomorrow', notice=True) is None
    far = look('Please renew the passport by 20/12/2029')
    assert far.kind == 'request' and far.due is None
    past = look('Please pay by 10/12/2026')
    assert past.kind == 'request' and past.due is None
    # A bill whose only date is past is no suggestion (a date is what makes a bill a task).
    assert look('Your bill of Rs 300 was due on 10/12/2026.') is None
    assert look('Please renew the passport by 20/12/2027', days=7).due is None


def test_titles_and_reasons():
    found = look('Hi Ravi, could you review the draft and share comments? Thanks')
    assert found.title == 'Could you review the draft and share comments?'
    assert found.reason == [('request', 'could you review')]
    found = look('Hello! Can you pick up the cake from the bakery near the station and bring it home by Friday '
                 'evening, before the guests arrive?')
    assert len(found.title) <= suggest.TITLE_CHARS and found.title.endswith('…')
    assert found.reason == [('request', 'Can you pick up'), ('date', 'by Friday')]
    found = look('Your appointment is confirmed for 18 Dec 2026 at 10:30 AM', 'Appointment confirmed')
    assert found.title == 'Appointment confirmed'
    assert found.reason == [('appointment', 'Appointment'), ('date', '18 Dec 2026'), ('time', '10:30 AM')]
    assert json.loads(found.reason_json())[0] == ['appointment', 'Appointment']
    # A generic subject gives way to the sentence.
    assert look('Your bill is due on 20/12/2026.', 'Reminder').title == 'Your bill is due on 20/12/2026.'


# ---------------------------------------------------------------------------------------------------- dates
@pytest.mark.parametrize('text, day', [
    ('friday', D(2026, 12, 18)), ('next friday', D(2026, 12, 25)), ('this friday', D(2026, 12, 18)),
    ('wednesday', D(2026, 12, 16)), ('monday', D(2026, 12, 21)), ('next week', D(2026, 12, 21)),
    ('end of the month', D(2026, 12, 31)), ('next month', D(2027, 1, 1)), ('day after tomorrow', D(2026, 12, 18)),
    ('tonight', D(2026, 12, 16)), ('20 jan', D(2027, 1, 20)), ('10 dec', D(2026, 12, 10)),
    ('within two weeks', D(2026, 12, 30)), ('in a week', D(2026, 12, 23)), ('20/12/26', D(2026, 12, 20)),
    ('december 20th, 2026', D(2026, 12, 20)), ('20-dec-26', D(2026, 12, 20)), ('20.12.2026', D(2026, 12, 20)),
    ("20 dec '26", D(2026, 12, 20)), ('2027-02-03', D(2027, 2, 3)), ('3rd of january', D(2027, 1, 3)),
    ('by the 2nd', D(2027, 1, 2)), ('sept 5', D(2027, 9, 5)),
])
def test_dates(text, day):
    found = suggest.find_dates(text, D(2026, 12, 16))
    assert found and found[0].day == day, text


def test_dates_that_are_not_dates():
    today = D(2026, 12, 16)
    for text in ('31/02/2026', 'version 2.0.10', 'score 3/4', 'call 1800-123-4567', 'rs 10.50', 'the sun sat'):
        assert suggest.find_dates(text, today) == [], text
    # 20/12 without a year only after a deadline word
    assert suggest.find_dates('by 20/12', today)[0].day == D(2026, 12, 20)
    assert suggest.find_dates('20 dec 10 am', today)[0].day == D(2026, 12, 20)


def test_relative_dates_use_the_space_time_zone():
    late = dt.datetime(2026, 12, 16, 20, 0, tzinfo=dt.timezone.utc)  # 17 December 01:30 in India
    assert look('Can you call the bank tomorrow?', received=late).due == D(2026, 12, 18)
    assert look('Can you call the bank tomorrow?', received=late, tz=dt.timezone.utc).due == D(2026, 12, 17)


def test_time_zones_and_space_options(tmp_path):
    assert suggest.zone('Asia/Kolkata').utcoffset(RECEIVED) == dt.timedelta(hours=5, minutes=30)
    with pytest.raises(ValueError):
        suggest.zone('Mars/Olympus')
    rows = {'spaces': [{'name': 'one'}, {'name': 'two', 'suggest_tasks': False, 'time_zone': 'UTC'}]}
    spaces = parse(rows)
    assert spaces['one'].suggest_tasks and spaces['one'].time_zone == 'Asia/Kolkata'
    assert not suggest.options(Config(), spaces['two']).on
    assert suggest.options(Config(), spaces['one']).on
    assert not suggest.options(Config().with_values(utc_suggest_tasks=0), spaces['one']).on
    for bad in ({'name': 'three', 'suggest_tasks': 'yes'}, {'name': 'three', 'time_zone': 'Nowhere/Town'}):
        with pytest.raises(ValueError):
            parse({'spaces': [bad]})
    assert Space(name='x').time_zone == 'Asia/Kolkata'


# ---------------------------------------------------------------------------------------------------- on the items
WHEN = '2026-12-16T03:30:00Z'


def deliver(home, subject, text, box='mb-in'):
    home.mail.contacts = ['friend@example.test']
    email_id = home.mail.deliver('friend@example.test', 'Friend', subject, text, box=box, when=WHEN)
    home.take_mail()
    return email_id


def item_titled(api, title):
    return next(i for i in thread(api, 'Friend') if i['title'] == title)


def test_suggestion_on_mail_made_into_a_task(home, alice):
    deliver(home, 'Hall booking', 'Hi, could you book the hall by Friday? Forty chairs.')
    it = item_titled(alice, 'Hall booking')
    sug = it['suggestion']
    assert sug['state'] == 'suggested' and sug['kind'] == 'request' and sug['due'] == '2026-12-18'
    assert sug['title'] == 'Could you book the hall by Friday?'
    assert sug['reason'] == [{'kind': 'request', 'text': 'could you book'}, {'kind': 'date', 'text': 'by Friday'}]
    assert [i['id'] for i in alice.get('/api/utc/home/suggestions').json()['items']] == [it['id']]
    # The person makes it, from the pre-filled form (slice 4's call).
    r = alice.post(f"/api/utc/home/items/{it['id']}/task", {'title': sug['title'], 'due': sug['due']})
    assert r.status_code == 200 and r.json()['created']
    task = r.json()['task']
    assert home.vikunja.tasks[task['id']]['due_date'] == '2026-12-18T12:00:00Z'
    it = item_titled(alice, 'Hall booking')
    assert it['suggestion']['state'] == 'made' and it['suggestion']['task_id']
    assert alice.get('/api/utc/home/suggestions').json()['items'] == []
    r = alice.post(f"/api/utc/home/items/{it['id']}/suggestion/dismiss")
    assert (r.status_code, r.json()['error']) == (409, 'utc_suggestion_made')


def test_a_task_made_without_the_suggestion_also_marks_it_made(home, alice):
    deliver(home, 'Rent', 'Please pay the rent by 20/12/2026.')
    it = item_titled(alice, 'Rent')
    alice.post(f"/api/utc/home/items/{it['id']}/task", {})
    assert item_titled(alice, 'Rent')['suggestion']['state'] == 'made'


def test_dismissed_stays_dismissed_and_intake_is_idempotent(home, alice):
    email_id = deliver(home, 'Cake', 'Can you pick up the cake tomorrow?')
    it = item_titled(alice, 'Cake')
    assert it['suggestion']['due'] == '2026-12-17'
    r = alice.post(f"/api/utc/home/items/{it['id']}/suggestion/dismiss")
    assert r.status_code == 200 and r.json()['suggestion']['state'] == 'dismissed'
    assert alice.post(f"/api/utc/home/items/{it['id']}/suggestion/dismiss").status_code == 200  # again: no change
    # The mail changes and is taken in again: still one suggestion, still dismissed.
    home.mail.move(email_id, 'mb-in')
    home.take_mail()
    again = item_titled(alice, 'Cake')
    assert again['id'] == it['id'] and again['suggestion']['state'] == 'dismissed'
    assert alice.get('/api/utc/home/suggestions').json()['items'] == []


def test_no_suggestion_refusals_and_space_access(home, alice):
    deliver(home, 'Hello', 'Thanks for the lovely evening!')
    it = item_titled(alice, 'Hello')
    assert it['suggestion'] is None
    r = alice.post(f"/api/utc/home/items/{it['id']}/suggestion/dismiss")
    assert (r.status_code, r.json()['error']) == (404, 'utc_suggestion_not_found')
    r = alice.post('/api/utc/home/items/00000000-0000-0000-0000-000000000000/suggestion/dismiss')
    assert (r.status_code, r.json()['error']) == (404, 'utc_not_found')
    r = alice.post(f"/api/utc/other/items/{it['id']}/suggestion/dismiss")
    assert (r.status_code, r.json()['error']) == (404, 'utc_unknown_space')
    assert alice.get('/api/utc/other/suggestions').json() == {'error': 'utc_unknown_space'}


def test_junk_keeps_its_suggestion_hidden_until_not_junk(home, alice):
    home.mail.deliver('stranger@example.test', 'Stranger', 'Pay now', 'Please pay the fee by 20/12/2026.',
                      box='mb-junk', when=WHEN)
    home.take_mail()
    junk = next(i for i in alice.get('/api/utc/home/junk').json()['items'] if i['title'] == 'Pay now')
    assert junk['suggestion'] is None
    out = alice.post(f"/api/utc/home/items/{junk['id']}/not-junk").json()
    assert out['suggestion']['state'] == 'suggested' and out['suggestion']['due'] == '2026-12-20'


def test_chat_suggestions_otp_and_own_messages(home, alice):
    ts = int(RECEIVED.timestamp() * 1000)
    home.chat.syncs.append({'next_batch': 's1', 'rooms': {'join': {'!dm:chat.test': joined_room(
        [member(ME_CHAT, 'Me'), member(BOB_CHAT, 'Bob Example')],
        [message('$1', BOB_CHAT, 'Can you book the cab for tomorrow?', ts),
         message('$2', BOB_CHAT, '481516 is your OTP. Do not share it with anyone.', ts),
         message('$3', ME_CHAT, 'Could you remind me to call mom tomorrow?', ts),
         message('$4', BOB_CHAT, '> <@me:chat.test> Please pay the bill by Friday\n\nok, noted', ts)])}}})
    home.take_chat()
    items = {i['preview'][:12]: i for i in thread(alice, 'Bob Example')}
    assert items['Can you book']['suggestion']['due'] == '2026-12-17'
    assert items['481516 is yo']['suggestion'] is None
    assert items['Could you re']['suggestion'] is None  # sent by the space itself
    assert items['> <@me:chat.']['suggestion'] is None  # only the quoted part asks
    # The same events again (a restart of the encryption worker): nothing new.
    home.chat.syncs.append({'next_batch': 's2', 'rooms': {'join': {'!dm:chat.test': joined_room(
        [], [message('$1', BOB_CHAT, 'Can you book the cab for tomorrow?', ts)])}}})
    home.take_chat()
    assert len(alice.get('/api/utc/home/suggestions').json()['items']) == 1


def test_suggestions_off_for_the_server(home, alice, monkeypatch):
    monkeypatch.setattr(suggest, 'options', lambda config, space: suggest.Options(False, IST, 365))
    deliver(home, 'Hall', 'Could you book the hall by Friday?')
    assert item_titled(alice, 'Hall')['suggestion'] is None
