"""Phrase mode: split phrases into words, store phrases, and build fill-in-the-blank questions.

Nothing in here uses input() or print(), so the terminal app (main.py) and the
web app (app.py) can both use it.

The word splitter uses this app's own dictionary instead of an outside library:
it tries every way to cut the phrase into known words, grammar words and
conjugated forms, and keeps the split that uses the longest, most common words.
"""
import json
import os
import random
import time

from conjugate import conjugate, find_form, word_class
from search import (SearchIndex, dictionary_forms, is_japanese, is_kanji, romaji_to_kana,
                    short_english, short_pos, to_hiragana)

STARTER_FILE = "starter_phrases.json"
MY_PHRASES_FILE = "my_phrases.json"
MAX_WORD_LENGTH = 12
DEFAULT_SCORE = 5  # Same default as the memory scores in main.py

# Small grammar words, with what they do. These win over dictionary words like 歯 for は.
GRAMMAR = {
    "は": "topic marker", "が": "subject marker", "を": "object marker", "に": "to / at / in",
    "で": "at / by / with", "と": "and / with", "も": "also / too", "の": "'s / of",
    "へ": "toward", "か": "question marker", "ね": "right? / isn't it?", "よ": "(emphasis)",
    "や": "and (among others)", "から": "from / because", "まで": "until / up to", "より": "than",
    "だけ": "only", "しか": "only (with a negative)", "など": "and so on", "けど": "but",
    "けれど": "but", "って": "(quoting) / you know", "な": "(emphasis)", "わ": "(soft emphasis)",
    "です": "is / am / are (polite)", "ですか": "is it? (polite question)", "でした": "was (polite)", "だ": "is (plain)",
    "だった": "was (plain)", "でしょう": "probably / right?", "じゃない": "is not",
    "ではありません": "is not (polite)", "じゃありません": "is not (polite)",
}
PUNCTUATION = set("。、！？!?,.・「」『』（）()… 　")


# ---------- word splitter ----------

def _word_token(surface, item, base=None):
    """A word token.

    surface:  how it's written in the phrase (遅れています)
    base:     dictionary form, spelled like the phrase (遅れる; 曲がる even if the dictionary says 曲る)
    key:      the dictionary entry's spelling, used for memory scores
    reading / surface_reading: readings of base / surface, for furigana
    cls, form: how to conjugate it (see conjugate.py)
    """
    entry = item["entry"]
    base = base or surface
    reading = entry.get("furigana", "") or entry["original"]
    if base.endswith("する") and not entry["original"].endswith("する"):
        reading += "する"  # 勉強 + する
    cls = word_class(base, item["pos"])
    form = ("plain", "") if surface == base else find_form(base, cls, surface)
    surface_reading = reading if surface == base else (conjugate(reading, cls, form) if form else None)
    return {
        "surface": surface,
        "base": base,
        "key": entry["original"],
        "reading": reading,
        "surface_reading": surface_reading,
        "meaning": short_english(entry["english"], 3),
        "level": item["level"],
        "pos": short_pos(item["pos"]),
        "cls": cls,
        "form": form,
        "kind": "word",
    }


def _best_item(items, piece=None):
    """Pick the most common entry (JLPT words first, exact spelling first)."""
    return min(items, key=lambda it: (it["original"] != piece, it["rank"], len(it["original"])))


def _weight(item, piece):
    """How much to trust a dictionary match when splitting."""
    if item["level"]:
        weight = 1.0
    elif any(is_kanji(ch) for ch in piece) or all(0x30A0 <= ord(ch) <= 0x30FF for ch in piece):
        weight = 0.8  # Kanji or katakana loanwords (レシート) are rarely mistaken for grammar
    else:
        weight = 0.3  # Rare kana-only words (like スカ) shouldn't beat grammar
    if not item["level"] and "expressions" in item["pos"]:
        weight *= 0.5  # Prefer 道 + に + 迷いました over one long set phrase
    return weight


def _size(piece):
    """Kanji carry more meaning than kana, so they count double."""
    return len(piece) + sum(1 for ch in piece if is_kanji(ch))


class Tokenizer:
    def __init__(self, index: SearchIndex):
        self.index = index
        self._cache = {}

    def _options(self, piece):
        """All ways to read `piece` as one token: list of (score, token)."""
        options = []
        size = _size(piece)
        if piece in GRAMMAR:
            options.append((size * size * 1.1, {"surface": piece, "base": piece, "reading": piece,
                                                "surface_reading": piece, "meaning": GRAMMAR[piece],
                                                "level": "", "pos": "grammar", "kind": "grammar"}))
        all_kana = not any(is_kanji(ch) for ch in piece)
        # Single kana are almost always grammar, not words like 木 (き) or 死 (し)
        if not (all_kana and size == 1):
            items = self.index.lookup(piece)
            if items:
                item = _best_item(items, piece)
                options.append((size * size * _weight(item, piece), _word_token(piece, item)))
        if len(piece) >= 2:
            # Conjugated forms: of all possible dictionary forms, keep the most common word
            matches = [(form, it) for form, kind in dictionary_forms(piece) for it in self.index.lookup(form, kind)]
            if matches:
                form, item = min(matches, key=lambda m: (m[1]["rank"], m[1]["original"] != m[0], len(m[0])))
                # Slightly lower than a plain word, so 待って + ください beats one long token
                score = size * size * 0.8 * _weight(item, piece)
                # Use the dictionary form spelled like the phrase (曲がって -> 曲がる, not 曲る)
                options.append((score, _word_token(piece, item, form)))
        return options

    def split(self, text):
        """Split a phrase into tokens (words, grammar words, punctuation)."""
        if text in self._cache:
            return self._cache[text]
        n = len(text)
        # best[i] = (score, tokens) for text[:i]
        best = [None] * (n + 1)
        best[0] = (0.0, [])
        for i in range(n):
            if best[i] is None:
                continue
            score_so_far, tokens_so_far = best[i]
            ch = text[i]
            if ch in PUNCTUATION:
                candidates = [(i + 1, 0.0, {"surface": ch, "kind": "punct"})]
            else:
                candidates = [(i + 1, -4.0, {"surface": ch, "kind": "unknown"})]  # Fallback
                for j in range(i + 1, min(n, i + MAX_WORD_LENGTH) + 1):
                    piece = text[i:j]
                    if any(c in PUNCTUATION for c in piece):
                        break
                    for score, token in self._options(piece):
                        candidates.append((j, score, token))
            for j, score, token in candidates:
                total = score_so_far + score
                if best[j] is None or total > best[j][0]:
                    best[j] = (total, tokens_so_far + [token])
        tokens = _merge_unknown(best[n][1])
        self._cache[text] = tokens
        return tokens


def _merge_unknown(tokens):
    """Join runs of unknown characters into one token."""
    merged = []
    for token in tokens:
        if token["kind"] == "unknown" and merged and merged[-1]["kind"] == "unknown":
            merged[-1]["surface"] += token["surface"]
        else:
            merged.append(dict(token))
    return merged


# ---------- phrase storage ----------

def _load_json_list(filename):
    if not os.path.exists(filename):
        return []
    try:
        with open(filename, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except (json.JSONDecodeError, ValueError):
        return []


class PhraseBook:
    def __init__(self, index: SearchIndex):
        self.tokenizer = Tokenizer(index)
        self.reload()

    def reload(self):
        starter = _load_json_list(STARTER_FILE)
        for i, phrase in enumerate(starter):
            phrase.setdefault("id", f"starter-{i + 1}")
            phrase["mine"] = False
        mine = _load_json_list(MY_PHRASES_FILE)
        for phrase in mine:
            phrase["mine"] = True
        self.phrases = mine + starter

    def _save_mine(self):
        mine = [{k: v for k, v in p.items() if k != "mine"} for p in self.phrases if p["mine"]]
        with open(MY_PHRASES_FILE, "w", encoding="utf-8") as f:
            json.dump(mine, f, ensure_ascii=False, indent=2)

    def get(self, phrase_id):
        return next((p for p in self.phrases if p["id"] == phrase_id), None)

    def categories(self):
        return list(dict.fromkeys(p.get("category", "Mine") for p in self.phrases))

    def add(self, japanese, english="", category="Mine"):
        """Add one of your own phrases. Romaji is turned into kana. Returns the phrase or None."""
        japanese = japanese.strip()
        if japanese and not is_japanese(japanese):
            japanese = romaji_to_kana(japanese) or ""
        if not japanese:
            return None
        phrase = {
            "id": f"mine-{int(time.time() * 1000)}",
            "japanese": japanese,
            "english": english.strip(),
            "category": category or "Mine",
            "added": time.strftime("%Y-%m-%d"),
            "mine": True,
        }
        self.phrases.insert(0, phrase)
        self._save_mine()
        return phrase

    def delete(self, phrase_id):
        """Delete one of your own phrases (starter phrases can't be deleted)."""
        phrase = self.get(phrase_id)
        if not phrase or not phrase["mine"]:
            return False
        self.phrases.remove(phrase)
        self._save_mine()
        return True

    def tokens(self, phrase):
        return self.tokenizer.split(phrase["japanese"])

    def words(self, phrase):
        """Only the real words (no grammar or punctuation)."""
        return [t for t in self.tokens(phrase) if t["kind"] == "word"]

    # ---------- fill in the blank ----------

    def weakest_score(self, phrase, scores):
        words = self.words(phrase)
        if not words:
            return None
        return min(scores.get(w["key"], DEFAULT_SCORE) for w in words)

    def pick_practice_phrase(self, scores, category=None, mine_only=False):
        """Pick a phrase, favouring ones that contain your weakest words."""
        pool = [p for p in self.phrases
                if (not category or p.get("category") == category) and (not mine_only or p["mine"])]
        pool = [p for p in pool if self.words(p)]
        if not pool:
            return None
        weights = [11 - self.weakest_score(p, scores) for p in pool]  # Score 0 -> weight 11
        return random.choices(pool, weights=[max(1, w) for w in weights])[0]

    def make_blank_question(self, phrase, scores, words_by_level):
        """Blank out the phrase's weakest word and build 4 options in the same form.

        If the answer is 遅れています, the wrong answers are other words conjugated
        the same way (食べています, 帰っています...). Wrong answers come from the
        answer's JLPT level when possible.
        """
        tokens = self.tokens(phrase)
        word_positions = [i for i, t in enumerate(tokens) if t["kind"] == "word"]
        if not word_positions:
            return None
        lowest = min(scores.get(tokens[i]["key"], DEFAULT_SCORE) for i in word_positions)
        target_at = random.choice([i for i in word_positions
                                   if scores.get(tokens[i]["key"], DEFAULT_SCORE) == lowest])
        target = tokens[target_at]

        wrong, options_in_form = _wrong_options(target, words_by_level)
        correct_option = {"surface": target["surface"], "reading": target["surface_reading"] or "",
                          "base": target["base"]}
        if not options_in_form:
            # Couldn't conjugate the wrong answers: show everything in dictionary form instead
            correct_option = {"surface": target["base"], "reading": target["reading"], "base": target["base"]}
        options = [correct_option] + wrong
        random.shuffle(options)

        blanked = "".join("＿＿" if i == target_at else t["surface"] for i, t in enumerate(tokens))
        return {
            "phrase_id": phrase["id"],
            "target_index": target_at,
            "blanked": blanked,
            "japanese": phrase["japanese"],
            "english": phrase.get("english", ""),
            "key": target["key"],
            "answer_surface": target["surface"],
            "answer_reading": target["surface_reading"] or "",
            "answer_base": target["base"],
            "answer_base_reading": target["reading"],
            "answer_meaning": target["meaning"],
            "conjugated": target["surface"] != target["base"],
            "options_in_form": options_in_form,
            "options": options,
        }


def _wrong_options(target, words_by_level, count=3):
    """Wrong answers for a blank. Returns (options, True) when they're in the same
    form as the answer, or (dictionary-form options, False) as a fallback."""
    conjugated = target["surface"] != target["base"]
    form = target["form"]
    # Words with no JLPT level get wrong answers from N5, not from 138,000 obscure words
    level = target["level"] if target["level"] in ("N5", "N4", "N3", "N2", "N1") else "N5"
    same_level = words_by_level[level]["kanji"] + words_by_level[level]["kana"]
    every_level = [e for lvl in ("N5", "N4", "N3", "N2", "N1")
                   for e in words_by_level[lvl]["kanji"] + words_by_level[lvl]["kana"]]

    def build(pool):
        options, seen = [], {target["surface"], target["base"]}
        for entry in random.sample(pool, len(pool)):
            word = entry["original"]
            # Skip the answer itself in another spelling (ください / 下さい)
            if word == target["key"] or to_hiragana(entry.get("furigana", "")) == to_hiragana(target["reading"]):
                continue
            if not conjugated:
                # Plain words: pick the same kind of word (verb / adjective / other)
                if _word_type(short_pos(entry.get("pos", ""))) != _word_type(target["pos"]):
                    continue
                surface, reading = word, entry.get("furigana", "")
            else:
                cls = word_class(word, entry.get("pos", ""))
                if cls is None and "suru" in entry.get("pos", ""):
                    word, cls = word + "する", "suru"  # 掃除 -> 掃除する
                surface = conjugate(word, cls, form) if (cls and form) else None
                if surface is None:
                    continue
                reading_base = entry.get("furigana", "") + ("する" if word.endswith("する") and not entry["original"].endswith("する") else "")
                reading = conjugate(reading_base, cls, form) or ""
            if surface in seen:
                continue
            seen.add(surface)
            options.append({"surface": surface, "reading": reading, "base": word})
            if len(options) == count:
                return options
        return options

    if conjugated and not form:
        pass  # Unknown form: fall through to dictionary-form options
    else:
        for pool in (same_level, every_level):
            options = build(pool)
            if len(options) == count:
                return options, True

    # Fallback: dictionary forms
    pool = [e for e in same_level if e["original"] not in (target["base"], target["key"])
            and to_hiragana(e.get("furigana", "")) != to_hiragana(target["reading"])]
    picks = random.sample(pool, min(count, len(pool)))
    return [{"surface": e["original"], "reading": e.get("furigana", ""), "base": e["original"]} for e in picks], False


def _word_type(pos_label):
    pos_label = pos_label.split(",")[0]  # Main type only: "noun, な-adjective" -> "noun"
    if "adverb" in pos_label:  # Check first: "adverb" contains "verb"
        return "adverb"
    if "verb" in pos_label:
        return "verb"
    if "adjective" in pos_label:
        return "adjective"
    if "expression" in pos_label:
        return "expression"
    if "noun" in pos_label or "pronoun" in pos_label:
        return "noun"
    return "other"


def check_blank_answer(question, answer):
    """Returns "correct", "close" (right word, wrong form) or "wrong".

    `answer` is an option number (1-4) or typed Japanese / romaji.
    """
    answer = answer.strip()
    if answer.isdigit() and 1 <= int(answer) <= len(question["options"]):
        chosen = question["options"][int(answer) - 1]
        target = question["answer_surface"] if question["options_in_form"] else question["answer_base"]
        return "correct" if chosen["surface"] == target else "wrong"

    typed = to_hiragana(answer) if is_japanese(answer) else (romaji_to_kana(answer) or answer)
    exact = {question["answer_surface"], to_hiragana(question["answer_surface"]),
             to_hiragana(question["answer_reading"])}
    if answer in exact or typed in exact:
        return "correct"
    base_forms = {question["answer_base"], to_hiragana(question["answer_base"]),
                  to_hiragana(question["answer_base_reading"])}
    if answer in base_forms or typed in base_forms:
        return "close"
    # A different form of the same word, e.g. 遅れました for 遅れています
    for form, _kind in dictionary_forms(answer) + dictionary_forms(typed):
        if form in base_forms or to_hiragana(form) in base_forms:
            return "close"
    return "wrong"
