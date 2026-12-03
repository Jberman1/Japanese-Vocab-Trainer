import csv
import random
import json
import os

from search import SearchIndex, short_english, short_pos
from phrases import PhraseBook, check_blank_answer


MEMORY_FILE = "memory_scores.json"
SETTINGS_FILE = "settings.json"
JLPT_LEVELS = ["N5", "N4", "N3", "N2", "N1"]

show_furigana = True  # Overwritten from settings.json at startup

mode_map = {
    "1": "jp_to_en",
    "2": "en_to_jp",
    "3": "mixed"
}


def organize_words(csv_file):
    words_by_level = {
        "N5": {"kanji": [], "kana": []},
        "N4": {"kanji": [], "kana": []},
        "N3": {"kanji": [], "kana": []},
        "N2": {"kanji": [], "kana": []},
        "N1": {"kanji": [], "kana": []},
        "": {"kanji": [], "kana": []}  # Words with no JLPT level
    }
    with open(csv_file, newline="", encoding="utf-8") as csvfile:
        reader = csv.DictReader(csvfile)
        for row in reader:
            original = (row.get("Original") or "").strip()
            furigana = (row.get("Furigana") or "").strip()
            english = (row.get("English") or "").strip()
            level = (row.get("JLPT Level") or "").strip()
            pos = (row.get("PartOfSpeech") or "").strip()
            if level not in JLPT_LEVELS:
                level = ""
            if contains_kanji(original):
                script_type = "kanji"
            else:
                script_type = "kana"
            entry = {
                "original": original,
                "furigana": furigana,
                "english": english,
                "pos": pos
            }
            words_by_level[level][script_type].append(entry)

    return words_by_level


def get_input(prompt, keep_case=False):
    """Take input from the user and handle global commands.
    Returns "ftoggle" after toggling furigana so callers can redraw.
    keep_case=True returns the text as typed (for phrases and meanings).
    """
    prompt_str = prompt() if callable(prompt) else prompt
    user_input = input(prompt_str).strip()
    if user_input.lower() == "ftoggle":
        toggle_furigana()
        return "ftoggle"
    return user_input if keep_case else user_input.lower()


def contains_kanji(s):
    if not s:
        return False
    for ch in s:
        code = ord(ch)
        # Common CJK/kanji ranges
        if (
            0x4E00 <= code <= 0x9FFF        # CJK Unified Ideographs
            or 0x3400 <= code <= 0x4DBF     # CJK Unified Ideographs Extension A
            or 0x20000 <= code <= 0x2A6DF   # Extension B
            or 0x2A700 <= code <= 0x2B73F   # Extension C
            or 0x2B740 <= code <= 0x2B81F   # Extension D
            or 0x2B820 <= code <= 0x2CEAF   # Extension E
            or 0xF900 <= code <= 0xFAFF     # CJK Compatibility Ideographs
        ):
            return True
    return False


def save_progress(quiz_pool, current_index, review_lists, active=True, correct=0, skipped=0, incorrect=0, retry=0, streak=0, levels=None, filename="save.json"):
    with open(filename, "w", encoding="utf-8") as f:
        json.dump({
            "quiz_pool": quiz_pool,
            "current_index": current_index,
            "review_list": review_lists,
            "active": active,
            "counters": {
                "correct": correct,
                "skipped": skipped,
                "incorrect": incorrect,
                "retry": retry,
                "streak": streak
            },
            "levels": levels
        }, f, ensure_ascii=False)


def load_progress(filename="save.json"):
    if os.path.exists(filename):
        try:
            with open(filename, "r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, ValueError):
            return None
    return None


def load_memory_scores():
    """Load saved memory scores, or return an empty dict if none."""
    if not os.path.exists(MEMORY_FILE):
        return {}
    try:
        with open(MEMORY_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except json.JSONDecodeError:
        return {}


def save_memory_scores(scores):
    """Save the current memory scores to JSON."""
    with open(MEMORY_FILE, "w", encoding="utf-8") as f:
        json.dump(scores, f, ensure_ascii=False, indent=2)


def get_memory_score(word_or_entry):
    """Return the word's score, defaulting to 5 if it doesn't exist yet."""
    scores = load_memory_scores()
    key = get_word_key(word_or_entry)
    return scores.get(key, 5)


def get_word_key(entry_or_str):
    """Return canonical key for a word entry or raw string.
    Prefer kanji original, fall back to furigana, otherwise use the string as-is.
    """
    if isinstance(entry_or_str, dict):
        if entry_or_str.get("original"):
            return entry_or_str["original"]
        if entry_or_str.get("furigana"):
            return entry_or_str["furigana"]
        # Fall back to English if nothing else (rare)
        return entry_or_str.get("english", "")
    # Already a string: assume it's the canonical key
    return entry_or_str


def update_memory_score(word_or_entry, delta):
    """Change the memory score by +delta or -delta, clamped between 0–10."""
    scores = load_memory_scores()
    key = get_word_key(word_or_entry)
    current = scores.get(key, 5)
    new_score = max(0, min(10, current + delta))
    scores[key] = new_score
    save_memory_scores(scores)
    return new_score


def load_settings():
    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        # Defaults
        return {"show_furigana": True, "study_direction": "jp_to_en"}


def save_settings(settings):
    with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
        json.dump(settings, f, ensure_ascii=False, indent=2)


def default_review_lists():
    modes = ["jp_to_en", "en_to_jp", "mixed"]
    return {lvl: {m: [] for m in modes} for lvl in JLPT_LEVELS}


def load_review_list(filename="review_list.json"):
    if os.path.exists(filename):
        try:
            with open(filename, "r", encoding="utf-8") as f:
                text = f.read().strip()
                if not text:
                    raise ValueError("Empty file")
                data = json.loads(text)
            # If old format (flat dict), convert to new nested format
            if "N5" not in data:
                new_data = default_review_lists()
                for mode, items in data.items():
                    for w in items:
                        lvl = w.get("jlpt", "N5")
                        if lvl not in new_data:
                            lvl = "N5"
                        new_data[lvl][mode].append(w)
                return new_data
            return data
        except (ValueError, json.JSONDecodeError):
            print("⚠️ review_list.json was empty or corrupted — resetting it.")
            return default_review_lists()
    return default_review_lists()


def clean_review_lists(review_lists):
    """Remove duplicate words from each review list."""
    for lvl in review_lists:
        for mode in review_lists[lvl]:
            seen = set()
            new_items = []
            for w in review_lists[lvl][mode]:
                key = (w.get("original"), w.get("english"))
                if key not in seen:
                    seen.add(key)
                    new_items.append(w)
            review_lists[lvl][mode] = new_items


def save_review_list(review_lists, filename="review_list.json"):
    clean_review_lists(review_lists)
    with open(filename, "w", encoding="utf-8") as f:
        json.dump(review_lists, f, ensure_ascii=False, indent=2)


def update_review_list(word, was_correct, review_lists, mode):
    """
    Adds a word to the review list for a given mode if it was answered incorrectly.
    Prevents duplicates across multiple levels.

    word: dict with keys 'original', 'furigana', 'english', optional 'level'
    was_correct: bool
    review_lists: nested dict of review lists by level and mode
    mode: 'jp_to_en', 'en_to_jp', or 'mixed'
    """
    if not was_correct:
        entry = {
            "original": word.get("original"),
            "furigana": word.get("furigana", ""),
            "english": word.get("english", "")
        }

        # Check if this word is already in any level for this mode
        exists = False
        for lvl in review_lists:
            if any(w["original"] == entry["original"] for w in review_lists[lvl][mode]):
                exists = True
                break

        # If it doesn't exist yet, add it to its level
        if not exists:
            lvl = word.get("level", "N5")  # Fall back to N5 if missing
            if lvl not in review_lists:
                review_lists[lvl] = {"jp_to_en": [], "en_to_jp": [], "mixed": []}
            review_lists[lvl][mode].append(entry)

        save_review_list(review_lists)


def clear_review_list(level=None, mode=None):
    """
    Clear review_list.json partially or completely.
    - level: "N5", "N4", etc., or None for all levels
    - mode: "jp_to_en", "en_to_jp", "mixed", or None for all modes
    """
    review_lists = load_review_list()
    if level:
        if level in review_lists:
            if mode:
                review_lists[level][mode] = []
                print(f"✅ Cleared {level} {mode} review list.")
            else:
                for m in review_lists[level]:
                    review_lists[level][m] = []
                print(f"✅ Cleared all modes for {level}.")
        else:
            print(f"⚠️ Level {level} not found.")
    else:
        review_lists = default_review_lists()
        print("✅ Cleared all review lists.")

    save_review_list(review_lists)


def retry_word(quiz_pool, word, current_index, min_offset=3, max_offset=5, max_retries=3, is_review_mode=False):
    if is_review_mode:
        # Reinsert at a random position later in the pool
        new_pos = random.randint(current_index + 1, len(quiz_pool))
        quiz_pool.insert(new_pos, word)
    else:
        if word["status"] == "retry" and word["retry_count"] < max_retries:
            if quiz_pool[current_index] is word:
                quiz_pool.pop(current_index)
            new_pos = min(len(quiz_pool), current_index + random.randint(min_offset, max_offset))
            quiz_pool.insert(new_pos, word)


def first_definition(def_str):
    """Return just the first meaning from a definition string."""
    if not def_str:
        return ""
    # JMdict CSV usually separates senses with ";"
    return def_str.split(";")[0].split(",")[0].strip()


def toggle_furigana():
    """Switch furigana on or off and save the setting."""
    global show_furigana
    show_furigana = not show_furigana
    state = "ON" if show_furigana else "OFF"
    print(f"Furigana display is now {state}")
    settings = load_settings()
    settings["show_furigana"] = show_furigana
    save_settings(settings)


def prompt_builder(prompt_text):
    return f"Select 1-4 (5 to skip 6 to quit) {prompt_text}: "


def _pick_distractors(candidates, n):
    unique = list(dict.fromkeys(candidates))
    if not unique:
        return [""] * n
    if len(unique) >= n:
        return random.sample(unique, n)
    # Fill with random choices from unique until we have n
    out = unique[:]
    while len(out) < n:
        out.append(random.choice(unique))
    return out


def add_furigana(word_entry, use_furigana=None):
    if use_furigana is None:
        use_furigana = show_furigana
    furigana = word_entry.get("furigana")
    if use_furigana and furigana and furigana != word_entry.get("original"):
        return f"{word_entry['original']} ({word_entry['furigana']})"
    else:
        return word_entry.get("original", "")


def lifetime_stats():
    """Return a fresh, zeroed lifetime stats dict."""
    return {
        "total_correct": 0,
        "total_incorrect": 0,
        "total_skipped": 0,
        "total_retry": 0,
        "longest_streak": 0
    }


def load_lifetime_stats(filename="stats.json"):
    """Load the lifetime stats file, or reset it if something goes wrong."""
    if os.path.exists(filename):
        try:
            with open(filename, "r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, ValueError):
            print("Warning: stats.json corrupted or unreadable — resetting lifetime stats.")
    return lifetime_stats()


def save_lifetime_stats(stats, filename="stats.json"):
    with open(filename, "w", encoding="utf-8") as f:
        json.dump(stats, f, ensure_ascii=False, indent=2)


def finalize_session_stats(stats, correct, incorrect, skipped, retry, streak, filename="stats.json"):
    """Add one session's results to the lifetime stats and save them."""
    stats["total_correct"] += correct
    stats["total_incorrect"] += incorrect
    stats["total_skipped"] += skipped
    stats["total_retry"] += retry
    if streak > stats.get("longest_streak", 0):
        stats["longest_streak"] = streak
    save_lifetime_stats(stats, filename)


def format_result(item):
    """Two lines per word: the word with level and type, then its main meanings."""
    entry = item["entry"]
    tags = []
    if item["level"]:
        tags.append(item["level"])
    pos = short_pos(item["pos"])
    if pos:
        tags.append(pos)
    tag_text = f"  [{' | '.join(tags)}]" if tags else ""
    return f"{add_furigana(entry)}{tag_text}\n    {short_english(entry['english'])}"


def print_related(sections):
    for kanji, items in sections:
        words = ", ".join(f"{add_furigana(it['entry'])} {short_english(it['entry']['english'], 1)}" for it in items)
        print(f"\n🈁 Words using {kanji}: {words}")


_search_index = None
_phrase_book = None


def get_search_index(words_by_level):
    """Build the search index once, then reuse it."""
    global _search_index
    if _search_index is None:
        _search_index = SearchIndex(words_by_level)
    return _search_index


def get_phrase_book(words_by_level):
    global _phrase_book
    if _phrase_book is None:
        _phrase_book = PhraseBook(get_search_index(words_by_level))
    return _phrase_book


def dictionary_mode(words_by_level):
    search_index = get_search_index(words_by_level)

    active_filter = None
    max_results = 10
    print("Search in English, Japanese, or romaji (e.g. 'taberu'). Enter quit to exit")
    print("Enter 'level N5-N1' to filter the search or 'level all' to clear")

    while True:
        filter_status = active_filter if active_filter else "All"
        print(f"\n🔎 Current JLPT filter: {filter_status}")

        word = get_input("Enter an English or Japanese word (Type 'quit' to exit) ")

        if word == "quit":
            return
        if word in ("", "ftoggle"):
            continue

        if word.startswith("level"):
            parts = word.split()
            if len(parts) == 2:
                level_choice = parts[1].upper()
                if level_choice in JLPT_LEVELS:
                    active_filter = level_choice
                    print(f"✅ Filter set to {active_filter}")
                elif level_choice == "ALL":
                    active_filter = None
                    print("✅ Filter cleared, searching all levels")
                else:
                    print("❌ Invalid filter. Use N5/N4/N3/N2/N1 or 'all'")
            continue

        matches, note = search_index.search(word, active_filter)
        related = search_index.related_by_kanji(word, matches, active_filter)

        if not matches and not related:
            print("No matches found")
            continue

        print(f"\n{len(matches)} result{'s' if len(matches) != 1 else ''}")
        if note:
            print(f"💡 {note}")

        index = 0
        while index < len(matches):
            for item in matches[index:index + max_results]:
                print(format_result(item))
            if index + max_results >= len(matches):
                break
            user_input = get_input("Show more results? (y/n) or type 'ftoggle' ")
            if user_input == "ftoggle":
                continue  # Redraw the same page with updated furigana
            elif user_input == "y":
                index += max_results
            else:
                break

        print_related(related)


def quiz_mode(words_by_level):
    # --- select JLPT levels ---
    while True:
        clean_levels = []
        jlpt_level = get_input("Enter JLPT level(s), N5, N4, N3, N2, N1 (Use a comma to separate or type all) ").split(",")
        for level_list in jlpt_level:
            level = level_list.strip().upper()
            if level in JLPT_LEVELS:
                clean_levels.append(level)
            elif level == "ALL":
                clean_levels = list(JLPT_LEVELS)
                break
        if clean_levels:
            break
        print("Invalid input, please enter N5, N4, N3, N2, or N1")
    print("Selected levels:", clean_levels)

    review_lists = load_review_list()

    # Check only the chosen levels for review words
    valid_review_levels = [
        lvl for lvl in clean_levels
        if any(review_lists[lvl][mode] for mode in review_lists[lvl])
    ]

    if valid_review_levels:
        use_review = get_input("Use review list instead of regular vocabulary? (y/n) ")
        is_review_mode = (use_review == "y")
    else:
        is_review_mode = False

    # --- build quiz pool ---
    quiz_pool = []

    for level in clean_levels:
        if is_review_mode:
            if level not in valid_review_levels:
                continue  # Skip levels with no review words
            for mode_type in ["jp_to_en", "en_to_jp", "mixed"]:
                quiz_pool.extend(review_lists[level][mode_type])
        else:
            for entry in words_by_level[level]["kanji"] + words_by_level[level]["kana"]:
                if not entry.get("original"):
                    entry["original"] = entry.get("furigana", "")
                quiz_pool.append({
                    "original": entry["original"],
                    "furigana": entry.get("furigana", ""),
                    "english": entry.get("english", ""),
                    "level": level,
                    "retry_count": 0,
                    "status": None
                })

    # --- select mode ---
    mode = get_input("Press 1 for Kanji -> English, 2 for English -> Kanji, or 3 for Mixed ")
    print("Enter 5 to skip a question or 6 to quit")
    mode_name = mode_map.get(mode, "jp_to_en")
    if is_review_mode:
        save_file = f"review_{'_'.join(clean_levels)}_{mode_name}.json"
    else:
        save_file = f"quiz_{'_'.join(clean_levels)}_{mode_name}.json"

    stats = load_lifetime_stats()
    max_streak = 0
    correct = skipped = incorrect = retry = streak = 0
    max_retries_for_review = 2
    active = True
    start_index = 0

    # --- load previous progress ---
    saved_data = load_progress(save_file)
    resume = False

    if saved_data and saved_data.get("active") and not is_review_mode:
        saved_levels = saved_data.get("levels", [])
        if set(saved_levels) == set(clean_levels):
            choice = get_input(f"A previous {mode_name} quiz for {', '.join(clean_levels)} exists. Resume? (y/n) ")
            if choice == "y":
                resume = True
                quiz_pool = saved_data["quiz_pool"]
                start_index = saved_data["current_index"]
                counters = saved_data.get("counters", {})
                correct = counters.get("correct", 0)
                skipped = counters.get("skipped", 0)
                incorrect = counters.get("incorrect", 0)
                retry = counters.get("retry", 0)
                streak = counters.get("streak", 0)

                for w in quiz_pool:
                    w.setdefault("retry_count", 0)
                    w.setdefault("status", None)

    # If not resuming, start a fresh session
    if not resume:
        random.shuffle(quiz_pool)
        start_index = 0
        correct = skipped = incorrect = retry = streak = 0

    i = start_index

    # Counters already added to lifetime stats (a resumed quiz was counted when it was saved)
    recorded = {"correct": correct, "incorrect": incorrect, "skipped": skipped, "retry": retry}

    def record_stats():
        """Add only what's new since the last time stats were recorded."""
        finalize_session_stats(
            stats,
            correct - recorded["correct"],
            incorrect - recorded["incorrect"],
            skipped - recorded["skipped"],
            retry - recorded["retry"],
            max_streak
        )
        recorded.update(correct=correct, incorrect=incorrect, skipped=skipped, retry=retry)

    # --- display question and options ---
    def display_question(prompt_obj, options, index):
        print(f"\n{index + 1}/{len(quiz_pool)}")
        print(f"Correct: {correct} | Skipped: {skipped} | Incorrect: {incorrect} | Retry: {retry} | Streak: {streak}")
        print(f"Q: {add_furigana(prompt_obj)}")

        for j, opt in enumerate(options, start=1):
            if isinstance(opt, dict):
                if mode_name == "jp_to_en":
                    display = first_definition(opt.get("english", ""))  # Show English short form
                else:
                    display = add_furigana(opt)  # Show Japanese
            else:
                display = first_definition(opt)  # opt is an English string
            print(f"{j}) {display}")
        print("5) Skip\n6) Quit")

    def answer_text(correct_answer):
        if isinstance(correct_answer, dict):
            return add_furigana(correct_answer)
        return first_definition(correct_answer)

    # --- main quiz loop ---
    while i < len(quiz_pool):
        word = quiz_pool[i]

        # --- determine prompt_obj and correct_answer ---
        english_prompt = {"original": first_definition(word["english"]), "furigana": "", "english": word["english"]}
        if mode_name == "jp_to_en":
            prompt_obj, correct_answer = word, word["english"]
        elif mode_name == "en_to_jp":
            prompt_obj, correct_answer = english_prompt, word
        elif random.choice([True, False]):  # mixed
            prompt_obj, correct_answer = word, word["english"]
        else:
            prompt_obj, correct_answer = english_prompt, word

        # --- build distractor options from the full pool for the selected levels ---
        all_entries = []
        for lvl in clean_levels:
            all_entries += words_by_level[lvl]["kanji"] + words_by_level[lvl]["kana"]

        if isinstance(correct_answer, str):
            candidates = [e["english"] for e in all_entries if e.get("english") and e["english"] != correct_answer]
            distractors = _pick_distractors(candidates, 3)
        else:
            candidates = [e for e in all_entries if e != word]
            distractors = random.sample(candidates, min(3, len(candidates)))
        options = distractors + [correct_answer]
        random.shuffle(options)

        display_question(prompt_obj, options, i)

        # --- input loop ---
        while True:
            answer = get_input(lambda: prompt_builder(add_furigana(prompt_obj)))

            if answer == "ftoggle":
                display_question(prompt_obj, options, i)
                continue

            if answer in ["1", "2", "3", "4"]:
                selected_option = options[int(answer) - 1]
                if isinstance(selected_option, dict) and isinstance(correct_answer, dict):
                    is_correct = selected_option.get("original") == correct_answer.get("original")
                elif isinstance(selected_option, dict) and isinstance(correct_answer, str):
                    is_correct = selected_option.get("english", "").lower() == correct_answer.lower()
                else:
                    is_correct = str(selected_option).lower() == str(correct_answer).lower()

                if is_correct:
                    print("Correct!")
                    if word.get("status") is None:
                        correct += 1
                    elif word.get("status") == "retry":
                        retry += 1
                    word["status"] = "correct"
                    streak += 1
                    update_memory_score(word["original"], +1)
                    max_streak = max(max_streak, streak)
                    was_correct = True
                else:
                    print("Incorrect. The answer is " + answer_text(correct_answer))
                    if word.get("status") is None:
                        incorrect += 1
                        update_memory_score(word["original"], -2)
                    was_correct = False

            elif answer == "5":
                print("The answer is " + answer_text(correct_answer))
                skipped += 1
                update_memory_score(word["original"], -1)
                was_correct = False

            elif answer == "6":
                print("Returning to main menu")
                record_stats()
                save_progress(quiz_pool, i, review_lists, active, correct, skipped, incorrect, retry, streak, levels=clean_levels, filename=save_file)
                return

            else:
                print("Invalid answer, please enter 1-6")
                continue  # Ask again without counting it

            # --- retry handling ---
            if not was_correct:
                streak = 0
                word["retry_count"] = word.get("retry_count", 0) + 1
                word["status"] = "retry"
                if not is_review_mode and word["retry_count"] >= max_retries_for_review:
                    update_review_list(word, was_correct, review_lists, mode_name)
                retry_word(quiz_pool, word, i, is_review_mode=is_review_mode)

            # Only move forward if the word is still in this slot. If it was moved
            # later for a retry, the next word has already slid into slot i.
            if i < len(quiz_pool) and quiz_pool[i] is word:
                i += 1
            save_progress(quiz_pool, i, review_lists, active, correct, skipped, incorrect, retry, streak, levels=clean_levels, filename=save_file)
            break

        # --- restart check at end ---
        if i >= len(quiz_pool):
            record_stats()
            restart = get_input("Would you like to restart the quiz? y/n ")
            if restart == "y":
                i = 0
                random.shuffle(quiz_pool)
                correct = skipped = incorrect = retry = streak = max_streak = 0
                recorded.update(correct=0, incorrect=0, skipped=0, retry=0)
            else:
                if os.path.exists(save_file):
                    os.remove(save_file)
                return


def save_study_progress(list_name, current_index, study_current, counters, direction, temp_lists):
    """Save study progress for a named list.
       NOTE: order matters — current_index must be the second arg.
    """
    filename = f"{list_name}_study_progress.json"
    progress = {
        "current_index": current_index,
        "study_current": study_current,
        "counters": counters,
        "direction": direction,
        "temp_lists": temp_lists
    }
    with open(filename, "w", encoding="utf-8") as f:
        json.dump(progress, f, ensure_ascii=False, indent=2)


def load_study_progress(list_name):
    filename = f"{list_name}_study_progress.json"
    if os.path.exists(filename):
        with open(filename, "r", encoding="utf-8") as f:
            return json.load(f)
    return None


def clear_study_progress(list_name):
    filename = f"{list_name}_study_progress.json"
    if os.path.exists(filename):
        os.remove(filename)


def new_study_counters():
    return {"dk": 0, "kinda": 0, "know": 0}


def new_temp_lists():
    return {"dk": [], "kinda": [], "know": []}


def study_mode(words_by_level):
    settings = load_settings()
    study_direction = settings.get("study_direction", "jp_to_en")

    while True:
        print("\n📚 Study Mode")
        print("1. JLPT List")
        print("2. Review List")
        print("3. Phrase Cards")
        print("4. Back to Main Menu")
        list_choice = get_input("Enter an option ")

        # Every list starts fresh unless a saved session is resumed below
        study_current = []
        current_index = 0
        counters = new_study_counters()
        temp_lists = new_temp_lists()
        direction = study_direction
        new_session = True

        # === CHOOSE SOURCE LIST ===
        if list_choice == "1":
            level = get_input("Enter JLPT level (N5–N1): ").upper()
            if level not in JLPT_LEVELS:
                print("Invalid level.")
                continue

            list_name = f"jlpt_{level}"
            study_current = [
                {"original": e["original"], "furigana": e["furigana"], "english": e["english"]}
                for e in words_by_level[level]["kanji"] + words_by_level[level]["kana"]
            ]
            print(f"Loaded {len(study_current)} words from {level}.")

            saved_progress = load_study_progress(list_name)
            if saved_progress:
                print(f"\n📁 Found saved progress for {level}.")
                resume_progress = get_input("Do you want to resume your previous session? (y/n): ")
                if resume_progress == "n":
                    clear_study_progress(list_name)
                    print("🗑️ Cleared previous progress.")
                else:
                    print(f"Resuming {level} from card {saved_progress['current_index'] + 1}/{len(saved_progress['study_current'])}")
                    study_current = saved_progress["study_current"]
                    current_index = saved_progress["current_index"]
                    counters = saved_progress["counters"]
                    direction = saved_progress["direction"]
                    temp_lists = saved_progress["temp_lists"]
                    new_session = False

        elif list_choice == "2":
            review_lists = load_review_list()

            level = get_input("Enter JLPT level (N5–N1) or 'all': ").upper()
            levels_to_use = []
            for lvl in level.split(","):
                lvl = lvl.strip()
                if lvl in JLPT_LEVELS:
                    levels_to_use.append(lvl)
                elif lvl == "ALL":
                    levels_to_use = list(JLPT_LEVELS)
                    break
            if not levels_to_use:
                print("⚠️ No valid levels selected. Try again.")
                continue

            # Flatten the review list for the chosen levels
            for lvl in levels_to_use:
                if lvl in review_lists:
                    for mode in review_lists[lvl]:
                        study_current.extend(review_lists[lvl][mode])

            list_name = f"review_{'_'.join(levels_to_use)}"

        elif list_choice == "3":
            phrase_cards(words_by_level)
            continue
        elif list_choice in ("4", "quit"):
            return
        else:
            print("Invalid choice.")
            continue

        if not study_current:
            print("⚠️ No words found in this list.")
            continue
        if new_session:
            random.shuffle(study_current)

        # === STUDY LOOP ===
        total_cards = len(study_current)

        def print_card_header():
            print(f"\nCard {current_index + 1}/{total_cards}")
            print(f"Don't know: {counters['dk']} | Kinda know: {counters['kinda']} | Know: {counters['know']}")

        while current_index < total_cards:
            entry = study_current[current_index]
            if not entry.get("english") or not (entry.get("original") or entry.get("furigana")):
                current_index += 1
                continue

            # Build card sides depending on direction
            def build_sides():
                if direction == "jp_to_en":
                    return add_furigana(entry), first_definition(entry["english"])
                return first_definition(entry["english"]), add_furigana(entry)

            front, back = build_sides()
            showing_front = True
            print_card_header()
            print(f"\n🔹 {front}")
            while True:
                action = get_input("Enter = flip | 1–3 = rate | dir = swap direction | ftoggle | quit: ")

                if action == "quit":
                    print("Exiting study mode.")
                    settings["show_furigana"] = show_furigana
                    settings["study_direction"] = direction
                    save_settings(settings)
                    save_study_progress(list_name, current_index, study_current, counters, direction, temp_lists)
                    return

                elif action == "":
                    showing_front = not showing_front
                    print_card_header()
                    print(f"➡️  {front if showing_front else back}")

                elif action in ["1", "2", "3"]:
                    delta = {"1": -2, "2": 0, "3": 2}[action]
                    update_memory_score(get_word_key(entry), delta)
                    counters[{"1": "dk", "2": "kinda", "3": "know"}[action]] += 1
                    current_index += 1
                    save_study_progress(list_name, current_index, study_current, counters, direction, temp_lists)
                    break  # Next card

                elif action == "dir":
                    direction = "en_to_jp" if direction == "jp_to_en" else "jp_to_en"
                    print(f"🔁 Direction set to {'English → Japanese' if direction == 'en_to_jp' else 'Japanese → English'} (next card).")
                    print_card_header()
                    print(f"➡️  {front if showing_front else back}")

                elif action == "ftoggle":
                    # get_input already toggled and saved it; keep our local copy in sync
                    settings["show_furigana"] = show_furigana
                    front, back = build_sides()
                    print_card_header()
                    print(f"🔹 {front if showing_front else back}")

                else:
                    print("❌ Invalid input.")

            if current_index >= total_cards:
                print("\n✅ You've reached the end of this study list!")
                print(f"Total cards: {total_cards}")
                print(f"Don't know: {counters['dk']} | Kinda know: {counters['kinda']} | Know: {counters['know']}")
                restart = get_input("Would you like to restart this list? (y/n) ")
                clear_study_progress(list_name)
                if restart == "y":
                    random.shuffle(study_current)
                    current_index = 0
                    counters = new_study_counters()
                else:
                    print("Returning to main menu.")
                    break


# ---------- Phrase mode ----------

def format_token(token):
    """One line of a phrase breakdown."""
    if token["kind"] == "grammar":
        return f"  {token['surface']}  – {token['meaning']}"
    if token["kind"] != "word":
        return f"  {token['surface']}  – (not in the dictionary)"
    word = add_furigana({"original": token["base"], "furigana": token["reading"]})
    if token["surface"] != token["base"]:
        surface = add_furigana({"original": token["surface"], "furigana": token["surface_reading"] or ""})
        word = f"{surface} → {word}"
    tags = " | ".join(t for t in (token["level"], token["pos"]) if t)
    return f"  {word}  – {token['meaning']}" + (f"  [{tags}]" if tags else "")


def phrase_reading(tokens, blank_at=None):
    """The whole phrase in kana, e.g. でんしゃがおくれています (for furigana mode)."""
    return "".join("＿＿" if i == blank_at else (t.get("surface_reading") or t["surface"])
                   for i, t in enumerate(tokens))


def print_phrase(book, phrase):
    print(f"\n{phrase['japanese']}")
    if show_furigana:
        print(f"  {phrase_reading(book.tokens(phrase))}")
    if phrase.get("english"):
        print(f'"{phrase["english"]}"')
    for token in book.tokens(phrase):
        if token["kind"] != "punct":
            print(format_token(token))


def choose_phrase_group(book, allow_all=True):
    """Ask which phrases to use. Returns (category, mine_only), or None to go back."""
    categories = book.categories()
    print("\nWhich phrases?")
    if allow_all:
        print("0. All phrases")
    print("M. Only my phrases")
    for i, category in enumerate(categories, start=1):
        count = sum(1 for p in book.phrases if p.get("category") == category)
        print(f"{i}. {category} ({count})")
    choice = get_input("> ")
    if choice == "0" and allow_all:
        return None, False
    if choice == "m":
        return None, True
    if choice.isdigit() and 1 <= int(choice) <= len(categories):
        return categories[int(choice) - 1], False
    return None


def phrase_practice(book, words_by_level):
    group = choose_phrase_group(book)
    if group is None:
        return
    category, mine_only = group
    correct = total = 0
    print("Enter 1-4 or type the answer (kana or romaji). 's' to skip, 'quit' to stop.")

    while True:
        scores = load_memory_scores()
        phrase = book.pick_practice_phrase(scores, category, mine_only)
        if phrase is None:
            print("No phrases to practice here yet. Add some of your own first!")
            return
        question = book.make_blank_question(phrase, scores, words_by_level)

        def show():
            print(f"\n✏️  Fill in the blank   (Score: {correct}/{total})")
            print(f"  {question['blanked']}")
            if show_furigana:
                print(f"  {phrase_reading(book.tokens(phrase), question['target_index'])}")
            if question["english"]:
                print(f'  "{question["english"]}"')
            hint = "" if question["options_in_form"] else " (shown in dictionary form)"
            print(f"Which word goes in the blank?{hint}")
            for i, option in enumerate(question["options"], start=1):
                print(f"  {i}) {add_furigana({'original': option['surface'], 'furigana': option['reading']})}")

        show()
        while True:
            answer = get_input("> ", keep_case=True)
            if answer == "ftoggle":
                show()
                continue
            break
        if answer.lower() == "quit":
            print(f"Practice finished: {correct}/{total} correct.")
            return

        # e.g. "遅れています (おくれています) · dictionary form: 遅れる (おくれる)"
        answer_word = add_furigana({"original": question["answer_surface"], "furigana": question["answer_reading"]})
        if question["conjugated"]:
            base_word = add_furigana({"original": question["answer_base"], "furigana": question["answer_base_reading"]})
            answer_word += f" · dictionary form: {base_word}"
        result = "skip" if answer.lower() == "s" else check_blank_answer(question, answer)
        if result == "skip":
            print(f"Skipped. The answer was {answer_word}")
        elif result == "correct":
            correct += 1
            print(f"✅ Correct! {answer_word}")
        elif result == "close":
            print(f"🟡 Close! Right word, wrong form. Here it's {answer_word}")
        else:
            print(f"❌ Not quite. The answer was {answer_word}")
        print(f"   Meaning: {question['answer_meaning']}")
        update_memory_score(question["key"], {"correct": +1, "close": -1, "skip": -1}.get(result, -2))
        total += 1
        print(f"  {question['japanese']}")


def phrase_browse(book):
    group = choose_phrase_group(book)
    if group is None:
        return
    category, mine_only = group
    phrases = [p for p in book.phrases
               if (not category or p.get("category") == category) and (not mine_only or p["mine"])]
    if not phrases:
        print("No phrases here yet.")
        return
    while True:
        print()
        for i, phrase in enumerate(phrases, start=1):
            mine = " ★" if phrase["mine"] else ""
            print(f"{i}. {phrase['japanese']}  {phrase.get('english', '')}{mine}")
        choice = get_input("Enter a number to see the word breakdown, or press Enter to go back: ")
        if not choice.isdigit() or not 1 <= int(choice) <= len(phrases):
            return
        print_phrase(book, phrases[int(choice) - 1])
        input("\nPress Enter to go back to the list ")


def phrase_add(book):
    print("\nType or paste a Japanese phrase (romaji works too). Press Enter on its own to cancel.")
    japanese = get_input("Japanese: ", keep_case=True)
    if not japanese or japanese == "ftoggle":
        return
    english = get_input("English meaning (optional): ", keep_case=True)
    category = get_input("Category (press Enter for 'Mine'): ", keep_case=True) or "Mine"
    phrase = book.add(japanese, english, category)
    if phrase is None:
        print("❌ That didn't look like Japanese or romaji.")
        return
    print("✅ Saved! Here's how it breaks down:")
    print_phrase(book, phrase)
    unknown = [t["surface"] for t in book.tokens(phrase) if t["kind"] == "unknown"]
    if unknown:
        print(f"⚠️ Not found in the dictionary: {', '.join(unknown)}")


def phrase_delete(book):
    mine = [p for p in book.phrases if p["mine"]]
    if not mine:
        print("You haven't added any phrases yet.")
        return
    for i, phrase in enumerate(mine, start=1):
        print(f"{i}. {phrase['japanese']}  {phrase.get('english', '')}")
    choice = get_input("Number to delete (Enter to cancel): ")
    if choice.isdigit() and 1 <= int(choice) <= len(mine):
        phrase = mine[int(choice) - 1]
        if get_input(f"Delete {phrase['japanese']}? y/n ") == "y":
            book.delete(phrase["id"])
            print("🗑️ Deleted.")


def phrase_mode(words_by_level):
    book = get_phrase_book(words_by_level)
    while True:
        print("\n💬 Phrases")
        print("1. Practice (fill in the blank)")
        print("2. Browse phrases")
        print("3. Add your own phrase")
        print("4. Delete one of your phrases")
        print("5. Back")
        choice = get_input("> ")
        if choice == "1":
            phrase_practice(book, words_by_level)
        elif choice == "2":
            phrase_browse(book)
        elif choice == "3":
            phrase_add(book)
        elif choice == "4":
            phrase_delete(book)
        elif choice in ("5", "quit"):
            return
        elif choice != "ftoggle":
            print("Invalid option.")


def phrase_cards(words_by_level):
    """Flashcards for phrases: Japanese on the front, meaning and word breakdown on the back."""
    book = get_phrase_book(words_by_level)
    group = choose_phrase_group(book)
    if group is None:
        return
    category, mine_only = group
    cards = [p for p in book.phrases
             if (not category or p.get("category") == category) and (not mine_only or p["mine"])]
    if not cards:
        print("No phrases here yet.")
        return
    random.shuffle(cards)
    for number, phrase in enumerate(cards, start=1):
        print(f"\nPhrase card {number}/{len(cards)}")
        print(f"🔹 {phrase['japanese']}")
        action = get_input("Enter = flip | quit: ")
        if action == "quit":
            return
        print_phrase(book, phrase)
        rating = get_input("How well did you know it? 1 = don't know, 2 = kinda, 3 = know (quit to stop): ")
        if rating == "quit":
            return
        delta = {"1": -1, "3": 1}.get(rating, 0)
        if delta:
            for word in book.words(phrase):
                update_memory_score(word["key"], delta)
    print("\n✅ You've reached the end of the phrase cards!")


def settings_menu():
    while True:
        print("\n--- Settings ---")
        print("1. View lifetime stats")
        print("2. Clear lifetime stats")
        print("3. Clear review list")
        print("4. Back")
        settings_op = get_input("-- ")
        if settings_op == "1":
            stats = load_lifetime_stats()
            print("\n🌏 Lifetime stats:")
            print(f"Total correct: {stats['total_correct']}")
            print(f"Total incorrect: {stats['total_incorrect']}")
            print(f"Total skipped: {stats['total_skipped']}")
            print(f"Total retry: {stats['total_retry']}")
            print(f"All-time longest streak: {stats['longest_streak']}")
            input("\nPress enter to return to settings ")
        elif settings_op == "2":
            confirm = get_input("Are you sure you want to clear all lifetime stats? y/n ")
            if confirm == "y":
                save_lifetime_stats(lifetime_stats())
                print("Lifetime stats cleared!")
        elif settings_op == "3":
            print("\n1. Clear specific level/mode")
            print("2. Clear all review lists")
            choice_clear = get_input("Enter 1 or 2: ")

            if choice_clear == "1":
                level = get_input("Enter level to clear (N5–N1): ").upper()
                mode = get_input("Enter mode to clear (jp_to_en, en_to_jp, mixed) or leave blank for all modes: ") or None
                confirm = get_input(f"Are you sure you want to clear {level} {mode or 'all modes'}? y/n ")
                if confirm == "y":
                    clear_review_list(level, mode)
            elif choice_clear == "2":
                confirm = get_input("Are you sure you want to clear ALL review lists? y/n ")
                if confirm == "y":
                    clear_review_list()
            else:
                print("Invalid option.")
        elif settings_op == "4":
            return
        else:
            print("Invalid option. Please choose 1-4.")


def main_menu(words_by_level):
    while True:
        print("\n🏠 Main Menu")
        print("1. Dictionary  2. Quiz  3. Study  4. Phrases  5. Settings  (or quit)")
        choice = get_input("> ")
        if choice == "1":
            dictionary_mode(words_by_level)
        elif choice == "2":
            quiz_mode(words_by_level)
        elif choice == "3":
            study_mode(words_by_level)
        elif choice == "4":
            phrase_mode(words_by_level)
        elif choice == "5":
            settings_menu()
        elif choice == "quit":
            break
        elif choice != "ftoggle":
            print("Invalid Option")


if __name__ == "__main__":
    show_furigana = load_settings().get("show_furigana", True)
    words_by_level = organize_words("jmdict_merged.csv")
    main_menu(words_by_level)
