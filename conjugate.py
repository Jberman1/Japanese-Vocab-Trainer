"""Conjugate verbs and adjectives forward (食べる -> 食べています).

search.py goes backwards (食べています -> 食べる) to find words. This file goes
forwards, so fill-in-the-blank can show every option in the same form as the
phrase: if the answer is 遅れています, the wrong answers become 食べています,
帰っています and so on.

A "form" is a (kind, ending) pair, for example ("te", "います") for 〜ています
or ("stem", "ました") for 〜ました. The endings come from the same tables search.py uses.
"""
from search import (A_ROW, AFTER_NEGATIVE, AFTER_POTENTIAL, AFTER_STEM, AFTER_TE, E_ROW, I_ROW, O_ROW)

# Reverse the row tables: く -> き (stem), く -> か (negative), ...
TO_I = {v: k for k, v in I_ROW.items()}
TO_A = {v: k for k, v in A_ROW.items()}
TO_E = {v: k for k, v in E_ROW.items()}
TO_O = {v: k for k, v in O_ROW.items()}
TE_ENDING = {"う": "って", "つ": "って", "る": "って", "む": "んで", "ぶ": "んで", "ぬ": "んで",
             "く": "いて", "ぐ": "いで", "す": "して"}
ADJ_ENDINGS = ["くなかった", "かった", "くない", "くて", "ければ", "く", "さ"]

FORMS = ([("plain", "")]
         + [("stem", a) for a in AFTER_STEM]
         + [("neg", a) for a in AFTER_NEGATIVE]
         + [("te", a) for a in AFTER_TE]
         + [("ta", ""), ("ta", "ら")]
         + [("pot", a) for a in AFTER_POTENTIAL]
         + [("vol", "")]
         + [("adj", e) for e in ADJ_ENDINGS])


def word_class(word, pos_text):
    """What kind of word this is, for conjugating: ichidan, godan, iku, suru, kuru, adj, or None."""
    pos_text = pos_text or ""
    if word.endswith("する") and ("suru" in pos_text or word == "する" or not pos_text):
        return "suru"
    if word in ("来る", "くる") or "Kuru verb" in pos_text:
        return "kuru"
    if "Iku/Yuku" in pos_text:
        return "iku"
    if "Ichidan verb" in pos_text and word.endswith("る"):
        return "ichidan"
    if "Godan verb" in pos_text and word[-1:] in TE_ENDING:
        return "godan"
    if "adjective (keiyoushi)" in pos_text and word.endswith("い"):
        return "adj"
    return None


def conjugate(word, cls, form):
    """Put `word` (dictionary form) into `form`. Returns None if that doesn't apply."""
    kind, after = form
    if kind == "plain":
        return word
    if cls == "adj":
        if kind != "adj":
            return None
        stem = "よ" if word.endswith("いい") and len(word) <= 3 else word[:-1]  # いい -> よかった
        if word.endswith("いい") and len(word) > 2:
            stem = word[:-2] + "よ"
        return stem + after
    if kind == "adj" or cls is None:
        return None

    if cls == "suru":
        pre = word[:-2]
        if kind == "stem":
            return pre + "し" + after
        if kind == "neg":
            return pre + ("さ" if after[:1] in ("れ", "せ") else "し") + after
        if kind == "te":
            return pre + "して" + after
        if kind == "ta":
            return pre + "した" + after
        if kind == "vol":
            return pre + "しよう"
        return None  # Potential of する is できる, a different word

    if cls == "kuru":
        kana = word == "くる"
        pre = word[:-2]
        stem, neg = ("き", "こ") if kana else ("来", "来")
        if kind == "stem":
            return pre + stem + after
        if kind == "neg":
            return pre + neg + after
        if kind == "te":
            return pre + stem + "て" + after
        if kind == "ta":
            return pre + stem + "た" + after
        if kind == "vol":
            return pre + neg + "よう"
        if kind == "pot":
            return pre + neg + "られ" + after if after != "ば" else pre + "くれば"
        return None

    if cls == "ichidan":
        s = word[:-1]
        if kind in ("stem", "neg"):
            return s + after
        if kind == "te":
            return s + "て" + after
        if kind == "ta":
            return s + "た" + after
        if kind == "vol":
            return s + "よう"
        if kind == "pot":
            return s + "れば" if after == "ば" else s + "られ" + after
        return None

    # Godan (and 行く, which is godan except for its te-form)
    s, last = word[:-1], word[-1]
    te = "って" if cls == "iku" else TE_ENDING[last]
    if kind == "stem":
        return s + TO_I[last] + after
    if kind == "neg":
        return s + TO_A[last] + after
    if kind == "te":
        return s + te + after
    if kind == "ta":
        return s + te[:-1] + ("だ" if te.endswith("で") else "た") + after
    if kind == "pot":
        return s + TO_E[last] + after
    if kind == "vol":
        return s + TO_O[last] + "う"
    return None


def find_form(word, cls, surface):
    """Which form turns `word` into `surface`? Returns the form, or None."""
    if cls is None:
        return None
    for form in FORMS:
        if conjugate(word, cls, form) == surface:
            return form
    return None
