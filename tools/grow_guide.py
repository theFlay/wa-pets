"""Grow the hobby guides automatically, a few species per run.

Run from the repo root:
  python tools/grow_guide.py [--max N] [--refill N] [--delay SECONDS]

Candidates are species (not genera) that some state's official list allows
you to keep, or that the WA Organism List permits. Ones allowed without a
permit come first, then ones on a state keeping list, then ones with a common
name, then the hobby-heavy subcategories. For each
one it reads the English Wikipedia summary and, if the article really is about
that species, adds an "Unchecked" card to data/grown/<tab>.json with:
  - the first sentences of the summary (CC BY-SA, credited on the card)
  - the article's lead photo, only if it's on Wikimedia Commons (free licence);
    the ~320 px thumbnail URL goes into src/img_urls.json for fetch_photos.py
Species without a usable article get a "bare" card instead: name, status and
links, but no summary or photo. Each run also looks a few old bare cards up
again (--refill) and fills them in if Wikipedia has a usable article by then.

--max is the number of cards to add, not lookups: a failed lookup is replaced
by the next candidate. A run stops early when the tabs are full, Wikipedia
says to slow down, or too many lookups fail (see MAX_FAILS, LOOKUPS_PER_CARD).

Frogs, reptiles and birds grow into a second guide on that tab, skipping the
species already in the WA licence guide. Fungi are mostly diseases, so they
aren't grown. Species whose only keeping status is "Zoos and exhibitors only"
are skipped, and ones the summary calls a pest, weed or invasive get a
"Known pest" tag and sort last. Standard library only.
"""
import argparse, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import realms  # noqa: E402

UA = "wa-pets-guide-grower/1.0 (https://github.com/theFlay/wa-pets; static species guide)"
ROOT = realms.ROOT
GROWN = os.path.join(ROOT, "data", "grown")
TRIED = os.path.join(GROWN, "tried.json")  # only until migrate_tried() has run once
URLS = os.path.join(ROOT, "src", "img_urls.json")
RECHECK_DAYS = 30      # how long before a bare card is looked up again
LOOKUPS_PER_CARD = 3   # most lookups per run, as a multiple of --max
MAX_FAILS = 10         # failed lookups in a row that mean Wikipedia is down

# Most cards each tab may grow to. Keeps the site (and img/) well inside
# GitHub Pages' 1 GB: about 11,000 photos at ~25 KB each. Bare cards count too,
# and plants will get a lot of them (obscure plants rarely have articles).
CAPS = {"fauna": 1800, "mammals": 400, "aquatic": 800, "bugs": 2000, "plants": 8000}
SKIP_SUBS = {"bugs": {"mites", "flies", "truebugs"}}  # mostly pests, not kept
HOBBY_SUBS = {"bugs": {"ants", "beetles", "phasmids", "roaches", "spiders", "scorpions", "butterflies"},
              "plants": {"cacti", "orchids", "carnivorous", "aquatic", "bromeliads", "palms", "ferns"},
              "mammals": {"pets", "rodents", "rabbits"}, "aquatic": {"fresh", "marine", "crust"}}
KEEP = {"ok", "permit"}
ZOO = "Zoos and exhibitors only"
PEST = re.compile(r"\b(pests?|weeds?|invasive)\b", re.I)
DATA_JS = os.path.join(ROOT, "src", "data.js")
NOT_EPITHETS = {"form", "forms", "variety", "varieties", "hybrid", "hybrids", "strain", "strains", "species", "group"}
DANGER = re.compile(r"(?<!non-)(?<!not )\b(venomous|poisonous|highly toxic|toxic to (?:humans|people|pets|dogs|cats))\b", re.I)


def binom(name):
    """Genus and species, skipping a subgenus: 'Aethina (Idaethina) tumida' -> 'Aethina tumida'."""
    return " ".join([w for w in name.split() if not w.startswith("(")][:2])


def load(path, default):
    return json.load(open(path, encoding="utf-8")) if os.path.exists(path) else default


def save_cards(path, cards):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("[\n" + ",\n".join(json.dumps(c, ensure_ascii=False) for c in cards) + "\n]\n")


def candidates(cat, have):
    """Per tab, keepable species not already carded, best first."""
    out = {}
    for realm in CAPS:
        q = []
        for k, r in cat.rows[realm].items():
            if not re.fullmatch(r"[a-z]+ [a-z][a-z-]+", k) or k in have or k.split()[1] in NOT_EPITHETS:
                continue
            if r["sub"] in SKIP_SUBS.get(realm, ()) or not any(s["level"] in KEEP and s["label"] != ZOO for s in r["st"].values()):
                continue
            lv = {s["level"] for s in r["st"].values()}
            score = (3 if "ok" in lv else 0) + (2 if any(s != "WA" for s in r["st"]) else 0) \
                + (2 if r["c"] else 0) + (1 if r["sub"] in HOBBY_SUBS.get(realm, ()) else 0)
            q.append((-score, k, r))
        q.sort(key=lambda x: (x[0], x[1]))
        out[realm] = [x[2] for x in q]
    return out


class RateLimited(Exception):
    pass


def summary(sci):
    url = "https://en.wikipedia.org/api/rest_v1/page/summary/" + urllib.parse.quote(sci.replace(" ", "_")) + "?redirect=true"
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        # 503 with Retry-After is Wikimedia's other way of saying slow down
        if e.code == 429 or (e.code == 503 and e.headers.get("Retry-After")):
            raise RateLimited()
        if e.code == 404:
            return None
        raise


def first_sentences(text, limit=320):
    text = re.sub(r"\s+", " ", text or "").strip()
    if len(text) <= limit:
        return text
    cut = text[:limit]
    end = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
    return cut[:end + 1] if end > 80 else cut.rsplit(" ", 1)[0] + "..."


def listed_name(row, extract=""):
    """The official list's common name, or "" if it might not be English.
    WAOL plant names mix languages and cultivars ("Korallvippa", "'morgana'"):
    only trust one the English summary also uses, or one from a state keeping
    list (those are English)."""
    c = re.sub(r"^(.+?) \((.+)\)$", lambda x: x.group(2) + " " + x.group(1).lower(), row["c"])
    english = c.lower() in extract.lower() or any(s != "WA" for s in row.get("st", {}))
    return c if english and re.fullmatch(r"[A-Za-z][A-Za-z' -]*", c) else ""


def bare_card(row, checked=None):
    """A card for a species with no usable article. "photo" is "none" so
    fetch_photos.py doesn't ask Wikipedia too: there's no page to take a photo
    from, or it redirects to a genus page showing some other species."""
    sci, today = binom(row["n"]), time.strftime("%Y-%m-%d")
    c = listed_name(row)
    return {"n": (c[:1].upper() + c[1:]) if c else sci, "sci": sci, "sub": row["sub"], "note": "", "flags": "",
            "auto": today, "photo": "none", "bare": 1, "chk": checked or today}


def card_for(row, d):
    """A card from a Wikipedia summary, or None if the article isn't about this species."""
    sci = binom(row["n"])
    if not d or d.get("type") != "standard":
        return None, "no article"
    title, extract = d.get("title", ""), d.get("extract", "")
    # We asked for the species name, so a redirect (Acinonyx jubatus -> Cheetah)
    # is fine, unless it lands on a genus or family page.
    first = re.split(r"(?<=[.!?]) ", extract, maxsplit=1)[0]
    # ("is a fish of the family Cyprinidae" is a species; "is a small genus" isn't)
    desc = d.get("description", "")
    if not re.match(r"(sub)?species\b", desc, re.I) and (
            re.match(r"(genus|family|subfamily|order|tribe|list) ", desc, re.I)
            or re.search(r"\b(is|are|was) an? (?:(?!of\b)\w+ ){0,2}(genus|family|subfamily|tribe|order|group)\b", first)):
        return None, "genus or group article"
    note = first_sentences(extract)
    if len(note) < 40:
        return None, "summary too short"
    name = re.sub(r"\s*\([^)]*\)$", "", title)
    if name.lower() == sci.lower():
        # The name the English summary uses ("Adiantum pedatum, the northern
        # maidenhair fern, is ..." or "... known as the marbled headstander"),
        # else the official list's ("Stick insect (Giant walking)" reads as
        # "Giant walking stick insect"). The official lists' first common name
        # is sometimes another language ("adiante du Canada"), so it's second.
        end = r"(?:,| or | and |\.| \u2013| -| is| \()"
        m = re.match(re.escape(sci) + r"(?: \([^)]*\))?,? (?:the |a |an )([a-z][a-z' -]{2,40}?)" + end, extract, re.I) \
            or re.search(r"\bknown as (?:the |a |an )?([A-Za-z' -]{3,40}?)" + end, extract)
        c = m.group(1) if m else ""
        if not c:
            c = listed_name(row, extract)
        name = (c[:1].upper() + c[1:]) if c else sci
    card = {"n": name, "sci": sci, "sub": row["sub"], "note": note, "w": title,
            "flags": "d" if DANGER.search(extract) else "", "auto": time.strftime("%Y-%m-%d")}
    if PEST.search(extract):
        card["pest"] = 1  # shown with a "Known pest" tag, after the other cards
    th = (d.get("thumbnail") or {}).get("source", "")
    if "/wikipedia/commons/" not in th:
        card["photo"] = "none"  # no photo, or a non-free local one we shouldn't copy
    return card, th if card.get("photo") != "none" else ""


def migrate_tried(cards, queues):
    """One-off: species the old version remembered in tried.json (no usable
    article) become bare cards. The file is deleted once they're saved, so
    this function and TRIED can go after the first run on main."""
    tried = load(TRIED, {})
    for realm, q in queues.items():
        rows = [r for r in q if realms.taxon_key(binom(r["n"])) in tried][:max(0, CAPS[realm] - len(cards[realm]))]
        cards[realm] += [bare_card(r, tried[realms.taxon_key(binom(r["n"]))]) for r in rows]
        done = {id(r) for r in rows}
        queues[realm] = [r for r in q if id(r) not in done]
        if rows:
            print(f"  moved {len(rows)} from tried.json to bare {realm} cards", flush=True)


def refill(cat, cards, urls, budget, delay):
    """Look the longest-unchecked bare cards up again, and fill in any that
    have a usable article now. Returns False if Wikipedia says to slow down."""
    cutoff = time.strftime("%Y-%m-%d", time.localtime(time.time() - RECHECK_DAYS * 86400))
    due = sorted((c["chk"], realm, i) for realm in CAPS for i, c in enumerate(cards[realm])
                 if c.get("bare") and c["chk"] <= cutoff)
    for _, realm, i in due[:budget]:
        old = cards[realm][i]
        row = cat.rows[realm].get(realms.taxon_key(old["sci"])) or {"n": old["sci"], "c": ""}
        try:
            card, extra = card_for({**row, "sub": old["sub"]}, summary(old["sci"]))
        except RateLimited:
            print("  rate limited by Wikipedia, stopping", flush=True)
            return False
        except Exception as e:
            print(f"  failed {old['sci']}: {e}", flush=True)  # chk stays, so it's next in line
            time.sleep(delay)
            continue
        if card:
            # A "verified" mark isn't kept: nobody has read the new text.
            cards[realm][i] = {**card, "auto": old["auto"]}
            if extra:
                urls[old["sci"]] = extra
            print(f"  * filled in {realm}: {card['n']} ({old['sci']})", flush=True)
        else:
            old["chk"] = time.strftime("%Y-%m-%d")
            print(f"  still bare {old['sci']}: {extra}", flush=True)
        time.sleep(delay)
    return True


def grow(cards, queues, urls, target, delay):
    """Add target new cards, taking the tabs in turn. Returns how many cards
    were added, how many of them are bare, the lookups used and why it stopped."""
    added = bare = looked = fails = i = 0
    while added < target:
        order = [r for r in CAPS if queues[r] and len(cards[r]) < CAPS[r]]
        if not order:
            return added, bare, looked, "no candidates left (tabs at cap or lists used up)"
        if looked >= target * LOOKUPS_PER_CARD:
            return added, bare, looked, "lookup budget spent"
        if fails >= MAX_FAILS:
            return added, bare, looked, f"{fails} lookups failed in a row"
        realm = order[i % len(order)]
        row = queues[realm].pop(0)
        i += 1
        sci = binom(row["n"])
        looked += 1
        try:
            card, extra = card_for(row, summary(sci))
        except RateLimited:
            return added, bare, looked, "rate limited by Wikipedia"
        except Exception as e:
            print(f"  failed {sci}: {e}", flush=True)
            fails += 1
            time.sleep(delay)
            continue
        fails = 0
        if card:
            if extra:
                urls[sci] = extra
            print(f"  + {realm}: {card['n']} ({sci}){'' if extra else ', no free photo'}", flush=True)
        else:
            card = bare_card(row)
            bare += 1
            print(f"  + {realm}: {card['n']} ({sci}), bare: {extra}", flush=True)
        cards[realm].append(card)
        added += 1
        time.sleep(delay)
    return added, bare, looked, "target reached"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max", type=int, default=20, help="cards to add this run")
    ap.add_argument("--refill", type=int, default=5, help="old bare cards to look up again, on top of --max")
    ap.add_argument("--delay", type=float, default=1.5, help="seconds between requests")
    a = ap.parse_args()
    os.makedirs(GROWN, exist_ok=True)
    store = load(URLS, {"urls": {}})
    cards, have = {}, set()
    for realm in CAPS:
        cards[realm] = load(os.path.join(GROWN, realm + ".json"), [])
        hobby = load(os.path.join(realms.HOBBY, realm + ".json"), [])
        have |= {realms.taxon_key(r["sci"]) for r in cards[realm] + hobby}
        have |= {realms.taxon_key(x) for r in hobby for x in r.get("also", [])}
    # species already in the WA pet keeper's licence guide (src/data.js)
    have |= {realms.taxon_key(json.loads(l.strip().rstrip(","))[1])
             for l in open(DATA_JS, encoding="utf-8") if l.strip().startswith('["')}
    cat = realms.Catalogue()
    realms.add_wa(cat)
    realms.add_states(cat)
    queues = candidates(cat, have)
    if os.path.exists(TRIED):
        migrate_tried(cards, queues)
    print("candidates left: " + ", ".join(f"{r} {min(len(q), max(0, CAPS[r] - len(cards[r])))}"
                                          for r, q in queues.items()), flush=True)

    added, bare, looked, why = 0, 0, 0, "rate limited by Wikipedia"
    if refill(cat, cards, store["urls"], a.refill, a.delay):
        added, bare, looked, why = grow(cards, queues, store["urls"], a.max, a.delay)

    for realm in CAPS:
        if cards[realm]:
            save_cards(os.path.join(GROWN, realm + ".json"), sorted(cards[realm], key=lambda c: c["sci"]))
    with open(URLS, "w", encoding="utf-8", newline="\n") as f:
        json.dump(store, f, indent=1, ensure_ascii=False)
        f.write("\n")
    if os.path.exists(TRIED):
        os.remove(TRIED)
    print(f"added {added} of {a.max} ({bare} bare) in {looked} lookups; stopped: {why}; grown cards: "
          + ", ".join(f"{r} {len(c)}" for r, c in cards.items()))


if __name__ == "__main__":
    sys.exit(main())
