"""Dictionary search, ranked roughly the way Jisho does it.

- English searches match whole words ("eat" finds "to eat", not "seat").
- Japanese searches go: exact match, then words starting with it, then
  (for kanji) words containing it.
- Romaji is converted to kana ("taberu" finds 食べる).
- Conjugated verbs and adjectives are traced back to their dictionary
  form (食べた, 食べました -> 食べる; 高かった -> 高い).
- Common words come first, using the JLPT level as the measure of "common".
"""
import re

LEVEL_RANK = {"N5": 0, "N4": 1, "N3": 2, "N2": 3, "N1": 4}
UNTAGGED_RANK = 5

# Match tiers: lower is better
EXACT, STARTS_WITH, CONTAINS = 0, 1, 2

MAX_RELATED_KANJI = 3
RELATED_PER_KANJI = 8


# ---------- character helpers ----------

def is_kanji(ch):
    code = ord(ch)
    return (0x4E00 <= code <= 0x9FFF or 0x3400 <= code <= 0x4DBF
            or 0x20000 <= code <= 0x2CEAF or 0xF900 <= code <= 0xFAFF)


def is_japanese(text):
    return any(0x3040 <= ord(ch) <= 0x30FF or is_kanji(ch) for ch in text)


def to_hiragana(text):
    """Turn katakana into hiragana so カタカナ and かたかな compare equal."""
    return "".join(chr(ord(ch) - 0x60) if 0x30A1 <= ord(ch) <= 0x30F6 else ch for ch in text)


def ruby_segments(surface, reading):
    """Split a word into (text, reading) pieces so furigana sits over each kanji only.

    ruby_segments("食べています", "たべています") -> [("食", "た"), ("べています", None)]
    Kana pieces get None. If the reading can't be lined up, the whole word gets it.
    """
    if not surface:
        return []
    if not reading or not any(is_kanji(ch) for ch in surface):
        return [(surface, None)]
    # Group into runs of kanji / not-kanji
    runs = []
    for ch in surface:
        kanji = is_kanji(ch) or ch in "々ヶ"
        if runs and runs[-1][1] == kanji:
            runs[-1][0] += ch
        else:
            runs.append([ch, kanji])
    pattern = "".join("(.+?)" if kanji else "(" + re.escape(to_hiragana(text)) + ")" for text, kanji in runs)
    match = re.fullmatch(pattern, to_hiragana(reading))
    if not match:
        return [(surface, reading)]
    return [(text, match.group(i + 1) if kanji else None) for i, (text, kanji) in enumerate(runs)]


# ---------- romaji -> kana ----------

ROMAJI = {
    "kya": "きゃ", "kyu": "きゅ", "kyo": "きょ", "gya": "ぎゃ", "gyu": "ぎゅ", "gyo": "ぎょ",
    "sha": "しゃ", "shu": "しゅ", "sho": "しょ", "sya": "しゃ", "syu": "しゅ", "syo": "しょ",
    "ja": "じゃ", "ju": "じゅ", "jo": "じょ", "jya": "じゃ", "jyu": "じゅ", "jyo": "じょ",
    "cha": "ちゃ", "chu": "ちゅ", "cho": "ちょ", "tya": "ちゃ", "tyu": "ちゅ", "tyo": "ちょ",
    "nya": "にゃ", "nyu": "にゅ", "nyo": "にょ", "hya": "ひゃ", "hyu": "ひゅ", "hyo": "ひょ",
    "bya": "びゃ", "byu": "びゅ", "byo": "びょ", "pya": "ぴゃ", "pyu": "ぴゅ", "pyo": "ぴょ",
    "mya": "みゃ", "myu": "みゅ", "myo": "みょ", "rya": "りゃ", "ryu": "りゅ", "ryo": "りょ",
    "shi": "し", "chi": "ち", "tsu": "つ",
    "ka": "か", "ki": "き", "ku": "く", "ke": "け", "ko": "こ",
    "ga": "が", "gi": "ぎ", "gu": "ぐ", "ge": "げ", "go": "ご",
    "sa": "さ", "si": "し", "su": "す", "se": "せ", "so": "そ",
    "za": "ざ", "ji": "じ", "zi": "じ", "zu": "ず", "ze": "ぜ", "zo": "ぞ",
    "ta": "た", "ti": "ち", "tu": "つ", "te": "て", "to": "と",
    "da": "だ", "di": "ぢ", "du": "づ", "de": "で", "do": "ど",
    "na": "な", "ni": "に", "nu": "ぬ", "ne": "ね", "no": "の",
    "ha": "は", "hi": "ひ", "fu": "ふ", "hu": "ふ", "he": "へ", "ho": "ほ",
    "ba": "ば", "bi": "び", "bu": "ぶ", "be": "べ", "bo": "ぼ",
    "pa": "ぱ", "pi": "ぴ", "pu": "ぷ", "pe": "ぺ", "po": "ぽ",
    "ma": "ま", "mi": "み", "mu": "む", "me": "め", "mo": "も",
    "ya": "や", "yu": "ゆ", "yo": "よ",
    "ra": "ら", "ri": "り", "ru": "る", "re": "れ", "ro": "ろ",
    "wa": "わ", "wo": "を",
    "a": "あ", "i": "い", "u": "う", "e": "え", "o": "お",
    "-": "ー",
}


def romaji_to_kana(text):
    """Convert romaji to hiragana. Returns None if it isn't valid romaji."""
    text = text.lower().replace(" ", "")
    if not text or not re.fullmatch(r"[a-z'\-]+", text):
        return None
    out = []
    i = 0
    while i < len(text):
        # Double consonant -> small つ (kitte -> きって)
        if i + 1 < len(text) and text[i] == text[i + 1] and text[i] not in "aeioun":
            out.append("っ")
            i += 1
            continue
        # ん: "nn", "n'", or n not followed by a vowel/y
        if text[i] == "n":
            nxt = text[i + 1] if i + 1 < len(text) else ""
            if nxt in ("n", "'"):
                out.append("ん")
                i += 2
                continue
            if nxt == "" or nxt not in "aeiouy":
                out.append("ん")
                i += 1
                continue
        for size in (3, 2, 1):
            chunk = text[i:i + size]
            if chunk in ROMAJI:
                out.append(ROMAJI[chunk])
                i += size
                break
        else:
            return None
    return "".join(out)


# ---------- conjugation -> dictionary form ----------

# Godan verbs change their last kana by "row": 書く -> 書き(ます) / 書か(ない) / 書け(る) / 書こ(う)
I_ROW = {"き": "く", "ぎ": "ぐ", "し": "す", "ち": "つ", "に": "ぬ", "び": "ぶ", "み": "む", "り": "る", "い": "う"}
A_ROW = {"か": "く", "が": "ぐ", "さ": "す", "た": "つ", "な": "ぬ", "ば": "ぶ", "ま": "む", "ら": "る", "わ": "う"}
E_ROW = {"け": "く", "げ": "ぐ", "せ": "す", "て": "つ", "ね": "ぬ", "べ": "ぶ", "め": "む", "れ": "る", "え": "う"}
O_ROW = {"こ": "く", "ご": "ぐ", "そ": "す", "と": "つ", "の": "ぬ", "ぼ": "ぶ", "も": "む", "ろ": "る", "お": "う"}

# Te-form stems: 待って -> 待つ / 待う / 待る (the dictionary decides which exists)
TE_FORMS = {"って": ["う", "つ", "る", "く"], "んで": ["む", "ぶ", "ぬ"], "いて": ["く"], "いで": ["ぐ"],
            "して": ["す", "する"], "きて": ["くる"], "て": ["る"]}
AFTER_TE = ["", "いる", "います", "いた", "いました", "いない", "いません", "る", "ます",
            "ください", "しまう", "しまった", "しまいました", "みる", "みます", "おく", "ある", "も"]
AFTER_STEM = ["ます", "ました", "ません", "ませんでした", "ましょう", "たい", "たかった", "たくない", "ながら", "なさい"]
AFTER_NEGATIVE = ["ない", "なかった", "なくて", "ないで", "ず", "れる", "れた", "れます", "せる", "せた", "せます"]
AFTER_POTENTIAL = ["る", "ます", "ません", "ました", "ない", "なかった", "ば"]


def _build_rules():
    """List of (ending, replacement, "verb" or "adj")."""
    rules = []
    for te, endings in TE_FORMS.items():
        past = te[:-1] + ("だ" if te.endswith("で") else "た")  # 待って -> 待った, 読んで -> 読んだ
        for base in endings:
            for after in AFTER_TE:
                rules.append((te + after, base, "verb"))
            rules.append((past, base, "verb"))
            rules.append((past + "ら", base, "verb"))  # 行ったら
    for after in AFTER_STEM:
        rules.append((after, "る", "verb"))  # Ichidan: 食べ + ます
        for stem, base in I_ROW.items():
            rules.append((stem + after, base, "verb"))
        rules.append(("し" + after, "する", "verb"))
        rules.append(("き" + after, "くる", "verb"))
    for after in AFTER_NEGATIVE:
        rules.append((after, "る", "verb"))
        for stem, base in A_ROW.items():
            rules.append((stem + after, base, "verb"))
        rules.append(("し" + after, "する", "verb"))
        rules.append(("こ" + after, "くる", "verb"))
    rules += [("られる", "る", "verb"), ("させる", "る", "verb"), ("れば", "る", "verb"), ("よう", "る", "verb")]
    for after in AFTER_POTENTIAL:
        for stem, base in E_ROW.items():
            rules.append((stem + after, base, "verb"))  # 話せる / 話せます -> 話す
    for stem, base in O_ROW.items():
        rules.append((stem + "う", base, "verb"))  # 行こう -> 行く
    # い-adjectives
    rules += [("くなかった", "い", "adj"), ("かった", "い", "adj"), ("くない", "い", "adj"),
              ("くて", "い", "adj"), ("ければ", "い", "adj"), ("く", "い", "adj"), ("さ", "い", "adj")]
    # Longer endings first, no duplicates
    return sorted(set(rules), key=lambda rule: (-len(rule[0]), rule))


DEINFLECT_RULES = _build_rules()


def dictionary_forms(word):
    """Possible dictionary forms of a conjugated word, most specific first."""
    forms = []
    for ending, replacement, kind in DEINFLECT_RULES:
        if word.endswith(ending):
            form = word[:-len(ending)] + replacement
            # The whole word can be an ending (しました -> する), but skip one-kana results
            if len(form) >= 2 and form != word and (form, kind) not in forms:
                forms.append((form, kind))
    return forms


# ---------- display helpers ----------

POS_LABELS = [
    ("Ichidan verb", "ichidan verb"), ("Godan verb", "godan verb"), ("suru verb", "suru verb"),
    ("takes the aux. verb suru", "suru verb"), ("Kuru verb", "kuru verb"),
    ("yoi/ii class", "い-adjective"), ("adjective (keiyoushi)", "い-adjective"),
    ("keiyodoshi", "な-adjective"), ("adverb", "adverb"), ("noun (common)", "noun"),
    ("pronoun", "pronoun"), ("counter", "counter"),
    ("conjunction", "conjunction"), ("interjection", "interjection"), ("expressions", "expression"),
    ("pre-noun adjectival", "pre-noun"), ("prefix", "prefix"), ("suffix", "suffix"), ("numeric", "number"),
]


def short_pos(pos_text):
    """Turn JMdict's long part-of-speech list into a few short labels."""
    found = {}  # label -> where it first appears, so labels keep the dictionary's order
    for needle, label in POS_LABELS:
        at = pos_text.find(needle)
        if at != -1 and (label not in found or at < found[label]):
            found[label] = at
    # Match "particle" exactly, so "takes the particle 'no'" doesn't count
    items = pos_text.split(", ")
    if "particle" in items:
        found.setdefault("particle", pos_text.find("particle"))
    labels = sorted(found, key=found.get)
    return ", ".join(labels[:2])


def split_glosses(english):
    """Split 'to go (well, badly, etc.), to proceed' on commas outside brackets."""
    parts, depth, current = [], 0, ""
    for ch in english:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        if ch in ",;" and depth == 0:
            if current.strip():
                parts.append(current.strip())
            current = ""
        else:
            current += ch
    if current.strip():
        parts.append(current.strip())
    return parts


def strip_brackets(text):
    """Remove bracketed notes, including nested ones: 'dog (Canis (lupus) familiaris)' -> 'dog'."""
    previous = None
    while previous != text:
        previous = text
        text = re.sub(r"\s*\([^()]*\)", "", text)
    return text.strip()


def short_english(english, max_meanings=4):
    glosses = split_glosses(english)
    text = ", ".join(glosses[:max_meanings])
    return text + ", …" if len(glosses) > max_meanings else text


def kana_tail(text):
    """Kana after the last kanji: 曲がる -> がる."""
    for i in range(len(text) - 1, -1, -1):
        if is_kanji(text[i]):
            return text[i + 1:]
    return text


def loose_key(text):
    """Spelling up to the last kanji plus the final kana, so 曲がる and 曲る share a key.
    Only kana after the last kanji can differ; anything before it must match exactly."""
    last = max((i for i, ch in enumerate(text) if is_kanji(ch)), default=None)
    if last is None:
        return None
    return to_hiragana(text[:last + 1]) + to_hiragana(text[last + 1:])[-1:]


# ---------- English word forms ----------

IRREGULAR_ENGLISH = {
    "ate": "eat", "eaten": "eat", "went": "go", "gone": "go", "goes": "go", "saw": "see", "seen": "see",
    "did": "do", "done": "do", "does": "do", "had": "have", "has": "have", "was": "be", "were": "be",
    "been": "be", "is": "be", "are": "be", "am": "be", "came": "come", "made": "make", "took": "take",
    "taken": "take", "gave": "give", "given": "give", "got": "get", "gotten": "get", "bought": "buy",
    "brought": "bring", "thought": "think", "taught": "teach", "caught": "catch", "fought": "fight",
    "spoke": "speak", "spoken": "speak", "wrote": "write", "written": "write", "read": "read",
    "ran": "run", "drank": "drink", "drunk": "drink", "swam": "swim", "sang": "sing", "sung": "sing",
    "began": "begin", "begun": "begin", "knew": "know", "known": "know", "grew": "grow", "flew": "fly",
    "drew": "draw", "threw": "throw", "wore": "wear", "worn": "wear", "broke": "break", "broken": "break",
    "chose": "choose", "chosen": "choose", "forgot": "forget", "forgotten": "forget", "rode": "ride",
    "drove": "drive", "driven": "drive", "woke": "wake", "fell": "fall", "fallen": "fall", "felt": "feel",
    "left": "leave", "lost": "lose", "met": "meet", "paid": "pay", "said": "say", "sold": "sell",
    "sent": "send", "slept": "sleep", "spent": "spend", "stood": "stand", "told": "tell", "understood": "understand",
    "won": "win", "found": "find", "heard": "hear", "held": "hold", "kept": "keep", "led": "lead",
    "meant": "mean", "sat": "sit", "built": "build", "children": "child", "people": "person",
    "men": "man", "women": "woman", "feet": "foot", "teeth": "tooth", "mice": "mouse",
    "better": "good", "best": "good", "worse": "bad", "worst": "bad",
}


def english_base_forms(word):
    """Possible plain forms of an English word: ate -> eat, studied -> study, running -> run."""
    word = word.lower().strip()
    if " " in word or len(word) < 3:
        return []
    forms = []
    if word in IRREGULAR_ENGLISH:
        forms.append(IRREGULAR_ENGLISH[word])
    for ending, replacements in (("ies", ["y"]), ("ied", ["y"]), ("ing", ["", "e"]), ("ed", ["", "e"]),
                                 ("es", [""]), ("s", [""]), ("er", ["", "e"]), ("est", ["", "e"])):
        if word.endswith(ending) and len(word) - len(ending) >= 2:
            stem = word[:-len(ending)]
            for r in replacements:
                forms.append(stem + r)
            # running -> run, stopped -> stop, bigger -> big
            if ending in ("ing", "ed", "er", "est") and len(stem) >= 3 and stem[-1] == stem[-2]:
                forms.append(stem[:-1])
    return [f for f in dict.fromkeys(forms) if f != word]


# ---------- the index ----------

class SearchIndex:
    def __init__(self, words_by_level):
        self.items = []
        for level, groups in words_by_level.items():
            for script_type in ("kanji", "kana"):
                for entry in groups[script_type]:
                    if not entry.get("english"):
                        continue
                    english = entry["english"].lower()
                    self.items.append({
                        "entry": entry,
                        "level": level,
                        "rank": LEVEL_RANK.get(level, UNTAGGED_RANK),
                        "original": entry["original"],
                        "reading": to_hiragana(entry.get("furigana", "")),
                        "original_h": to_hiragana(entry["original"]),
                        "english": english,
                        "glosses": [g.lower() for g in split_glosses(entry["english"])],
                        # Same meanings without bracketed notes: "water (esp. fresh water)" -> "water"
                        "plain_glosses": [strip_brackets(g.lower()) for g in split_glosses(entry["english"])],
                        "pos": entry.get("pos", ""),
                    })
        self.by_original = {}
        self.by_reading = {}
        self.by_loose = {}
        for it in self.items:
            self.by_original.setdefault(it["original_h"], []).append(it)
            if it["reading"]:
                self.by_reading.setdefault(it["reading"], []).append(it)
            key = loose_key(it["original"])
            if key:
                self.by_loose.setdefault(key, []).append(it)

    def lookup(self, form, kind=None):
        """Dictionary entries spelled or read exactly as `form`.
        kind="verb"/"adj" keeps only verbs/adjectives (entries with no type info pass).
        Falls back to other spellings of the same word (曲がる finds 曲る)."""
        h = to_hiragana(form)
        found = list(self.by_original.get(h, []))
        if not any(is_kanji(ch) for ch in form):
            found += [it for it in self.by_reading.get(h, []) if it not in found]
        if not found and loose_key(form):
            tail = to_hiragana(kana_tail(form))
            # The dictionary spelling may leave kana out (曲る for 曲がる), never add extra ones
            found = [it for it in self.by_loose.get(loose_key(form), [])
                     if it["reading"].endswith(tail) and tail.endswith(to_hiragana(kana_tail(it["original"])))]
        if kind == "verb":
            # "adverb" contains "verb", so look for "verb" not preceded by "ad"
            verbs = [it for it in found if not it["pos"] or re.search(r"(?<!ad)verb", it["pos"])]
            # 勉強する: the dictionary lists 勉強 as a noun that takes する
            if not verbs and form.endswith("する") and len(form) > 2:
                verbs = [it for it in self.lookup(form[:-2]) if "suru" in it["pos"]]
            found = verbs
        elif kind == "adj":
            found = [it for it in found if not it["pos"] or "adjective (keiyoushi)" in it["pos"]]
        return found

    def _filtered(self, level_filter):
        if level_filter:
            return [it for it in self.items if it["level"] == level_filter]
        return self.items

    # --- Japanese ---
    def _search_japanese(self, query, items):
        """Return {id(item): (tier, item)} for a kana/kanji query."""
        q = to_hiragana(query)
        has_kanji = any(is_kanji(ch) for ch in query)
        found = {}
        for it in items:
            forms = (it["original_h"], it["reading"])
            if q in forms:
                tier = EXACT
            elif any(f.startswith(q) for f in forms):
                tier = STARTS_WITH
            elif has_kanji and q in it["original_h"]:
                tier = CONTAINS  # Words that use the same kanji
            else:
                continue
            found[id(it)] = (tier, 0, it)
        return found

    def _deinflect(self, query, items):
        """Find dictionary forms for a conjugated word, e.g. 食べた -> 食べる."""
        found = {}
        allowed = None if items is self.items else {id(it) for it in items}
        for form, kind in dictionary_forms(query):
            for it in self.lookup(form, kind):
                if allowed is not None and id(it) not in allowed:
                    continue
                found[id(it)] = (EXACT, 0, it)
                it_ids = found.setdefault("_deinflected", set())
                it_ids.add(id(it))
        deinflected = found.pop("_deinflected", set())
        return found, deinflected

    # --- English ---
    def _search_english(self, query, items):
        q = query.lower().strip()
        whole_word = re.compile(r"\b" + re.escape(q) + r"\b")
        word_start = re.compile(r"\b" + re.escape(q))
        found = {}
        for it in items:
            if q not in it["english"]:
                continue  # Fast check before the slower regex
            glosses = it["glosses"]
            exact_forms = (q, "to " + q, "a " + q, "the " + q)
            exact_at = next((i for i, g in enumerate(it["plain_glosses"]) if g in exact_forms), None)
            if exact_at is not None:
                tier, position = EXACT, exact_at
            elif whole_word.search(it["english"]):
                tier = STARTS_WITH
                position = next((i for i, g in enumerate(glosses) if whole_word.search(g)), 99)
            elif len(q) >= 3 and word_start.search(it["english"]):
                tier, position = CONTAINS, 99  # "eat" -> "eatery", but never "seat"
            else:
                continue
            found[id(it)] = (tier, position, it)
        return found

    # --- main entry point ---
    def search(self, query, level_filter=None):
        """Return (results, note). results is a list of items, best first."""
        query = query.strip()
        items = self._filtered(level_filter)
        deinflected = set()
        english_note = None

        if is_japanese(query):
            found = self._search_japanese(query, items)
            if not any(tier == EXACT for tier, _, _ in found.values()):
                for it in self.lookup(query):  # Other spelling, e.g. 曲がる -> 曲る
                    if items is self.items or it["level"] == level_filter:
                        found[id(it)] = (EXACT, 0, it)
            if not any(tier == EXACT for tier, _, _ in found.values()):
                extra, deinflected = self._deinflect(query, items)
                found.update(extra)
        else:
            found = self._search_english(query, items)
            # "ate" -> "eat", "cats" -> "cat": add exact matches for the plain form too
            for base in english_base_forms(query):
                base_found = self._search_english(base, items)
                exact = {k: v for k, v in base_found.items() if v[0] == EXACT}
                if exact:
                    for key, value in exact.items():
                        if key not in found or value[0] < found[key][0]:
                            found[key] = value
                    english_note = f"Also showing results for “{base}”"
                    break
            kana = romaji_to_kana(query)
            if kana and len(kana) >= 2:
                # Romaji: if the search is clearly English (it has exact English matches),
                # romaji matches go after them ("ate" shouldn't put あて first).
                # Otherwise ("ame", "kitte") the romaji matches are the main results.
                english_found = bool(found)
                english_exact = any(tier == EXACT for tier, _, _ in found.values())
                for key, value in self._search_japanese(kana, items).items():
                    if english_found and value[0] != EXACT:
                        continue  # Partial romaji matches only when English found nothing
                    if english_exact:
                        value = (CONTAINS, value[1], value[2])
                    if key not in found or value[0] < found[key][0]:
                        found[key] = value
                if not any(it["reading"] == kana for _, _, it in found.values()):
                    extra, deinflected = self._deinflect(kana, items)
                    found.update(extra)

        # Best tier first. Within a tier, words where the match is one of the first
        # three meanings come first, sorted by how common they are (JLPT level).
        def sort_key(value):
            tier, position, it = value
            common = it["rank"] if position <= 2 else it["rank"] + 6
            return (tier, common, position, len(it["original"]))

        results = [it for _, _, it in sorted(found.values(), key=sort_key)]
        note = english_note
        if deinflected:
            forms = list(dict.fromkeys(it["original"] for it in results if id(it) in deinflected))
            note = f"{query} looks like a form of {' / '.join(forms[:3])}"
        return results, note

    def related_by_kanji(self, query, exclude, level_filter=None):
        """For each kanji in the query, list common words that also use it."""
        kanji = list(dict.fromkeys(ch for ch in query if is_kanji(ch)))[:MAX_RELATED_KANJI]
        # A single-kanji search already lists every word containing it
        if len(kanji) == 1 and query.strip() == kanji[0]:
            return []
        exclude_ids = {id(it) for it in exclude}
        items = self._filtered(level_filter)
        sections = []
        for k in kanji:
            words = [it for it in items if k in it["original"] and id(it) not in exclude_ids]
            words.sort(key=lambda it: (it["rank"], len(it["original"])))
            if words:
                sections.append((k, words[:RELATED_PER_KANJI]))
        return sections
