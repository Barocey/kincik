"""Every run: the lite model gives each story that came after the morning digest a title and a summary.

They go to data/latest.json and on top of the page as "Son gelenler". The morning paper keeps its order.
If the model fails, the stories wait for the next run. The next morning digest takes them all again.
"""
from datetime import datetime, timedelta

from collect import NEWS, ROOT, load, save
from digest import brief, load_days, same_event

LATEST = ROOT / "data/latest.json"
PER_RUN = 40  # newest first, so a busy hour is caught up in the next runs


def update(stories, days, latest):
    """Return latest with cards for up to PER_RUN new stories. Raises RuntimeError if the model fails."""
    if not days:
        return latest
    start = max(d["to"] for d in days.values())
    if latest.get("from") != start:  # a new morning digest took the old ones
        latest = {"from": start, "cards": []}
    used = {link["url"] for day in days.values() for card in day["cards"] for link in card["links"]}
    used |= {link["url"] for card in latest["cards"] for link in card["links"]}
    oldest = (datetime.fromisoformat(start) - timedelta(hours=6)).isoformat(timespec="seconds")
    new = [s for s in stories if s["link"] not in used and s["date"] >= oldest][:PER_RUN]
    if not new:
        return latest
    latest["cards"] += brief(new)
    latest["cards"] = merge(latest["cards"])
    return latest


def merge(cards):
    """One card per event, oldest title kept, newest first."""
    merged = []
    for card in sorted(cards, key=lambda c: c["date"]):
        old = next((c for c in merged if same_event(c, card)), None)
        if old:
            old["links"] += card["links"]
            old["date"] = card["date"]
            old["summary"] = old["summary"] or card["summary"]
        else:
            merged.append(card)
    return sorted(merged, key=lambda c: c["date"], reverse=True)


def main():
    latest = load(LATEST, {})
    try:
        latest = update(load(NEWS, []), load_days(), latest)
    except (RuntimeError, KeyError, TypeError, AttributeError) as error:
        print(f"Waiting for the next run: {str(error)[:300]}")
    save(LATEST, latest)
    print(f"{len(latest.get('cards', []))} late stories")


if __name__ == "__main__":
    main()
