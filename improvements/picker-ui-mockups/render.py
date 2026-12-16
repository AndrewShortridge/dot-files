#!/usr/bin/env python3
"""Draws the picker UI plan as terminal-style PNG mockups, one per step.

A mockup is a grid of character cells in the terminal's own font
(JetBrainsMono Nerd Font Mono), with onedark's colours and the vault's real
nf-md glyphs, so it reads like a screenshot. Nothing here runs fzf.

usage: render.py <output directory>
"""

import os
import sys

from PIL import Image, ImageDraw, ImageFont

FONT_DIRECTORY = os.path.expanduser("~/.local/share/fonts")
FONT_SIZE = 18
FONTS = {
    style: ImageFont.truetype(f"{FONT_DIRECTORY}/JetBrainsMonoNerdFontMono-{name}.ttf", FONT_SIZE)
    for style, name in {"regular": "Regular", "bold": "Bold", "italic": "Italic"}.items()
}
CELL_WIDTH = FONTS["regular"].getlength("M")
ASCENT, DESCENT = FONTS["regular"].getmetrics()
CELL_HEIGHT = round(FONT_SIZE * 1.4)
BASELINE = (CELL_HEIGHT - (ASCENT + DESCENT)) / 2 + ASCENT
COLUMNS = 120

# onedark (onedarkpro's palette).
EDITOR_BACKGROUND = "#282c34"
FLOAT_BACKGROUND = "#21252b"
SELECTED_ROW = "#323842"
BORDER = "#5c6370"
GHOST_BORDER = "#3b4048"
RED, ORANGE, YELLOW, GREEN = "#e06c75", "#d19a66", "#e5c07b", "#98c379"
CYAN, BLUE, PURPLE = "#56b6c2", "#61afef", "#c678dd"
FOREGROUND, COMMENT, GRAY, FAINT = "#abb2bf", "#7f848e", "#5c6370", "#4b5263"

# name -> (foreground, font, background)
STYLES = {
    "fg": (FOREGROUND, "regular", None),
    "bold": ("#d7dae0", "bold", None),
    "muted": (COMMENT, "regular", None),
    "dim": (GRAY, "regular", None),
    "faint": (FAINT, "regular", None),
    "accent": (BLUE, "regular", None),
    "icon": (BLUE, "regular", None),
    "tag": (PURPLE, "regular", None),
    "ok": (GREEN, "regular", None),
    "warn": (YELLOW, "regular", None),
    "error": (RED, "regular", None),
    "info": (CYAN, "regular", None),
    "link": (CYAN, "regular", None),
    "match": (YELLOW, "bold", None),
    "key": (ORANGE, "bold", None),
    "danger_key": (RED, "bold", None),
    "h1": (RED, "bold", None),
    "h2": (ORANGE, "bold", None),
    "h3": (YELLOW, "bold", None),
    "alias": (FOREGROUND, "italic", None),
    "note": (YELLOW, "italic", None),
    "marker": (YELLOW, "bold", None),
    "pill": (EDITOR_BACKGROUND, "bold", BLUE),
    "tab": ("#d7dae0", "bold", "#3e4451"),
    "add": (GREEN, "regular", "#2a3a2e"),
    "delete": (RED, "regular", "#3f2a2e"),
    "cursor": (EDITOR_BACKGROUND, "bold", FOREGROUND),
}

GLYPH = {
    "prompt": "\uf105",
    "note": "\U000f09ee",
    "backlink": "\U000f0731",
    "forward": "\U000f0734",
    "tag": "\U000f0423",
    "expanded": "\U000f0140",
    "h1": "\U000f026b",
    "h2": "\U000f026c",
    "h3": "\U000f026d",
    "open": "\U000f0131",
    "done": "\U000f0135",
    "overdue": "\U000f0a31",
    "scheduled": "\U000f00f0",
    "day": "\U000f0b67",
    "flag": "\U000f023b",
    "highest": "\U000f013f",
    "high": "\U000f0143",
    "low": "\U000f0140",
    "lowest": "\U000f013c",
    "pin": "\U000f0403",
    "history": "\U000f02da",
    "search": "\U000f0349",
    "broken": "\U000f0338",
    "fix": "\U000f0068",
    "command": "\U000f097b",
    "link": "\U000f0339",
    "template": "\U000f0dc9",
    "filter": "\U000f0233",
}


def spans_of(parts):
    """Parts are strings (default style) or (text, style) pairs."""
    return [(part, "fg") if isinstance(part, str) else part for part in parts]


def length_of(parts):
    return sum(len(text) for text, _ in spans_of(parts))


def matched(text, query, base="fg"):
    """`text` as spans with the first occurrence of `query` highlighted."""
    start = text.lower().find(query.lower())
    if start < 0:
        return [(text, base)]
    end = start + len(query)
    return [(text[:start], base), (text[start:end], "match"), (text[end:], base)]


def hints(*pairs):
    """Key hints: the key in the key colour, its label muted."""
    parts = []
    for index, pair in enumerate(pairs):
        key, label = pair[0], pair[1]
        is_destructive = len(pair) > 2
        parts.append((("  " if index else "") + key, "danger_key" if is_destructive else "key"))
        parts.append((" " + label, "error" if is_destructive else "muted"))
    return parts


class Canvas:
    def __init__(self, rows):
        self.rows = rows
        size = (round(COLUMNS * CELL_WIDTH), rows * CELL_HEIGHT)
        self.image = Image.new("RGB", size, EDITOR_BACKGROUND)
        self.draw = ImageDraw.Draw(self.image)

    def fill(self, x, y, width, height, colour):
        box = [x * CELL_WIDTH, y * CELL_HEIGHT, (x + width) * CELL_WIDTH, (y + height) * CELL_HEIGHT]
        self.draw.rectangle(box, fill=colour)

    def put(self, x, y, *parts):
        """Writes the parts from column `x`; returns the column after them."""
        for text, style in spans_of(parts):
            colour, font, background = STYLES[style]
            assert x + len(text) <= COLUMNS and y < self.rows, (x, y, text)
            if background and text:
                self.fill(x, y, len(text), 1, background)
            for character in text:
                if character != " ":
                    position = (x * CELL_WIDTH, y * CELL_HEIGHT + BASELINE)
                    self.draw.text(position, character, font=FONTS[font], fill=colour, anchor="ls")
                x += 1
        return x

    def put_right(self, x_end, y, *parts):
        self.put(x_end - length_of(parts), y, *parts)

    def put_centred(self, x, width, y, *parts):
        self.put(x + (width - length_of(parts)) // 2, y, *parts)

    def box(self, x, y, width, height, title=None, colour=BORDER, background=FLOAT_BACKGROUND, title_style="bold"):
        """A rounded float whose border runs through the middle of its edge cells."""
        if background:
            self.fill(x, y, width, height, background)
        outline = [
            (x + 0.5) * CELL_WIDTH,
            (y + 0.5) * CELL_HEIGHT,
            (x + width - 0.5) * CELL_WIDTH,
            (y + height - 0.5) * CELL_HEIGHT,
        ]
        self.draw.rounded_rectangle(outline, radius=7, outline=colour, width=1)
        if title:
            parts = title if isinstance(title, list) else [(" " + title + " ", title_style)]
            start = x + (width - length_of(parts)) // 2
            self.fill(start, y, length_of(parts), 1, background or EDITOR_BACKGROUND)
            self.put(start, y, *parts)

    def rule(self, x, y, width, colour=BORDER):
        height = (y + 0.5) * CELL_HEIGHT
        self.draw.line([(x + 0.5) * CELL_WIDTH, height, (x + width - 0.5) * CELL_WIDTH, height], fill=colour)

    def mark(self, y):
        """The margin marker of a line this step adds or changes."""
        self.put(1, y, ("\u25b6", "marker"))

    def legend(self, y, *lines, heading="new in this step"):
        self.put(1, y, ("\u25b6", "marker"), (" " + heading, "note"))
        for index, line in enumerate(lines):
            self.put(3, y + 1 + index, ("\u2022 ", "dim"), *(line if isinstance(line, list) else [(line, "muted")]))

    def save(self, path):
        self.image.save(path)


def scene(rows, number, title, ideas, subtitle):
    canvas = Canvas(rows)
    after = canvas.put(1, 1, (f" Step {number} ", "pill"), ("  " + title, "bold"))
    assert after < COLUMNS - len(ideas) - 2
    canvas.put_right(COLUMNS - 2, 1, (ideas, "dim"))
    canvas.put(1, 2, (subtitle, "muted"))
    return canvas


def picker(canvas, x, y, width, height, title, query, info, rows, header=None, hints=None):
    """A list box: prompt line, rule, key-hint lines, optional header lines with a rule, rows.

    The key hints sit where picker_header.lua puts them: under the prompt, above the rows.
    """
    canvas.box(x, y, width, height, title)
    canvas.put(x + 2, y + 1, (GLYPH["prompt"] + " ", "accent"), *query)
    canvas.put_right(x + width - 2, y + 1, (info, "muted"))
    canvas.rule(x, y + 2, width)
    line = y + 3
    for parts, is_new in (hints or []) + (header or []):
        assert length_of(parts) + 4 <= width, (title, "header line too long", length_of(parts))
        canvas.put(x + 2, line, *parts)
        if is_new:
            canvas.mark(line)
        line += 1
    if header:
        canvas.rule(x, line, width)
        line += 1
    for row in rows:
        assert line < y + height - 1, (title, "too many rows")
        if row is not None:
            if row.get("selected"):
                canvas.fill(x + 1, line, width - 2, 1, SELECTED_ROW)
            right = row.get("right", [])
            assert 2 + length_of(row["left"]) + length_of(right) + 2 <= width, (title, row["left"])
            canvas.put(x + 2, line, *row["left"])
            canvas.put_right(x + width - 2, line, *right)
            if row.get("new"):
                canvas.mark(line)
        line += 1


def preview(canvas, x, y, width, height, title, lines):
    canvas.box(x, y, width, height, title)
    for index, parts in enumerate(lines):
        assert length_of(parts) + 4 <= width, (title, parts)
        canvas.put(x + 2, y + 1 + index, *parts)


def row(left, right=None, **flags):
    return dict(left=left, right=right or [], **flags)


LIST_X, LIST_WIDTH = 3, 62
PREVIEW_X, PREVIEW_WIDTH = 65, 52
FULL_WIDTH = 114

ROADMAP_PREVIEW = [
    [("# Roadmap 2027", "h1")],
    [],
    [("## Q1", "h2")],
    ["- ", ("[[Alpha launch]]", "link"), " ships Feb 3"],
    ["- Beta pilot"],
    [],
    [("## Q2", "h2")],
    ["- Pricing model review"],
    ["- ", ("[ ]", "muted"), " hire a second analyst"],
    [],
    [("## Risks", "h2")],
    ["- vendor SLA still unsigned"],
]

ALPHA_PREVIEW = [
    [("---", "dim")],
    [("type: ", "muted"), "project"],
    [("status: ", "muted"), ("active", "ok")],
    [("aliases: ", "muted"), "[Launch plan]"],
    [("tags: ", "muted"), ("[project/alpha, q1]", "tag")],
    [("---", "dim")],
    [("# Alpha launch", "h1")],
    [],
    ["Scope and budget for the"],
    ["February launch."],
    [],
    [("## Budget", "h2")],
    ["Total is 40k, see ", ("[[Q1 plan]]", "link"), "."],
]

STANDARD_KEYS = hints(("^s", "split"), ("^v", "vsplit"), ("^t", "tab"), ("^d/^u", "preview"))


def key_header(own_keys, standard_keys=STANDARD_KEYS, new=False):
    """The two hint lines of picker_header.lua: the picker's own keys, then the standard ones."""
    lines = [(own_keys, new)]
    if standard_keys:
        lines.append((standard_keys, False))
    return lines


OPEN_KEYS = key_header(hints(("\u23ce", "open")))


def type_cell(note_type, status, status_style, width):
    """A note's type, with its frontmatter status when it has one, padded to `width`."""
    parts = [(note_type, "muted")]
    if status:
        parts += [(" \u00b7 ", "dim"), (status, status_style)]
    assert length_of(parts) <= width, (note_type, status)
    return parts + [(" " * (width - length_of(parts)), "fg")]


def note_columns(note_type, status, status_style, count, age):
    """The right-hand columns of a note's picker row: Note type with status, backlink count, age."""
    return type_cell(note_type, status, status_style, 24) + [
        (count.rjust(3) + " " + GLYPH["backlink"], "muted"),
        (age.rjust(5), "dim"),
    ]


# =============================================================================
# Step 2: baseline fixes
# =============================================================================
def step_2(directory):
    canvas = scene(31, 2, "Baseline fixes", "re-audit: D3, D5-D7, D9, D10, D19 · route (a)", "No new UI: what is left for the same thing to look and behave the same in every picker.")
    label_x, text_x = 5, 24

    canvas.box(LIST_X, 4, FULL_WIDTH, 11, "Today")
    today = [
        ("task · pickers", [(GLYPH["open"], "fg"), (" " + GLYPH["flag"] + " 1", "error"), (" " + GLYPH["overdue"] + " 2026-12-01", "error"), ("  Projects/Alpha/", "dim"), "Notes.md", (":14:1:", "dim"), " Call the bank"]),
        ("task · timeline", ["    [ ] Call the bank  (P1)"]),
        ("task · kanban", ["Call the bank", ("  /  ", "muted"), "P1  2026-12-01", ("   three formatters, and dates written five ways", "muted")]),
        ("delete", [("^x", "danger_key"), (" presets   ", "muted"), ("^d", "danger_key"), (" search history, where it also pages the preview   ", "muted"), ("\u23ce", "danger_key"), (" saved searches", "muted")]),
        ("destructive", [("\u23ce", "danger_key"), (" remove tag", "error"), "   the hint is red, and Enter rewrites every note with the tag at once"]),
        ("grep pickers", ["the key header says ", ("^t", "key"), (" tab", "muted"), ", and ", ("^t", "key"), " sends the results to Trouble"]),
        ("preview", ["Related notes and Add #tag to have none; every other note row has one"]),
        ("counts", ["in the title, the header, the info line or the row, depending on the picker"]),
    ]
    for index, (label, parts) in enumerate(today):
        canvas.put(label_x, 6 + index, (label, "muted"))
        canvas.put(text_x, 6 + index, *parts)

    canvas.box(LIST_X, 16, FULL_WIDTH, 11, "After step 2")
    after = [
        ("task, everywhere", [(GLYPH["open"], "fg"), (" " + GLYPH["highest"], "error"), (" " + GLYPH["overdue"] + " overdue 12d", "error"), "   Call the bank", ("   Notes · Projects/Alpha/", "dim")]),
        ("", [(GLYPH["open"], "fg"), (" " + GLYPH["high"], "warn"), (" " + GLYPH["day"] + " Tue        ", "info"), "   Send revised budget", ("   Notes · Projects/Alpha/", "dim")]),
        ("", ["one formatter draws a task in the pickers, the kanban and the timeline"]),
        ("delete", [("^x", "danger_key"), (" delete", "error"), "   one key in every picker; ", ("^d", "key"), " only pages the preview"]),
        ("destructive", ["asks first:  Remove ", ("#project/alpha", "tag"), " from 12 notes?  ", ("y", "key"), (" yes  ", "muted"), ("n", "key"), (" no", "muted")]),
        ("grep pickers", [("^t", "key"), " opens a tab, as the header says and as in every other vault picker"]),
        ("preview", ["every picker row that stands for a note has a preview"]),
        ("counts", ["on the info line, next to the speed:  ", ("12/340  ·  23 matches in 9 notes  ·  14ms", "muted")]),
    ]
    for index, (label, parts) in enumerate(after):
        canvas.put(label_x, 18 + index, (label, "muted"))
        canvas.put(text_x, 18 + index, *parts)
        canvas.mark(18 + index)

    canvas.legend(28, "already done by the parallel session: every picker has actions and key hints, the Tag tree folds", [("the task wording, the delete key and which actions ask are proposals; each is a decision", "note")])
    canvas.save(f"{directory}/step-02-baseline-fixes.png")


# =============================================================================
# Step 1: the adapter, row kinds and the action registry
# =============================================================================
def step_1(directory):
    canvas = scene(35, 1, "The adapter, row kinds and the action registry", "A5 · cross-cutting: snacks, beyond, others", "Nothing visible changes. Every picker opens through one module; actions are declared once per row kind.")

    canvas.box(LIST_X, 4, FULL_WIDTH, 13, "A picker row is cells plus hidden fields")
    canvas.put(5, 6, ("on screen", "muted"))
    canvas.fill(18, 6, 90, 1, SELECTED_ROW)
    canvas.put(19, 6, (GLYPH["note"], "icon"), " Alpha launch", ("   Projects/Alpha/", "dim"))
    canvas.put_right(107, 6, *note_columns("project", "Active", "ok", "12", "2d"))
    canvas.put(5, 8, ("cell".ljust(13), "dim"), ("text".ljust(31), "dim"), ("colour role".ljust(15), "dim"), ("searched".ljust(12), "dim"), ("drops out when", "dim"))
    cells = [
        ("icon", "nf-md-file_document_outline", "icon", "no", "never"),
        ("name", "Alpha launch", "file", "yes", "never; cut with … past a maximum"),
        ("folder", "Projects/Alpha/", "dir", "yes", "never; cut from the left"),
        ("type", "project · Active", "muted + status", "yes", "the list is narrow"),
        ("links", "12 backlinks", "muted", "no", "the list is narrow"),
        ("age", "2d", "muted", "no", "the list is narrow"),
    ]
    for index, (cell, text, role, searched, drops) in enumerate(cells):
        canvas.put(5, 9 + index, (cell.ljust(13), "accent"), text.ljust(31), (role.ljust(15), "tag"), (searched.ljust(12), "muted"), (drops, "muted"))
        canvas.mark(9 + index)
    canvas.put(5, 15, ("hidden", "muted"), ("   kind = ", "dim"), ("note", "ok"), ("   path = ", "dim"), "Projects/Alpha/Alpha launch.md", ("   line = ", "dim"), "1")
    canvas.mark(15)

    canvas.box(LIST_X, 18, FULL_WIDTH, 8, "Actions are declared once per row kind")
    registry = [
        ("note", [("\u23ce", "open"), ("^s ^v ^t", "split/tab"), ("^l", "insert [[link]]"), ("^y", "yank link"), ("M-p", "pin"), ("M-n", "rename")]),
        ("task", [("\u23ce", "open at task"), ("M-t", "set state"), ("^l", "insert link to task")]),
        ("tag", [("\u23ce", "notes with this tag"), ("M-n", "rename tag"), ("M-c", "fold / unfold")]),
        ("link", [("\u23ce", "open the source line"), ("^r", "repair"), ("M-a", "repair all", "destructive")]),
        ("command", [("\u23ce", "run")]),
    ]
    for index, (row_type, actions) in enumerate(registry):
        canvas.put(5, 20 + index, (row_type.ljust(10), "ok"), *hints(*actions))
        canvas.mark(20 + index)

    canvas.put(5, 27, ("one door  ", "muted"), ("andrew.vault.picker", "bold"), (" takes in picker_rows, picker_header, picker_jump, picker_speed, engine.vault_fzf_*", "muted"))
    canvas.put(5, 28, ("          28 vault modules name fzf-lua today; after this step, one", "muted"))
    canvas.mark(27)
    canvas.put(5, 30, ("read by   ", "muted"), ("key header", "bold"), (" (step 3, built)   ", "muted"), ("action menu", "bold"), (" (step 7)   ", "muted"), ("help view", "bold"))
    canvas.legend(32, "the same description renders to ANSI for fzf today, and could feed snacks or the floats later", [("^x ^l ^r ^o ^y, M-a and M-c are decided; the other Alt keys are placeholders from the free letters", "note")])
    canvas.save(f"{directory}/step-01-adapter-and-row-kinds.png")


# =============================================================================
# Step 3: key hints (built by the parallel session)
# =============================================================================
def step_3(directory):
    canvas = scene(31, 3, "Key hints (built)", "fzf-12 · beyond-2 · picker_header.lua", "Built by the parallel session: two lines under the prompt, read from the keys the picker binds.")
    rows = [
        row([(GLYPH["history"], "icon"), ("  Log/", "dim"), "2026-11-27.md"], selected=True),
        row([(GLYPH["history"], "icon"), ("  Projects/Alpha/", "dim"), "Alpha launch.md"]),
        row([(GLYPH["history"], "icon"), ("  Areas/Work/", "dim"), "Roadmap.md"]),
        row([(GLYPH["note"], "icon"), ("  Areas/Health/", "dim"), "Sleep.md"]),
        row([(GLYPH["note"], "icon"), ("  Meetings/", "dim"), "2026-11-20 sync.md"]),
        row([(GLYPH["note"], "icon"), ("  People/", "dim"), "Dana Heuze.md"]),
        row([(GLYPH["note"], "icon"), ("  Resources/", "dim"), "Pricing model.md"]),
    ]
    picker(canvas, LIST_X, 4, LIST_WIDTH, 16, "Vault files", [], "205/205  ·  42 in history  ·  9ms", rows, hints=OPEN_KEYS)
    preview(canvas, PREVIEW_X, 4, PREVIEW_WIDTH, 16, "2026-11-27.md", [
        [("# Friday 27 November", "h1")],
        [],
        [("## Log", "h2")],
        ["- call with Dana about ", ("[[Alpha launch]]", "link")],
        ["- ", ("[ ]", "muted"), " review ", ("[[Alpha launch]]", "link"), " budget"],
        ["- ", ("[x]", "ok"), (" book kickoff room", "muted")],
        [],
        [("## Notes", "h2")],
        ["Vendor asked for the SLA draft by Monday."],
    ])

    canvas.put(LIST_X, 21, ("line 1 in other pickers, as bound today:", "muted"))
    variants = [
        ("Auto-link buffer", hints(("\u23ce", "open"), ("^w", "link"), ("^a", "link all", "destructive"))),
        ("Search history", hints(("\u23ce", "run"), ("^d", "delete", "destructive"))),
        ("Tag tree", hints(("\u23ce", "search tag"), ("^e", "fold/unfold"))),
    ]
    for index, (label, parts) in enumerate(variants):
        canvas.put(5, 22 + index, (label.ljust(18), "dim"))
        canvas.fill(23, 22 + index, 60, 1, FLOAT_BACKGROUND)
        canvas.put(24, 22 + index, *parts)

    canvas.legend(26, "line 1: what Enter does, then the picker's own keys; destructive ones last, in the error colour", "line 2: split, vsplit and tab, preview paging when there is a preview, select when marking is on", "read from the picker's own action table, so a hint cannot name a key that is not bound", heading="already built")
    canvas.save(f"{directory}/step-03-key-hints.png")


# =============================================================================
# Step 4: better note rows
# =============================================================================
def step_4(directory):
    canvas = scene(27, 4, "Better note rows", "notes-2 · telescope-3 · route (a)", "The Note name first, an extra row per alias, and what the index already knows in columns on the right.")
    list_width, preview_x = 78, 81
    query = "lau"

    def note(title, folder, columns, glyph="note", **flags):
        return row([(GLYPH[glyph], "icon"), " ", *matched(title.ljust(22), query), (folder, "dim")], columns, new=True, **flags)

    rows = [
        note("Alpha launch", "Projects/Alpha/", note_columns("project", "Active", "ok", "12", "2d"), selected=True),
        row([(GLYPH["link"], "muted"), " ", *matched("Launch plan".ljust(22), query, "alias"), ("= Alpha launch", "dim")], note_columns("project", "Active", "ok", "12", "2d"), new=True),
        note("Launch checklist", "Projects/Alpha/", note_columns("methodology", "Planning", "warn", "3", "5d")),
        note("Product launch retro", "Meetings/", note_columns("meeting", "", "muted", "1", "3w")),
        note("Soft launch notes", "Inbox/", note_columns("", "", "muted", "0", "4mo")),
    ]
    picker(canvas, LIST_X, 4, list_width, 16, "Vault notes", [(query, "fg")], "5/205  ·  8ms", rows, hints=OPEN_KEYS)
    preview(canvas, preview_x, 4, COLUMNS - 2 - preview_x, 16, "Alpha launch", ALPHA_PREVIEW)

    canvas.legend(21, "the Note name leads and is what the query matches; the folder follows, dimmed, without .md", "an alias gets a row of its own; choosing it with ^l inserts [[Alpha launch|Launch plan]]", "Note type (with status when the note has one), backlink count and age come from the index", "tags are not on the row: they go in the preview's title line (step 9)", "today every note row is icon + path, and none of this is shown")
    canvas.save(f"{directory}/step-04-note-rows.png")


# =============================================================================
# Step 5: trees that stay trees
# =============================================================================
def step_5(directory):
    canvas = scene(27, 5, "Trees that stay trees", "fzf-1 · others-1 · beyond-9 · route (a)", "Typing no longer flattens a hierarchy: rows that do not match stay where they are, dimmed.")
    half = 56

    def heading(level, text, line_number, is_match, selected=False):
        indent = "  " * (level - 1)
        if is_match:
            left = [(indent + GLYPH[f"h{level}"] + " ", f"h{level}"), *matched(text, "risk", f"h{level}")]
        else:
            left = [(indent + GLYPH[f"h{level}"] + " " + text, "faint")]
        return row(left, [(str(line_number), "muted" if is_match else "faint")], new=not is_match, selected=selected)

    outline = [
        heading(1, "Project Alpha", 1, False),
        heading(2, "Goals", 5, False),
        heading(2, "Risks", 12, True),
        heading(3, "Vendor risk", 14, True, selected=True),
        heading(3, "Timeline", 21, False),
        heading(2, "Decisions", 30, False),
        heading(3, "2026-11-02 risk review", 33, True),
        heading(2, "Notes", 41, False),
    ]
    tree_keys = key_header(hints(("\u23ce", "jump"), ("^n/^p", "next match"), ("M-r", "filter instead")), hints(("^s", "split"), ("^v", "vsplit"), ("^t", "tab")))
    picker(canvas, LIST_X, 4, half, 16, "Outline", [("risk", "fg")], "3/8  ·  2ms", outline, hints=tree_keys)

    def tag(depth, name, count, is_match, has_children=False, selected=False):
        glyph = GLYPH["expanded"] if has_children else GLYPH["tag"]
        indent = "  " * depth
        if is_match:
            left = [(indent + glyph + " ", "muted" if has_children else "tag"), *matched(name, "alpha", "tag"), ("  " + count, "muted")]
        else:
            left = [(indent + glyph + " " + name + "  " + count, "faint")]
        return row(left, new=not is_match, selected=selected)

    tags = [
        tag(0, "project", "(3/12)", False, has_children=True),
        tag(1, "alpha", "(5)", True, selected=True),
        tag(1, "beta", "(4)", False),
        tag(0, "area", "(0/9)", False, has_children=True),
        tag(1, "work", "(1/6)", False, has_children=True),
        tag(2, "alpha-team", "(2)", True),
        tag(1, "health", "(3)", False),
        tag(0, "meeting", "(7)", False),
    ]
    tag_keys = key_header(hints(("\u23ce", "search tag"), ("M-c", "fold"), ("^n/^p", "next match"), ("M-r", "filter")), None)
    picker(canvas, LIST_X + half + 2, 4, half, 16, "Tag tree", [("alpha", "fg")], "2/8  ·  1ms", tags, hints=tag_keys)

    canvas.legend(21, "a match keeps its parents in view: Vendor risk under Risks, #alpha under #project", "the cursor goes to the best match as you type; ^n / ^p step between matches only", "M-r switches to ordinary filtering and back (fzf's raw mode, 0.66)", "on by default in Outline and Tag tree; the command palette stays a filter")
    canvas.save(f"{directory}/step-05-trees.png")


# =============================================================================
# Step 6: two-line rows
# =============================================================================
BACKLINK_QUERY = ""


def backlink_rows(new, selected_index=0):
    """Two-line backlink rows: the linking note, then the linking line."""
    entries = [
        ("Roadmap", "Areas/Work/", ("project", "Active", "ok"), "3w", "31", ["Q1: ", ("[[Alpha launch]]", "link"), ", Beta pilot"]),
        ("2026-11-27", "Log/", ("log", "", "muted"), "1d", " 4", ["- ", ("[ ]", "fg"), " review ", ("[[Alpha launch]]", "link"), " budget"]),
        ("2026-11-20 sync", "Meetings/", ("meeting", "", "muted"), "8d", " 8", ["owner of ", ("[[Alpha launch]]", "link"), " is Dana"]),
        ("Pricing model", "Resources/", ("methodology", "Draft", "warn"), "5mo", "17", ["assumes the ", ("[[Alpha launch]]", "link"), " date holds"]),
    ]
    rows = []
    for index, (title, folder, status, age, line_number, context) in enumerate(entries):
        is_selected = index == selected_index
        rows.append(row([(GLYPH["backlink"], "icon"), " " + title.ljust(18), (folder, "dim")], type_cell(*status, 19) + [(age.rjust(4), "dim")], selected=is_selected))
        dimmed = [(text, "muted") if isinstance(text, str) else (text[0], "muted" if text[1] == "fg" else text[1]) for text in context]
        rows.append(row([("    " + line_number + "  ", "dim"), *dimmed], selected=is_selected, new=new))
        rows.append(None)
    return rows[:-1]


def step_6(directory):
    canvas = scene(28, 6, "Two-line rows where context matters", "fzf-2 · others-14 · route (a)", "Backlinks, Heading backlinks and Unlinked mentions: the note on the first line, the line that matters under it.")
    picker(canvas, LIST_X, 4, LIST_WIDTH, 18, "Backlinks to Alpha launch", [], "4/4  ·  in 4 notes  ·  6ms", backlink_rows(new=True), hints=OPEN_KEYS)
    preview(canvas, PREVIEW_X, 4, PREVIEW_WIDTH, 18, "Roadmap.md", ROADMAP_PREVIEW)
    canvas.legend(23, "one item is two lines and is selected as a block; a blank line separates items (fzf --gap, no gap line)", "today the same row is one long line: icon, path:line:col:, then the text, cut at the box edge", "and repeated: three links from one note give twelve rows today; here each link is one item", "search keeps a header row per note; tasks, note pickers and tags stay one line per row")
    canvas.save(f"{directory}/step-06-two-line-rows.png")


# =============================================================================
# Step 7: act from the picker
# =============================================================================
def step_7(directory):
    canvas = scene(29, 7, "Act from the picker", "notes-1 · beyond-1 · others-4 · route (a) / (b)", "The typed query can become a note, and one key lists everything that can be done with the row.")
    half = 56
    empty = [
        row([("no note matches", "muted")]),
        None,
        row([(GLYPH["template"], "ok"), " New note ", ("\"virial expansion\"", "bold"), (" from a template ...", "fg")], selected=True, new=True),
        row([(GLYPH["pin"], "icon"), " Capture ", ("\"virial expansion\"", "bold"), " to Inbox"], new=True),
        row([(GLYPH["search"], "icon"), " Search the vault for ", ("\"virial expansion\"", "bold")], new=True),
    ]
    create_keys = key_header(hints(("\u23ce", "choose a template"), ("^l", "create and link")), None, new=True)
    picker(canvas, LIST_X, 4, half, 18, "Vault notes", [("virial expansion", "fg")], "0/205  ·  7ms", empty, hints=create_keys)

    right_x = LIST_X + half + 2
    rows = [
        row([(GLYPH["note"], "icon"), " ", *matched("Alpha launch".ljust(20), "alpha"), ("Projects/Alpha/", "dim")], selected=True),
        row([(GLYPH["note"], "icon"), " ", *matched("Alpha budget".ljust(20), "alpha"), ("Projects/Alpha/", "dim")]),
        row([(GLYPH["note"], "icon"), " ", *matched("Alpha kickoff".ljust(20), "alpha"), ("Meetings/", "dim")]),
    ]
    picker(canvas, right_x, 4, half, 18, "Vault notes", [("alpha", "fg")], "3/205  ·  7ms", rows, hints=key_header(hints(("\u23ce", "open"), ("^l", "link"), ("^y", "yank"), ("^o", "actions")), hints(("^s", "split"), ("^v", "vsplit"), ("^t", "tab"), ("^d/^u", "preview")), new=True))
    menu_x, menu_y, menu_width = right_x + 5, 9, 48
    actions = [
        ("\u23ce", "Open"),
        ("^l", "Insert [[Alpha launch]] at the cursor"),
        ("^y", "Yank [[Alpha launch]]"),
        ("M-p", "Pin"),
        ("M-n", "Rename ..."),
        ("M-e", "Edit frontmatter"),
        ("M-i", "Backlinks of this note"),
        ("", "Forward links of this note"),
    ]
    canvas.box(menu_x, menu_y, menu_width, len(actions) + 2, [(" Alpha launch ", "bold"), ("· note ", "muted")], colour=BLUE, background="#1b1f25")
    for index, (key, label) in enumerate(actions):
        if index == 1:
            canvas.fill(menu_x + 1, menu_y + 1 + index, menu_width - 2, 1, SELECTED_ROW)
        canvas.put(menu_x + 2, menu_y + 1 + index, (str(index + 1) + "  ", "key"), label)
        canvas.put_right(menu_x + menu_width - 2, menu_y + 1 + index, (key, "dim"))

    canvas.legend(23, "left: nothing matches, so the list offers the vault's three ways on: a template gets the query as its title", "right: ^o opens the actions of the focused row's kind in a small menu over the picker; a digit picks", "the picker stays open under it, with its query, cursor and marks; each row shows its direct key, dimmed", "today a note picker can only open, split, vsplit or tab; pin, rename and insert-link are commands elsewhere")
    canvas.save(f"{directory}/step-07-act-from-the-picker.png")


# =============================================================================
# Step 8: sibling sources as tabs
# =============================================================================
def tab_strip():
    return [
        (" Backlinks 4 ", "tab"),
        ("   Forward links 9", "fg"),
        ("   Unlinked 5", "fg"),
        ("   Related 0", "faint"),
    ]


def step_8(directory):
    canvas = scene(30, 8, "Sibling sources as tabs", "telescope-1 · others-6 · beyond-10 · route (a) / (b)", "Four pickers about the same note become one window; a key moves between them and the query stays.")
    source_keys = key_header(hints(("\u23ce", "open"), ("^l", "link"), ("^o", "actions"), ("M-.", "next source"), ("M-,", "back")), new=True)
    tab_rows = backlink_rows(new=False)
    tab_rows[2] = row([], selected=True)
    picker(canvas, LIST_X, 4, LIST_WIDTH, 20, "Links of Alpha launch · Backlinks", [], "4/4  ·  in 4 notes  ·  6ms", tab_rows, header=[(tab_strip(), True)], hints=source_keys)
    preview(canvas, PREVIEW_X, 4, PREVIEW_WIDTH, 20, "Roadmap.md", ROADMAP_PREVIEW)
    canvas.legend(25, "the strip shows each source with its count; a source with no rows is dimmed", "switching reloads the list in place, so what was typed keeps filtering the next source", "fzf has one gap for the whole window: here the blank line is part of the item, so the focus band is three lines", "the other sets: Vault files | Recent | Pinned,   Vault tags | Tag tree,   the task lists")
    canvas.save(f"{directory}/step-08-tabs.png")


# =============================================================================
# Step 9: preview that informs
# =============================================================================
def step_9(directory):
    canvas = scene(33, 9, "Preview that informs", "telescope-5 · fzf-4 · snacks-8 · selection-9 · route (b)", "The preview title states facts about the focused note; a picker that edits shows the edit.")
    picker(canvas, LIST_X, 4, LIST_WIDTH, 12, "Links of Alpha launch", [], "4/4  ·  6ms", backlink_rows(new=False)[:5], header=[(tab_strip(), False)])
    fact_line = [(" Roadmap 2027 ", "bold"), ("· ", "dim"), ("#roadmap #q1 ", "tag"), ("· ", "dim"), ("3 open tasks ", "warn")]
    preview(canvas, PREVIEW_X, 4, PREVIEW_WIDTH, 12, fact_line, ROADMAP_PREVIEW[:9])
    canvas.mark(4)

    repair = [
        row([(GLYPH["broken"], "error"), ("  Log/", "dim"), "2026-11-20.md", (":8  ", "dim"), ("[[Grove]]", "error"), ("  " + GLYPH["fix"] + " ", "ok"), ("Groove", "ok")], selected=True),
        row([(GLYPH["broken"], "error"), ("  Projects/Alpha/", "dim"), "Notes.md", (":12  ", "dim"), ("[[Q1 plans]]", "error"), ("  " + GLYPH["fix"] + " ", "ok"), ("Q1 plan", "ok")]),
        row([(GLYPH["broken"], "error"), ("  People/", "dim"), "Dana Heuze.md", (":3  ", "dim"), ("[[Finance team]]", "error"), ("  no candidate", "muted")]),
    ]
    repair_keys = key_header(hints(("\u23ce", "open"), ("^r", "repair"), ("M-a", "repair all 2", "destructive")))
    picker(canvas, LIST_X, 17, LIST_WIDTH, 11, "Link repair", [], "3/3  ·  2 auto-fixable  ·  11ms", repair, hints=repair_keys)
    diff = [
        [("  7  ", "dim"), ("## Log", "muted")],
        [("  8 -", "error"), ("Talked about [[Grove]] and the launch", "delete")],
        [("  8 +", "ok"), ("Talked about [[Groove]] and the launch", "add")],
        [("  9  ", "dim"), ("- [ ] send the SLA draft", "muted")],
    ]
    preview(canvas, PREVIEW_X, 17, PREVIEW_WIDTH, 11, [(" what ^r will write ", "bold"), ("· Log/2026-11-20.md ", "muted")], diff)
    canvas.mark(17)

    canvas.legend(29, "top: the preview's title is the Note title (it differs from the name here), tags and open tasks", "     the body starts below the frontmatter; nothing in the title repeats the row", "bottom: Link repair and Unlinked mentions preview the changed line; the tag pickers list the notes affected")
    canvas.save(f"{directory}/step-09-preview.png")


# =============================================================================
# Step 10: small menus for small choices
# =============================================================================
def step_10(directory):
    canvas = scene(29, 10, "Small menus for small choices", "selection-6 · telescope-6 · notes-18 · route (c)", "Two to nine options open at the cursor, sized to their content, each chosen with one key.")
    buffer_lines = [
        [("---", "dim")],
        [("type: ", "muted"), "daily"],
        [("---", "dim")],
        [("# Friday 20 November", "h1")],
        [],
        [("## Log", "h2")],
        ["Call with Dana at 10."],
        ["Talked about ", ("[[", "error"), ("G", "cursor"), ("rove]]", "error"), " and the launch."],
        ["- ", ("[ ]", "muted"), " send the SLA draft"],
        [],
        [],
        [],
        [],
        [],
        [],
        [],
        [("## Notes", "h2")],
        ["Vendor asked for the draft by Monday."],
    ]
    for index, parts in enumerate(buffer_lines):
        canvas.put(4, 5 + index, (str(index + 1).rjust(3) + "  ", "faint"), *parts)

    ghost_x, ghost_y, ghost_width, ghost_height = 14, 4, 96, 20
    canvas.box(ghost_x, ghost_y, ghost_width, ghost_height, colour=GHOST_BORDER, background=None)
    canvas.put(ghost_x + ghost_width - 44, ghost_y + ghost_height - 2, ("today: the same choice opens here (80% x 80%)", "faint"))

    menu_x, menu_y = 22, 13
    options = [("1", "Groove", "the closest note"), ("2", "Grove Notes", ""), ("3", "New note \"Grove\" ...", "from a template"), ("4", "Remove the link", "keeps the text")]
    canvas.box(menu_x, menu_y, 46, len(options) + 2, [(" Fix ", "bold"), ("[[Grove]] ", "error")], colour=BLUE, background="#1b1f25")
    for index, (key, label, hint) in enumerate(options):
        if index == 0:
            canvas.fill(menu_x + 1, menu_y + 1 + index, 44, 1, SELECTED_ROW)
        canvas.put(menu_x + 2, menu_y + 1 + index, (key, "key"), "  " + label.ljust(22), (hint, "dim"))
        canvas.mark(menu_y + 1 + index)

    confirm_x, confirm_y = 72, 8
    canvas.put(confirm_x, confirm_y - 1, ("a confirmation takes the same shape:", "dim"))
    canvas.box(confirm_x, confirm_y, 36, 4, [(" Remove ", "bold"), ("#project/alpha ", "tag")], colour=BLUE, background="#1b1f25")
    canvas.put(confirm_x + 2, confirm_y + 1, ("from 12 notes?", "muted"))
    canvas.put(confirm_x + 2, confirm_y + 2, ("y", "key"), "  Yes      ", ("n", "key"), "  No")

    canvas.legend(24, "the menu sits under the link it is about; a digit picks at once, there is no filter line", "2 to 9 fixed options get this menu; yes/no is one key; longer or open lists stay fuzzy", "a choice among notes (\"Insert block reference in\") uses the note finder")
    canvas.save(f"{directory}/step-10-small-menus.png")


# =============================================================================
# Step 11: search composer
# =============================================================================
def step_11(directory):
    canvas = scene(32, 11, "Search composer (not planned)", "selection-1 · beyond-18 · route (d)", "Left out until the search language is fixed (roadmap program 9). Filters as switches, the count updating, then run.")
    x, y, width, height = 20, 4, 80, 22
    canvas.box(x, y, width, height, "Vault search", colour=BLUE)
    canvas.put(x + 3, y + 2, ("Query    ", "muted"), ("budget", "bold"), ("\u2588", "fg"))
    canvas.put_right(x + width - 3, y + 2, ("23 matches in 9 notes  ·  14ms", "muted"))
    canvas.rule(x, y + 3, width, colour=GRAY)

    canvas.put(x + 3, y + 5, ("Filters", "h2"))
    filters = [
        ("-t", "tag", "#project/alpha", "tag"),
        ("-y", "type", "meeting, project", "ok"),
        ("-s", "status", "any", "faint"),
        ("-d", "date", "this week", "ok"),
        ("-p", "path", "any", "faint"),
    ]
    for index, (key, name, value, style) in enumerate(filters):
        canvas.put(x + 4, y + 6 + index, (key, "key"), ("  " + name.ljust(10), "fg" if style != "faint" else "muted"), (value, style))
        canvas.mark(y + 6 + index)

    canvas.put(x + 44, y + 5, ("Switches", "h2"))
    switches = [("-c", "case sensitive", False), ("-w", "whole word", True), ("-x", "regex", False), ("-k", "tasks only", False), ("-g", "group by note", True)]
    for index, (key, name, is_on) in enumerate(switches):
        canvas.put(x + 45, y + 6 + index, (key, "key"), ("  " + name.ljust(18), "fg" if is_on else "muted"), ("on" if is_on else "off", "ok" if is_on else "faint"))

    canvas.put(x + 3, y + 12, ("Scope", "h2"))
    canvas.put(x + 4, y + 13, ("-a", "key"), ("  All notes   ", "bold"), ("-n", "key"), ("  This note   ", "muted"), ("-l", "key"), ("  Linked from this note   ", "muted"), ("-f", "key"), ("  Folder ...", "muted"))

    canvas.put(x + 3, y + 15, ("Run", "h2"))
    canvas.put(x + 4, y + 16, *hints(("\u23ce", "search"), ("S", "save this search"), ("H", "history"), ("?", "query language"), ("q", "close")))
    canvas.rule(x, y + 18, width, colour=GRAY)
    canvas.put(x + 3, y + 19, ("as a query   ", "muted"), ("budget tag:project/alpha type:meeting,project date:this-week", "fg"))
    canvas.put(x + 3, y + 20, ("             ", "muted"), ("the typed query language stays; the switches write it", "dim"))
    canvas.mark(y + 19)

    canvas.legend(27, "a key toggles a switch or opens a small menu for its value (step 10); set values are coloured", "replaces the chain of prompts: scope, then note type, then the query", "the same shape suits the task filters of the kanban and timeline")
    canvas.save(f"{directory}/step-11-search-composer.png")


def main():
    directory = sys.argv[1]
    os.makedirs(directory, exist_ok=True)
    failures = 0
    for step in (step_1, step_2, step_3, step_4, step_5, step_6, step_7, step_8, step_9, step_10, step_11):
        try:
            step(directory)
        except AssertionError as error:
            failures += 1
            print(f"{step.__name__}: {error}")
    if failures:
        sys.exit(1)
    print(f"cell {CELL_WIDTH:.2f} x {CELL_HEIGHT}px")


if __name__ == "__main__":
    main()
