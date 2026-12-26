import io
import os
import tempfile
import urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path

import alert
import digest
import latest
import notify
from notify import broken_note, message

# A busy model is asked again next time, one that reached its daily limit is not.
asked, state = [], {}
def gemini(request, timeout):
    model = request.full_url.split("/")[-1].split(":")[0]
    asked.append(model)
    code, text = state.get(model, (200, ""))
    if code != 200:
        raise urllib.error.HTTPError(request.full_url, code, "", {}, io.BytesIO(text.encode()))
    return io.BytesIO(b'{"candidates": [{"content": {"parts": [{"text": "[]"}]}}]}')
os.environ.setdefault("GEMINI_API_KEY", "x")
real, digest.urllib.request.urlopen = digest.urllib.request.urlopen, gemini
best, second, third = digest.MODELS
day = (429, "x" * 400 + "GenerateRequestsPerDayPerProjectPerModel-FreeTier")
assert digest.ask("") == [] and asked == [best]
state.update({best: day, second: (503, "")})
asked.clear(); digest.ask(""); assert asked == [best, second, third]
asked.clear(); digest.ask(""); assert asked == [second, third]
state.update({second: (429, "PerMinute"), third: day})
try:
    digest.ask("")
    raise AssertionError("did not fail")
except RuntimeError:
    pass
assert digest.used_up == {best, third}
asked.clear(); digest.ask("", models=digest.MODELS + [digest.LITE]); assert asked == [second, digest.LITE]
digest.used_up.clear()
digest.urllib.request.urlopen = real

NOW = datetime(2026, 12, 13, 3, 20, tzinfo=timezone.utc)  # 06:20 in Istanbul


def story(link, hours_ago=1, region="kibris"):
    return {"link": link, "title": f"t{link}", "summary": "", "source": f"s{link}", "region": region,
            "date": (NOW - timedelta(hours=hours_ago)).isoformat(timespec="seconds")}


def urls(card):
    return [link["url"] for link in card["links"]]


base = {"title": "T", "summary": " s ", "region": "dunya", "topic": "Ekonomi", "importance": 9, "stale": False}
cards = [digest.plain_card(story("z"))]
digest.apply([
    {**base, "stories": [1, 2], "card": 0},
    {**base, "stories": [2, 3], "card": 1},  # 2 is already used
    {**base, "stories": [99], "card": 0},  # no such story
    {**base, "stories": [4], "card": 2},  # card 2 was not on the list Gemini saw
], [story(x) for x in "abcd"], cards)
assert [urls(c) for c in cards] == [["z", "c"], ["a", "b"], ["d"]]
assert (cards[0]["title"], cards[0]["importance"], cards[1]["summary"]) == ("tz", 5, "s")

assert digest.due(NOW, {}) and not digest.due(NOW, {"2026-12-13": {}})
assert not digest.due(NOW - timedelta(hours=2), {})  # 04:20 is too early

# One new development keeps a card fresh. Stale cards go last and stay out of the message.
cards = []
digest.apply([{**base, "stories": [1], "card": 0, "stale": True}, {**base, "stories": [2], "card": 0, "stale": True}],
             [story("a"), story("b")], cards)
digest.apply([{**base, "stories": [1], "card": 1}], [story("c")], cards)
assert [c["stale"] for c in cards] == [False, True]
assert notify.pick({"cards": cards}) == cards[:1]

# Gemini handles the first batch and then fails: nothing is lost, nothing from yesterday repeats.
digest.BATCH = 2
digest.label = lambda stories: {}  # the lite model is down: the old order stays
answers = [[{**base, "stories": [1], "card": 0, "stale": True}, {**base, "stories": [2], "card": 0}]]
digest.time.sleep = lambda seconds: None
digest.BRIEF_TIME = 0  # the lite model is down too
digest.ask = lambda prompt, *lite: answers.pop() if answers else (_ for _ in ()).throw(RuntimeError("limit"))
yesterday = {"to": (NOW - timedelta(days=1)).isoformat(timespec="seconds"), "cards": [digest.plain_card(story("old"))]}
status = {}
made = digest.make_digest(NOW, [story("a"), story("old"), story("b"), story("c"), story("x", 40)],
                          {"2026-12-12": yesterday}, status)
assert [urls(c) for c in made["cards"]] == [["b"], ["c"], ["a"]]
assert status["Gemini"]["error"] == "RuntimeError: limit"

# The lite model writes what is left: it is asked again after a failure, joins the same event, and what it skips stays plain.
digest.BRIEF_TIME = 60
konya = {"summary": "s", "importance": 3, "region": "turkiye", "topic": "Olaylar", "guney": True}
replies = [RuntimeError("503"), [{**konya, "n": 1, "title": "Konya'da 5 katlı bina çöktü"}, {**konya, "n": 1, "title": "again"},
                                 {**konya, "n": 2, "title": "Konya'da 5 katlı bina çöktü: 2 yaralı"}, {**konya, "n": 9, "title": "?"}]]
def lite(prompt, *rest):
    if not rest:
        raise RuntimeError("limit")  # the better models are used up
    reply = replies.pop(0)
    if isinstance(reply, Exception):
        raise reply
    return reply
digest.ask = lite
status = {}
made_lite = digest.make_digest(NOW, [story("k"), story("m"), story("n")], {"2026-12-12": yesterday}, status)
assert made_lite["cards"][0]["importance"] == 3 and status["Gemini"]["last_ok"] is None  # one story stayed plain
replies = [[{**konya, "n": 1, "title": "Bir"}]]
digest.make_digest(NOW, [story("k")], {"2026-12-12": yesterday}, status)
assert status["Gemini"]["last_ok"] == NOW.isoformat() and not broken_note(status, NOW)
replies = []
assert "25 Aralık Cuma, 26 Aralık Cumartesi" in digest.calendar(datetime(2026, 12, 23, 21, 30, tzinfo=timezone.utc))
assert "23 Aralık Çarşamba 2026 22:51" in digest.story_line(1, {**story("a"), "date": "2026-12-23T19:51:16+00:00"})
assert sorted((urls(c), c["region"], c["summary"], c["guney"]) for c in made_lite["cards"]) == [
    (["k", "m"], "turkiye", "s", False), (["n"], "kibris", "", False)] and not replies

# A weekday that does not fit its date: the site's own words decide which of the two is wrong.
def fixed(text, source, date="2026-12-24T15:00:00+00:00"):
    return digest.fix_dates(text, [{"title": "", "summary": source, "date": date}])
assert fixed("29 Aralık Pazartesi gününden", "PAZARTESİ gününden itibaren") == "28 Aralık Pazartesi gününden"
assert fixed("26 Aralık Cuma günü", "Cuma günü saat 19.00") == "25 Aralık Cuma günü"
assert fixed("29 Aralık Pazartesi günü", "29 Aralık pazartesi") == "29 Aralık günü"
assert fixed("29 Aralık Pazartesi günü", "29.12.2026 pazartesi") == "29 Aralık günü"
assert fixed("26 Aralık Cuma günü", "cumartesi") == "26 Aralık günü"
assert fixed("1 Ocak Perşembe", "perşembe") == "31 Aralık Perşembe"
assert fixed("2 Ocak 2027 Cuma", "cuma") == "1 Ocak 2027 Cuma"
for right in ("28 Aralık Pazartesi", "1 Ocak Cuma", "31 Kasım Pazar", "24 Aralık'ta, Cuma"):
    assert fixed(right, "pazartesi cuma pazar") == right

# Labelled stories go one region per batch, sorted by topic; unlabelled ones come last.
labels = {"a": ("dunya", "Spor"), "b": ("kibris", "Spor"), "c": ("kibris", "Siyaset"), "d": ("dunya", "Siyaset")}
assert [[s["link"] for s in b] for b in digest.by_region([story(x) for x in "abcde"], labels)] == [["c", "b"], ["d", "a"], ["e"]]

# Only stories about Cyprus can be in the South, and one northern story keeps a card in the North.
cards = []
digest.apply([{**base, "stories": [1], "card": 0, "guney": True},
              {**base, "stories": [2], "card": 0, "region": "kibris", "guney": True}], [story("a"), story("b")], cards)
assert [c["guney"] for c in cards] == [False, True]
digest.apply([{**base, "stories": [1], "card": 2, "region": "kibris", "guney": False}], [story("c")], cards)
assert not cards[1]["guney"]

# Late stories: each once, newest first, and a new morning digest starts the list again.
morning = {"2026-12-13": {"to": (NOW - timedelta(hours=2)).isoformat(), "cards": [digest.plain_card(story("used"))]}}
digest.ask = lambda prompt, schema, models: [{"n": 1, "title": "", "summary": "s", "region": "kibris", "topic": "Spor", "importance": 9, "guney": True},
                                             {"n": 1, "title": "x", "summary": "", "region": "dunya", "topic": "Spor", "importance": 9, "guney": True},
                                             {"n": 2, "title": "B", "summary": "", "region": "dunya", "topic": "Spor", "importance": 9, "guney": True}]
late = latest.update([story("n1"), story("used"), story("n2", 3)], morning, {"from": "old", "cards": [{"links": []}]})
assert [(urls(c), c["title"], c["guney"]) for c in late["cards"]] == [(["n1"], "tn1", True), (["n2"], "B", False)]
crash = {"title": "Lefkoşa-Gazimağusa Yolunda Kaza: 1 Ölü, 5 Yaralı", "region": "kibris"}
assert digest.same_event(crash, {"title": "Lefkoşa-Gazimağusa yolundaki kazada 1 ölü, 5 yaralı", "region": "kibris"})
assert not digest.same_event(crash, {**crash, "region": "dunya"})
assert not digest.same_event(crash, {"title": "Lefkoşa'da yangın: 2 yaralı", "region": "kibris"})
two = latest.merge([{**crash, "summary": "", "date": "1", "links": ["a"]}, {**crash, "summary": "s", "date": "2", "links": ["b"]}])
assert [(c["links"], c["summary"], c["date"]) for c in two] == [(["a", "b"], "s", "2")]
digest.ask = lambda prompt, schema, models: (_ for _ in ()).throw(AssertionError("asked for nothing"))
assert latest.update([story("n1"), story("used")], morning, late) is late

# A busy Gemini is asked again, until the time is up.
digest.time.sleep = lambda seconds: None
replies = [RuntimeError("x: 503 busy"), []]
def busy(prompt):
    reply = replies.pop(0)
    if isinstance(reply, Exception):
        raise reply
    return reply
digest.ask = busy
assert digest.ask_patiently("", digest.time.monotonic() + 999) == [] and not replies
replies = [RuntimeError("x: 503 busy"), []]
try:
    digest.ask_patiently("", 0)
    raise AssertionError("kept asking")
except RuntimeError:
    pass

# The message uses Gemini's short texts, escapes them, and falls back to the card's own title.
notify.ask = lambda prompt, schema, models: [{"number": 2, "headline": "A & B", "line": "x < y"}, {"number": 9, "headline": "?", "line": ""}]
assert message(made, NOW) == "<b>☀️ Günaydın! 13 Aralık Pazar</b>\n\n<b>🏝 tc</b>\n\n<b>🌍 A &amp; B</b>\nx &lt; y"
notify.ask = lambda prompt, schema, models: (_ for _ in ()).throw(RuntimeError("limit"))
assert message(made, NOW).endswith("<b>🏝 tc</b>\n\n<b>🌍 T</b>\ns")
assert broken_note({"AA": {"last_ok": None, "error": "x"}, "BRT": {"last_ok": NOW.isoformat(), "error": "x"}}, NOW).endswith("kaynak: AA")
assert broken_note({"BRT": {"last_ok": NOW.isoformat(), "error": None}}, NOW) == ""

# The message goes out once a day. A failed one is sent by the next run.
posts, broken = [], True
def post(chat, text, link=None):
    if broken:
        raise SystemExit("down")
    posts.append(chat)
notify.send = post
os.environ.update(TELEGRAM_CHANNEL="channel", TELEGRAM_CHAT_ID="owner", SITE_URL="x")
with tempfile.TemporaryDirectory() as folder:
    notify.DAYS, notify.SENT, notify.STATUS = Path(folder), Path(folder) / "sent.json", Path(folder) / "status.json"
    later = NOW + timedelta(hours=1)  # 07:20
    notify.save(notify.DAYS / "2026-12-13.json", made)
    notify.main(later)  # no record yet: stay silent
    assert notify.load(notify.SENT, None) == "2026-12-13" and not posts
    notify.save(notify.SENT, "2026-12-12")
    try:
        notify.main(later)
        raise AssertionError("did not fail")
    except SystemExit:
        pass
    assert notify.load(notify.SENT, None) == "2026-12-12"
    broken = False
    notify.main(NOW - timedelta(hours=1))  # 05:20: the digest is ready, the message waits for a later run
    assert not posts and notify.load(notify.SENT, None) == "2026-12-12"
    notify.main(later)
    notify.main(later)
    assert posts == ["channel"]

assert alert.late(later, "2026-12-12") and not alert.late(later, "2026-12-13")
assert not alert.late(NOW, "2026-12-12") and not alert.late(later + timedelta(minutes=20), "2026-12-12")
print("ok")
