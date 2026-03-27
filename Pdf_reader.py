import pdfplumber
from wordsegment import load, segment
import time
from itertools import pairwise
from statistics import median, mode
from collections import deque
import tkinter as tk
from tkinter import filedialog

'''
Problema:
con pdfplumber se estraggo il testo con le funzioni indicate dalla documentazione es: extract_text,
nel caso nella quale ci sono più colonne va a leggere la prima riga della prima colonna e poi la seconda 
riga della seconda colonna
! sperimentando ho notato che ciò avviene solo se si prova a estrarre il testo con extract_text, se prendo i singoli char sono
estratti in ordine

Approcci risolutivi del problema:
1. prendi i char li unisci in un testo e poi aggiungi gli spazzi " "(computazionalmente inaccettabile)
2. prendi il pdf lo segmenti in chunk e ne estrai il testo 
3. riscrivi la funzione di separazione dei char 
'''


_debug_draw_counter = 0


def read_from_chunk_segmentation(pdf_path: str):
    PARAGRAPH_BREAK_THRESHOLD = 3.5

    def _outside_margin(value, baseline, margin=None, pct=0.1):
        if margin is None:
            margin = baseline * pct
        return not(baseline - margin <= value <= baseline + margin)

    def _group_chars_into_lines(chars):

        def _have_same_high(high, high_baseline, margin):
            return not(_outside_margin(high, high_baseline, margin=margin))

        def _build_line(chars: list) -> dict:
            riga = {
                "text": "".join(x["text"] for x in chars),
                "x0": min(x["x0"] for x in chars),
                "x1": max(x["x1"] for x in chars),
                "top": median(x["top"] for x in chars),
                "size": median(x["size"] for x in chars),
                "fontname": mode(x["fontname"] for x in chars),
                "page_number": chars[0]["page_number"]
            }
            return riga

        righe = []
        baseline_top = chars[0]["top"]
        margin = chars[0]["size"] * 0.7
        buffer = []
        for ch in chars:
            if _have_same_high(ch["top"], baseline_top, margin):
                buffer.append(ch)
            else:
                righe.append(_build_line(buffer))
                baseline_top = ch["top"]
                buffer = [ch]
                margin = ch["size"] * 0.7
        if buffer:
            righe.append(_build_line(buffer))
        return righe

    def _def_lines_spacing(lines: list) -> int:
        return median(
            curr["top"] - prev["top"]
            for prev, curr in pairwise(lines)
            if curr["top"] > prev["top"]
        )

    def score_evaluation(prev: dict, curr: dict, stats: dict) -> int:

        peso_debole = 0.5
        peso_forte = 1
        score = 0

        high = curr["top"]
        prev_high = prev["top"]

        if high + curr["size"] * 0.8 < prev_high:
            return 5

        space = high - prev_high

        features = [
            (peso_forte*2, _outside_margin(space, stats["spacing"], pct=0.2)),
            (peso_debole, _outside_margin(curr["x0"], stats["x0"])),
            (peso_debole, _outside_margin(curr["x1"], stats["x1"])),
            (peso_forte, curr["size"] != mode(stats["size"])),
            (peso_forte, curr["fontname"] != stats["fontname"]),
            (peso_forte, _outside_margin(prev["x1"], stats["x1"], pct=0.3)),
        ]

        score = sum(peso * int(condizione) for peso, condizione in features)
        return score

    def _debug_draw(boxx, pg):
        global _debug_draw_counter
        _debug_draw_counter += 1

        if isinstance(boxx, dict):
            boxx = bbox_dict_to_tuple(boxx)

        img = pg.to_image()
        img.draw_rect(boxx, stroke="red", stroke_width=2)
        name = f"pagina_con_box{_debug_draw_counter}.png"
        img.save(name)

    def _box_reader(bboxx, pg):
        if isinstance(bboxx, dict):
            bboxx = bbox_dict_to_tuple(bboxx)

        paragraph = pg.crop(bboxx)
        print(paragraph.extract_text(x_tolerance=2))

    def group_lines_into_paragraphs(lines, pg, avg_spacing=None):

        def normalize_bbox(b):
            x0 = min(b["x0"], b["x1"])
            x1 = max(b["x0"], b["x1"])
            top = min(b["top"], b["bottom"])
            bottom = max(b["top"], b["bottom"])
            return {"x0": x0, "top": top, "x1": x1, "bottom": bottom}

        def _init_stats(lines):
            return {
                "spacing": avg_spacing,
                "x0": lines[0]["x0"],
                "x1": lines[0]["x1"],
                "size": size_window,
                "fontname": [lines[0]["fontname"]]
            }

        def _stats_new_paragraph(stats, curr):
            stats["x0"] = curr["x0"]
            stats["x1"] = curr["x1"]
            stats["size"].clear()
            stats["size"].append(curr["size"])
            stats["fontname"] = curr["fontname"]

        def _update_stats(stats, curr):
            margin_update_weight = 0.2
            stats["x0"] = margin_update_weight * curr["x0"] + (1 - margin_update_weight) * stats["x0"]
            stats["x1"] = margin_update_weight * curr["x1"] + (1 - margin_update_weight) * stats["x1"]
            stats["fontname"] = curr["fontname"]
            stats["size"].append(curr["size"])

        def _init_bbox(line: dict) -> dict:
            top = line["top"]
            size = line["size"]
            bottom = top + size * 1.2
            return {
                "x0": line["x0"],
                "top": top,
                "x1": line["x1"],
                "bottom": bottom,
            }

        def _update_box(box_bounds, curr):
            box_bounds["x0"] = min(box_bounds["x0"], curr["x0"])
            box_bounds["x1"] = max(box_bounds["x1"], curr["x1"])
            box_bounds["bottom"] = max(box_bounds["bottom"], curr["top"] + curr["size"] * 1.2)

        size_window = deque(maxlen=5)
        size_window.append(lines[0]["size"])

        stats = _init_stats(lines)
        box_bound = _init_bbox(lines[0])

        for prev, curr in pairwise(lines):
            score = score_evaluation(prev, curr, stats)

            if score > PARAGRAPH_BREAK_THRESHOLD:
                _stats_new_paragraph(stats, curr)
                boxx = normalize_bbox(box_bound)
                _box_reader(boxx, pg)
                box_bound = _init_bbox(curr)
            else:
                _update_stats(stats, curr)
                _update_box(box_bound, curr)

        boxx = normalize_bbox(box_bound)
        _box_reader(boxx, pg)

    with pdfplumber.open(pdf_path) as pdf:
        for pg in pdf.pages:
            lines = _group_chars_into_lines(pg.chars)
            avg_spacing = _def_lines_spacing(lines)
            group_lines_into_paragraphs(lines, pg, avg_spacing)


def ordered_text(pdf_path: str) -> str:
    def _separator(prev: dict, curr: dict) -> str:
        if abs(curr["top"] - prev["top"]) > 8:
            return "\n"
        if curr["x0"] - prev["x1"] > curr["size"] * 0.2:
            return " "
        return ""

    def _page_to_text(chars: list) -> str:
        if not chars:
            return ""
        return chars[0]["text"] + "".join(
            _separator(prev, curr) + curr["text"]
            for prev, curr in pairwise(chars)
        )

    with pdfplumber.open(pdf_path) as pdf:
        return "".join(_page_to_text(page.chars) for page in pdf.pages)


def standard_txt(pdf_path):
    load()
    pages_text = []

    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            collapsed = "".join(d["text"] for d in page.chars)

            chunk_size = 200
            chunks = [
                collapsed[i:i + chunk_size]
                for i in range(0, len(collapsed), chunk_size)
            ]

            reconstructed = [" ".join(segment(chunk)) for chunk in chunks]
            pages_text.append(" ".join(reconstructed))

    return "\n".join(pages_text)


def _coordinator_pattern_finder(pdf_path):
    with pdfplumber.open(pdf_path) as pdf:
        page_2 = pdf.pages[1]
        pg = page_2

        target_sx = "cer-"
        match_index_sx = 0
        for i in range(len(pg.chars)):
            caracter = pg.chars[i]["text"]

            if caracter == target_sx[match_index_sx]:
                match_index_sx += 1
                if match_index_sx == len(target_sx):
                    print("trovato sx")
                    print(pg.chars[i])
                    match_index_sx = 0
            else:
                match_index_sx = 1 if caracter == target_sx[0] else 0


def bbox_dict_to_tuple(box):
    return (box["x0"], box["top"], box["x1"], box["bottom"])


def _box_reader_global(pdf_path, bboxx):
    if isinstance(bboxx, dict):
        bboxx = bbox_dict_to_tuple(bboxx)

    with pdfplumber.open(pdf_path) as pdf:
        page_2 = pdf.pages[1]
        pg = page_2
        pg = pg.crop(bboxx)
        print(pg.extract_text(x_tolerance=2))

def ask_pdf_path() -> str:
    root = tk.Tk()
    root.withdraw()
    path = filedialog.askopenfilename(
        title="Seleziona il PDF",
        filetypes=[("PDF files", "*.pdf")]
    )
    return path

if __name__ == "__main__":
    path = ask_pdf_path()
    read_from_chunk_segmentation(path)


'''
POSSIBILI ESTENSIONI FUTURE:

1. PSW
# puoi mettere la psw, sarebbe figo metterlo nella UI
#To load a password-protected PDF, pass the password keyword argument, e.g., pdfplumber.open("file.pdf", password = "test").

2. SEGMENTAZIONE PDF
# Segmentarlo non usando regole ma "guardando gli spazzi bianchi"

3. UI

4. NON TESTO
elaborare immagini, tabelle, formule
'''