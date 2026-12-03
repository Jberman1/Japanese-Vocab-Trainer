"""Attach JLPT levels from jlpt_words.csv to the full dictionary (jmdict_merged.csv).

Run with: python3 build_wordlist.py

- Cleans up the JLPT list: removes usage notes like "(かん)" or "(みずを～)",
  removes "～", and splits alternatives like "やはり; やっぱり".
- Matches each JLPT word to its dictionary entry and uses the JLPT spelling
  (so あそこ instead of 彼処, それから instead of 其れから).
- If a word is in more than one level, the easiest level wins.
- JLPT words missing from the dictionary are added at the end.
- Run it once on an untagged dictionary file. Running it again on its own output
  works but can shift a handful of words, because spellings were already changed.
"""
import csv
import re
from collections import defaultdict

DICT_FILE = "jmdict_merged.csv"
JLPT_FILE = "jlpt_words.csv"
LEVEL_ORDER = ["N5", "N4", "N3", "N2", "N1"]  # Easiest first
FIELDS = ["Original", "Furigana", "English", "JLPT Level", "PartOfSpeech", "Example"]

STOPWORDS = {"to", "a", "an", "the", "be", "of", "or", "and", "in", "on", "one", "s",
             "something", "someone", "etc", "e", "g", "esp", "as", "for", "with", "by",
             "at", "up", "out", "is", "it", "do"}


def clean_form(text):
    """Remove notes in brackets and tildes, then split alternatives."""
    text = re.sub(r"[（(][^)）]*[)）]", " ", text)
    text = re.sub(r"[～〜~]", "", text)
    parts = re.split(r"[;；、,，]", text)
    return [p.strip() for p in parts if p.strip()]


def has_kanji(text):
    return any(0x4E00 <= ord(ch) <= 0x9FFF or 0x3400 <= ord(ch) <= 0x4DBF for ch in text)


def english_words(text):
    words = re.findall(r"[a-z]+", text.lower())
    return {w for w in words if w not in STOPWORDS}


def main():
    with open(DICT_FILE, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    with open(JLPT_FILE, newline="", encoding="utf-8") as f:
        jlpt = list(csv.DictReader(f))

    for row in rows:
        row["JLPT Level"] = ""

    by_pair = defaultdict(list)
    by_original = defaultdict(list)
    by_reading = defaultdict(list)
    for idx, row in enumerate(rows):
        by_pair[(row["Original"], row["Furigana"])].append(idx)
        by_original[row["Original"]].append(idx)
        by_reading[row["Furigana"]].append(idx)

    claimed = set()
    added = []
    matched_count = 0
    seen_words = set()

    def find_match(original, reading, jlpt_english):
        """Return the best unclaimed dictionary row for this word, or None."""
        target = english_words(jlpt_english)
        target_first = english_words(re.split(r"[;,]", jlpt_english)[0])

        def score(idx):
            # Shared meaning words, plus a bonus if the first meanings agree (breaks ties)
            english = rows[idx]["English"]
            shared = len(target & english_words(english))
            first_bonus = 1 if target_first & english_words(re.split(r"[;,]", english)[0]) else 0
            return shared + first_bonus if shared else 0

        tiers = [
            by_pair.get((original, reading), []),   # Same spelling and reading
            by_original.get(original, []),           # Same spelling
            by_reading.get(reading, []),             # Same reading (homophones)
        ]
        # Kanji words: trust the spelling first (tier order wins).
        # Kana-only words: every tier is really "same reading", so the best meaning wins.
        kana_only = original == reading
        best = None  # (score, tier rank, idx)
        fallback = None
        for tier_num, candidates in enumerate(tiers):
            for c in candidates:
                if c in claimed:
                    continue
                s = score(c)
                # No meaning overlap: only use a same-spelling match if nothing better turns up.
                # A same-reading match with no overlap is never used (too many homophones).
                if s == 0:
                    if tier_num < 2 and fallback is None:
                        fallback = c
                    continue
                rank = (s, -tier_num) if kana_only else (-tier_num, s)
                if best is None or rank > best[0]:
                    best = (rank, c)
        return best[1] if best else fallback

    jlpt.sort(key=lambda r: LEVEL_ORDER.index(r["JLPT Level"]) if r["JLPT Level"] in LEVEL_ORDER else 99)

    for entry in jlpt:
        level = entry["JLPT Level"]
        if level not in LEVEL_ORDER:
            continue
        originals = clean_form(entry["Original"])
        readings = clean_form(entry["Furigana"]) or originals
        # Fix rows where the spelling and reading were entered the wrong way round
        if any(has_kanji(r) for r in readings) and not any(has_kanji(o) for o in originals):
            originals, readings = readings, originals
        # "食事 / しょくじする": the list adds する to suru-verb nouns; drop it from the reading
        if originals and has_kanji(originals[0][-1]):
            readings = [r[:-2] if r.endswith("する") and len(r) > 2 else r for r in readings]
        if not originals:
            continue

        # Pair each spelling with its reading when the counts line up
        if len(originals) == len(readings):
            forms = list(zip(originals, readings))
        else:
            forms = [(o, r) for o in originals for r in readings]

        primary = None
        for original, reading in forms:
            if (original, reading) in seen_words:
                continue  # Already tagged at an easier level
            idx = find_match(original, reading, entry["English"])
            if idx is None:
                continue
            claimed.add(idx)
            seen_words.add((original, reading))
            rows[idx]["Original"] = original
            rows[idx]["Furigana"] = reading
            rows[idx]["JLPT Level"] = level
            primary = primary or (original, reading)

        if primary:
            matched_count += 1
            # "いい; よい": if only one spelling is in the dictionary, add the other
            # as its own row with the same meaning (only when spellings and readings pair up)
            if len(originals) == len(readings):
                source = next(r for r in rows if (r["Original"], r["Furigana"]) == primary)
                for original, reading in forms:
                    if (original, reading) in seen_words:
                        continue
                    seen_words.add((original, reading))
                    added.append(dict(source, Original=original, Furigana=reading, **{"JLPT Level": level}))
            continue

        original, reading = forms[0]
        if (original, reading) in seen_words:
            continue
        seen_words.add((original, reading))
        added.append({
            "Original": original,
            "Furigana": reading,
            "English": entry["English"].strip(),
            "JLPT Level": level,
            "PartOfSpeech": "",
            "Example": "",
        })

    with open(DICT_FILE, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows + added)

    counts = defaultdict(int)
    for row in rows + added:
        if row["JLPT Level"]:
            counts[row["JLPT Level"]] += 1
    print(f"Matched {matched_count} JLPT words to the dictionary, added {len(added)} missing ones.")
    print("Tagged words per level:", {lvl: counts[lvl] for lvl in LEVEL_ORDER})


if __name__ == "__main__":
    main()
