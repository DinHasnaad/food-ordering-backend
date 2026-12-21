# chunker.py (RAG step R1)
# Splits the policy documents in the knowledge/ folder into small pieces ("chunks").
# Why: the AI model gets only the few pieces that match a question, not every document.
# Small pieces = a closer match and fewer words sent to the model (cheaper and faster).
#
# Each document is Markdown:  "# Title", then sections that start with "## Heading".
# Rule 1: one chunk per "## " section (our sections are short, so each one is one idea)
# Rule 2: a section longer than MAX_CHARS is split at sentence ends into several chunks
# Rule 3: every chunk starts with "Title > Heading:" so it still makes sense on its own
#         (e.g. "Cancelling an order and refunds > How refunds work: Refunds always go...")
# Rule 4: empty sections are skipped

from dataclasses import dataclass
from pathlib import Path

MAX_CHARS = 500   # about 80-100 words per chunk

# The knowledge/ folder at the top of the backend project (next to app/)
KNOWLEDGE_FOLDER = Path(__file__).resolve().parents[2] / "knowledge"


# One piece of a document. @dataclass writes __init__ for us (source=..., heading=..., text=...).
@dataclass
class Chunk:
    source: str     # the file it came from, e.g. "allergies.md" (shown as the answer's source)
    heading: str    # the "## " heading, e.g. "Cross contamination"
    text: str       # what gets embedded and sent to the model


# Rule 2: cut a long text into parts of at most max_chars, only at the end of a sentence
def split_long_text(text: str, max_chars: int = MAX_CHARS) -> list[str]:
    # ". " marks a sentence end; put the full stop back on each sentence after splitting
    sentences = [s.strip() for s in text.split(". ") if s.strip()]
    sentences = [s if s.endswith(".") else s + "." for s in sentences]
    parts, current = [], ""
    for sentence in sentences:
        # Adding this sentence would make the part too long -> start a new part
        if current and len(current) + 1 + len(sentence) > max_chars:
            parts.append(current)
            current = sentence
        else:
            current = f"{current} {sentence}".strip()
    if current:
        parts.append(current)
    return parts


# Turn one Markdown document into chunks (Rules 1-4)
def chunk_document(markdown: str, source: str, max_chars: int = MAX_CHARS) -> list[Chunk]:
    title = source        # used until the "# " line is found
    sections = []         # [heading, list of text lines] for each "## " section
    for line in markdown.splitlines():
        if line.startswith("## "):
            sections.append([line[3:].strip(), []])          # a new section begins
        elif line.startswith("# "):
            title = line[2:].strip()
        elif sections:
            sections[-1][1].append(line.strip())              # text belongs to the last section

    chunks = []
    for heading, lines in sections:
        body = " ".join(line for line in lines if line)       # join the lines into one paragraph
        if not body:                                           # Rule 4
            continue
        for part in split_long_text(body, max_chars):          # Rules 1 + 2
            chunks.append(Chunk(source=source, heading=heading,
                                text=f"{title} > {heading}: {part}"))   # Rule 3
    return chunks


# Every .md file in the knowledge folder, as one list of chunks (sorted by file name,
# so the result is the same every time)
def chunk_folder(folder: Path = KNOWLEDGE_FOLDER) -> list[Chunk]:
    chunks = []
    for path in sorted(folder.glob("*.md")):
        chunks.extend(chunk_document(path.read_text(encoding="utf-8"), path.name))
    return chunks
