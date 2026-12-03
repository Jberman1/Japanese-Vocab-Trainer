"""Web version of the app (Flask).

Run with: python3 app.py   (then open the page Replit shows, or http://localhost:5000)

It uses the same word list, search, phrases, memory scores and stats files as
the terminal version (main.py), so progress is shared between the two.
"""
import json
import os
import random

from flask import Flask, redirect, render_template, request, url_for
from markupsafe import Markup, escape

import main
from phrases import check_blank_answer
from search import ruby_segments, short_english, short_pos, split_glosses

JLPT_LEVELS = main.JLPT_LEVELS

app = Flask(__name__)
app.jinja_env.filters["short_english"] = short_english
app.jinja_env.filters["short_pos"] = short_pos

# Load everything once at startup
main.show_furigana = main.load_settings().get("show_furigana", True)
WORDS = main.organize_words("jmdict_merged.csv")
SEARCH = main.get_search_index(WORDS)
PHRASES = main.get_phrase_book(WORDS)


# ---------- helpers ----------

def level_words(level):
    return [w for w in WORDS[level]["kanji"] + WORDS[level]["kana"] if w["english"]]


def pick_weak_word(words, scores):
    """Pick a word, favouring ones with low memory scores (score 0 is 11x as likely as 10)."""
    weights = [11 - scores.get(main.get_word_key(w), 5) for w in words]
    return random.choices(words, weights=[max(1, w) for w in weights])[0]


def first_meaning(english):
    glosses = split_glosses(english)
    return glosses[0] if glosses else english


def jp(text, reading=""):
    """Japanese text with furigana over each kanji (食[た]べる), if furigana is on."""
    if not main.show_furigana or not reading:
        return escape(text)
    html = Markup("")
    for piece, piece_reading in ruby_segments(text, reading):
        if piece_reading and piece_reading != piece:
            html += Markup("<ruby>{}<rt>{}</rt></ruby>").format(piece, piece_reading)
        else:
            html += escape(piece)
    return html


def phrase_html(tokens, blank_at=None):
    """A whole phrase with furigana over every kanji. blank_at = token to show as ＿＿."""
    html = Markup("")
    for i, token in enumerate(tokens):
        if i == blank_at:
            html += Markup('<span class="blank">＿＿</span>')
        else:
            html += jp(token["surface"], token.get("surface_reading") or "")
    return html


@app.context_processor
def template_globals():
    return {"show_furigana": main.show_furigana, "levels": JLPT_LEVELS, "jp": jp, "phrase_html": phrase_html}


def seeded(endpoint, **params):
    """Make each question page repeatable. The question is picked from a random "seed" kept in
    the page's address, so toggling furigana or switching direction redraws the SAME question.
    Returns a redirect when the address has no seed yet, otherwise None (after seeding random)."""
    seed = request.args.get("seed")
    if not seed or not seed.isdigit():
        return redirect(url_for(endpoint, **params, seed=random.randrange(10**9)))
    random.seed(int(seed))
    return None


# ---------- pages ----------

@app.route("/")
def home():
    stats = main.load_lifetime_stats()
    scores = main.load_memory_scores()
    weak = sum(1 for s in scores.values() if s <= 3)
    mine = sum(1 for p in PHRASES.phrases if p["mine"])
    return render_template("home.html", stats=stats, weak=weak, studied=len(scores), my_phrases=mine)


@app.route("/toggle-furigana")
def toggle_furigana():
    main.show_furigana = not main.show_furigana
    settings = main.load_settings()
    settings["show_furigana"] = main.show_furigana
    main.save_settings(settings)
    return redirect(request.args.get("next") or url_for("home"))


@app.route("/search")
def search():
    query = request.args.get("q", "").strip()
    level = request.args.get("level", "")
    level = level if level in JLPT_LEVELS else None
    results, note, related = [], None, []
    if query:
        results, note = SEARCH.search(query, level)
        related = SEARCH.related_by_kanji(query, results, level)
    return render_template("search.html", query=query, level=level or "", results=results[:50],
                           total=len(results), note=note, related=related)


@app.route("/quiz")
def quiz():
    level = request.args.get("level", "N5")
    level = level if level in JLPT_LEVELS else "N5"
    direction = request.args.get("dir", "jp_to_en")
    direction = direction if direction in ("jp_to_en", "en_to_jp") else "jp_to_en"
    redirect_to = seeded("quiz", level=level, dir=direction)
    if redirect_to:
        return redirect_to
    words = level_words(level)
    scores = main.load_memory_scores()
    word = pick_weak_word(words, scores)

    others = [w for w in words if w["original"] != word["original"]]
    wrong = random.sample(others, 3)
    options = wrong + [word]
    random.shuffle(options)
    random.seed()  # Back to normal randomness for everything else
    return render_template("quiz.html", level=level, direction=direction, word=word,
                           options=options, first_meaning=first_meaning, seed=request.args["seed"],
                           score=scores.get(main.get_word_key(word), 5))


@app.route("/quiz/answer", methods=["POST"])
def quiz_answer():
    level = request.form["level"]
    direction = request.form["direction"]
    word = json.loads(request.form["word"])
    chosen = request.form["chosen"]
    correct = chosen == word["original"]

    key = main.get_word_key(word)
    new_score = main.update_memory_score(key, +1 if correct else -2)
    stats = main.load_lifetime_stats()
    main.finalize_session_stats(stats, int(correct), int(not correct), 0, 0, 0)
    if not correct:
        main.update_review_list({**word, "level": level}, False, main.load_review_list(), direction)
    return render_template("quiz_result.html", level=level, direction=direction, word=word,
                           correct=correct, new_score=new_score, first_meaning=first_meaning)


@app.route("/study")
def study():
    level = request.args.get("level", "N5")
    level = level if level in JLPT_LEVELS else "N5"
    redirect_to = seeded("study", level=level)
    if redirect_to:
        return redirect_to
    scores = main.load_memory_scores()
    word = pick_weak_word(level_words(level), scores)
    random.seed()
    return render_template("study.html", level=level, word=word,
                           score=scores.get(main.get_word_key(word), 5), short_english=short_english)


@app.route("/study/rate", methods=["POST"])
def study_rate():
    level = request.form["level"]
    delta = {"1": -2, "2": 0, "3": 2}.get(request.form["rating"], 0)
    if delta:
        main.update_memory_score(request.form["key"], delta)
    return redirect(url_for("study", level=level))


@app.route("/phrases")
def phrases():
    category = request.args.get("category", "")
    shown = [p for p in PHRASES.phrases if not category or p.get("category") == category]
    return render_template("phrases.html", phrases=shown, categories=PHRASES.categories(),
                           category=category, book=PHRASES)


@app.route("/phrases/add", methods=["POST"])
def phrase_add():
    phrase = PHRASES.add(request.form.get("japanese", ""), request.form.get("english", ""),
                         request.form.get("category", "").strip() or "Mine")
    if phrase is None:
        return redirect(url_for("phrases", error="1"))
    return redirect(url_for("phrases", added=phrase["id"]) + f"#{phrase['id']}")


@app.route("/phrases/<phrase_id>/delete", methods=["POST"])
def phrase_delete(phrase_id):
    PHRASES.delete(phrase_id)
    return redirect(url_for("phrases"))


@app.route("/practice")
def practice():
    category = request.args.get("category", "")
    mine_only = request.args.get("mine") == "1"
    redirect_to = seeded("practice", category=category or None, mine="1" if mine_only else None)
    if redirect_to:
        return redirect_to
    scores = main.load_memory_scores()
    phrase = PHRASES.pick_practice_phrase(scores, category or None, mine_only)
    if phrase is None:
        random.seed()
        return render_template("practice.html", question=None, category=category, mine_only=mine_only,
                               categories=PHRASES.categories())
    question = PHRASES.make_blank_question(phrase, scores, WORDS)
    random.seed()
    return render_template("practice.html", question=question, question_json=json.dumps(question),
                           tokens=PHRASES.tokens(phrase), category=category, mine_only=mine_only,
                           categories=PHRASES.categories())


@app.route("/practice/answer", methods=["POST"])
def practice_answer():
    question = json.loads(request.form["question"])
    answer = request.form.get("answer", "")
    if answer == "__typed__":
        answer = request.form.get("typed", "")
    result = "skip" if request.form.get("skip") == "1" else check_blank_answer(question, answer)
    main.update_memory_score(question["key"], {"correct": +1, "close": -1, "skip": -1}.get(result, -2))
    phrase = PHRASES.get(question["phrase_id"])
    tokens = PHRASES.tokens(phrase) if phrase else []
    return render_template("practice_result.html", question=question, result=result,
                           tokens=tokens, category=request.form.get("category", ""),
                           mine_only=request.form.get("mine") == "1")


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
