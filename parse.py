"""One-off script: turn the JMdict XML file (JMdict_e) into a CSV.

Run with: python3 parse.py
Writes to jmdict_raw.csv so it can't overwrite the word list main.py uses.
"""
import csv
import xml.etree.ElementTree as ET


def build_csv_from_jmdict(xml_file, out_file="jmdict_raw.csv"):
    tree = ET.parse(xml_file)
    root = tree.getroot()

    with open(out_file, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["Original", "Furigana", "English", "JLPT Level", "PartOfSpeech", "Example"])

        for entry in root.findall("entry"):
            kanjis = [k.text for k in entry.findall("./k_ele/keb")]
            readings = [r.text for r in entry.findall("./r_ele/reb")]
            glosses = [g.text for g in entry.findall("./sense/gloss")]
            pos = [p.text for p in entry.findall("./sense/pos")]
            example = [e.text for e in entry.findall("./sense/example")]  # Optional

            # Fallbacks
            original = kanjis[0] if kanjis else (readings[0] if readings else "")
            furigana = readings[0] if readings else ""
            english = ", ".join(glosses) if glosses else ""
            pos_text = ", ".join(pos) if pos else ""
            example_text = example[0] if example else ""
            jlpt_level = "unknown"  # Fill in later from a JLPT list

            writer.writerow([original, furigana, english, jlpt_level, pos_text, example_text])


if __name__ == "__main__":
    build_csv_from_jmdict("JMdict_e")
