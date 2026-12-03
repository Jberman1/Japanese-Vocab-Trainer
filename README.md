# 日本語 Study: a Japanese trainer that adapts to you

A Japanese vocabulary and phrase trainer in Python, with a web app (Flask) and a terminal version.
Every answer updates a memory score for that word, so the quiz, flashcards and
fill-in-the-blank practice keep bringing back the words *you* find hardest, including
words from phrases you add yourself.

> Work in progress: see the [roadmap](#roadmap).
> **Note:** the web app is currently single-user. Everyone who opens the same running copy shares one set of progress and personal phrases. Separate accounts are on the roadmap.

| Dictionary search | Fill in the blank | Phrases (phone) |
|---|---|---|
| ![Dictionary search](docs/search.png) | ![Fill in the blank](docs/fill-in-the-blank.png) | ![Phrases on a phone](docs/phrases-mobile.png) |

## Features

- **Dictionary** with about 145,000 entries, searchable in English, Japanese or romaji
  - English matches whole words ("eat" finds 食べる, not "seat"), and common words come first
  - Understands conjugated forms: 食べました, 行った, 高かった and 勉強しています are traced back to their dictionary form
  - Shows other words that use the same kanji (search 学校 to see 学生, 大学, 高校…)
- **Quiz and flashcards** for JLPT levels N5–N1, weighted toward the words with your lowest memory scores
- **Phrases**: 40 everyday starter phrases (shopping, restaurants, trains, work) plus your own.
  Paste or type any phrase (romaji works too) and it's split into words, each with its reading, meaning and JLPT level
- **Fill in the blank** picks the word in each phrase that you know least, and favours phrases containing your weak words.
  The options are conjugated to match the phrase (blank 遅れています → options like 食べています, 帰っています),
  and typing the right word in the wrong form counts as "close"
- **Furigana** over every kanji (toggle on/off), review list of missed words, and lifetime stats
- Progress is shared between the web app and the terminal app

## Running it

Needs Python 3.11+ and Flask.

```bash
pip install flask
python3 app.py        # web app → http://localhost:5000
python3 main.py       # terminal version
```

On Replit, press **Run** to start the web app. For the terminal version, open the Shell tab and run `python3 main.py`.On Replit, set the run command to `python3 app.py` to start the web app, or run `python3 main.py` in the Shell for the terminal version.

## How it works

| File | What it does |
|---|---|
| `app.py` + `templates/` | Flask web app |
| `main.py` | Terminal app: quiz, study, dictionary, phrases, settings; memory scores and stats |
| `search.py` | Dictionary search: ranking, romaji → kana, conjugation → dictionary form (about 590 rules generated from verb patterns) |
| `phrases.py` | Splits Japanese phrases into words, stores phrases, builds fill-in-the-blank questions |
| `conjugate.py` | Conjugates verbs and adjectives forward (食べる → 食べています), for fill-in-the-blank options |
| `build_wordlist.py` | Attaches JLPT levels to the dictionary and cleans up the JLPT list |
| `parse.py` | Converts the original JMdict XML file into a CSV |

**Splitting phrases into words.** Japanese doesn't put spaces between words, and instead of using
an outside library, `phrases.py` uses the app's own dictionary. It tries every way of cutting the
phrase into known words, grammar words (は, を, です…) and conjugated forms, scores each split
(longer and more common words score higher, unknown characters cost points), and keeps the best
one, using dynamic programming. For example, 電車が遅れています becomes
電車 / が / 遅れています (→ 遅れる).

**Memory scores.** Each word has a score from 0 to 10 (starting at 5). Correct answers raise it and
wrong ones lower it. When picking what to ask next, a word with score 0 is 11 times as likely to come up as a word with score 10.

## Data and credits

- Dictionary data comes from [JMdict](https://www.edrdg.org/wiki/index.php/JMdict-EDICT_Dictionary_Project)
  by the [Electronic Dictionary Research and Development Group](https://www.edrdg.org/), used under the
  [Creative Commons Attribution-ShareAlike 4.0 licence](https://www.edrdg.org/edrdg/licence.html).
  The modified word list in this project (`jmdict_merged.csv`) is shared under the same licence.
- JLPT levels come from Jonathan Waller's [JLPT Resources](https://www.tanos.co.uk/jlpt/), used under Creative Commons BY.
  These lists are unofficial: the JLPT hasn't published official word lists since 2010.

## Roadmap

- Proper spaced repetition (review intervals based on the memory scores)
- Keep JMdict's "common word" markers to improve search ranking for words without a JLPT level
- Accounts, so each person has their own progress in the web app
- Take a photo of Japanese text and add it as a phrase
- Particle practice (blank out は / が / を)
