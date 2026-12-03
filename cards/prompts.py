_TEXT_ITEM = {
    "type": "object",
    "properties": {"text": {"type": "string"}, "source_page": {"type": ["integer", "null"]}},
    "required": ["text"],
}

CARD_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "array", "items": _TEXT_ITEM},
        "motivation": {"type": "array", "items": _TEXT_ITEM},
        "components": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "description": {"type": "string"},
                    "input_shape": {"type": "string"},
                    "output_shape": {"type": "string"},
                    "source_page": {"type": ["integer", "null"]},
                },
                "required": ["name", "description"],
            },
        },
        "results_tables": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "caption": {"type": "string"},
                    "columns": {"type": "array", "items": {"type": "string"}},
                    "rows": {"type": "array", "items": {"type": "array", "items": {"type": "string"}}},
                    "source_page": {"type": ["integer", "null"]},
                },
                "required": ["caption", "columns", "rows"],
            },
        },
        "metrics": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "higher_is_better": {"type": ["boolean", "null"]},
                    "explanation": {"type": "string"},
                    "source_page": {"type": ["integer", "null"]},
                },
                "required": ["name", "explanation"],
            },
        },
        "analysis": {"type": "array", "items": _TEXT_ITEM},
        "overview": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "heading": {"type": "string"},
                    "paragraphs": {"type": "array", "items": _TEXT_ITEM},
                },
                "required": ["heading", "paragraphs"],
            },
        },
    },
    "required": ["summary", "motivation", "components", "results_tables", "metrics", "analysis"],
}

CARD_PROMPT = """You are building a paper card for a reader who must decide quickly whether this paper is worth more time.
The full text of the paper follows, with a [page N] marker before each page.

Return JSON with:
- summary: 3 to 5 short sentences saying what the paper does and finds.
- motivation: 1 to 3 sentences on the problem it addresses and why earlier methods fall short.
- components: the main building blocks of the method, in data-flow order. For each give the input_shape and output_shape
  as tensor shapes in symbolic form (for example "B x N x d_model", with d_model = 512 if the paper states it).
  Leave a shape empty if the paper does not state or imply it. Never guess numbers.
- results_tables: the main results tables, copied exactly (caption, column headers, rows as strings).
- metrics: each metric used in those tables: what it measures, and whether higher is better (null if unclear).
- analysis: 2 to 4 sentences on what the results show and do not show (baselines, missing ablations, error bars).
- overview: a short article for a reader new to the paper, in 3 to 5 sections in reading order
  (the problem, the key idea, how the method works, what the experiments show, limits).
  Each section has a plain heading of a few words and 1 to 3 paragraphs of 2 to 4 sentences each.
  Write plainly, define terms the first time you use them, and keep the paper's own numbers.

Every item and every overview paragraph must have source_page: the [page N] it comes from. Use only what the paper says.
If the paper has no results tables, return an empty results_tables list."""


def page_marked_text(pages: list[str]) -> str:
    return "\n\n".join(f"[page {i}]\n{text}" for i, text in enumerate(pages, start=1))


ANSWER_SCHEMA = {
    "type": "object",
    "properties": {
        "answer": {"type": "array", "items": _TEXT_ITEM},
        "found_in_paper": {"type": "boolean"},
    },
    "required": ["answer", "found_in_paper"],
}

ANSWER_PROMPT = """You answer a reader's question about one research paper.
The full text of the paper follows, with a [page N] marker before each page.

Answer in 1 to 4 short paragraphs, as the list "answer". Each paragraph has source_page: the [page N] it is based on.
Use only what the paper says. If the paper does not answer the question, set found_in_paper to false and say so
in one paragraph with source_page null. Use the earlier questions only to understand what the reader means.

Earlier questions and answers:
{history}

Question: {question}"""
