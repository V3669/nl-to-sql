import json
import logging
import re

from google import genai
from google.genai import types

import prompts

FILTER_RESPONSE_SCHEMA = types.Schema(
    type=types.Type.OBJECT,
    properties={
        "tables": types.Schema(
            type=types.Type.ARRAY,
            items=types.Schema(type=types.Type.STRING),
        )
    },
    required=["tables"],
)

_PUNCT = re.compile(r"[^\w\s]")


def _tokenise(text: str) -> set:
    return set(_PUNCT.sub(" ", text.lower()).split())


def _build_fk_neighbours(semantic_layer: dict) -> dict:
    """Returns {table_name: set of directly related table names}."""
    neighbours: dict = {}
    for tname, tdata in semantic_layer.get("tables", {}).items():
        for rel in tdata.get("relationships", []):
            neighbours.setdefault(tname, set()).add(rel["to"])
            neighbours.setdefault(rel["to"], set()).add(tname)
    return neighbours


def filter_tables(
    question: str,
    semantic_layer: dict,
    client: genai.Client,
    model: str,
) -> list:
    tokens = _tokenise(question)
    tables_data = semantic_layer.get("tables", {})
    neighbours = _build_fk_neighbours(semantic_layer)

    matched: set = set()

    for tname, tdata in tables_data.items():
        # Match against table name
        if tname in tokens or tname.replace("_", "") in tokens:
            matched.add(tname)
            continue

        # Match against synonyms
        for syn in tdata.get("synonyms", []):
            syn_tokens = _tokenise(syn)
            if syn_tokens & tokens:
                matched.add(tname)
                break

        if tname in matched:
            continue

        # Match against column names and descriptions
        for col_name, col_data in tdata.get("columns", {}).items():
            if col_name in tokens:
                matched.add(tname)
                break
            desc_tokens = _tokenise(col_data.get("description", ""))
            if desc_tokens & tokens:
                matched.add(tname)
                break

        if tname in matched:
            continue

        # Match against metric names
        for metric_name in tdata.get("metrics", {}).keys():
            if metric_name in tokens or metric_name.replace("_", " ") in question.lower():
                matched.add(tname)
                break

    # Expand to FK neighbours
    if matched:
        expanded = set(matched)
        for tname in list(matched):
            expanded.update(neighbours.get(tname, set()))
        # Only include tables that actually exist in semantic layer
        return [t for t in expanded if t in tables_data]

    # LLM fallback
    table_summaries = [
        (tname, tdata.get("description", ""))
        for tname, tdata in tables_data.items()
    ]
    user_prompt = prompts.format_filter_prompt(question, table_summaries)
    try:
        response = client.models.generate_content(
            model=model,
            contents=user_prompt,
            config=types.GenerateContentConfig(
                system_instruction=prompts.SCHEMA_FILTER_SYSTEM,
                response_schema=FILTER_RESPONSE_SCHEMA,
                response_mime_type="application/json",
                max_output_tokens=200,
                thinking_config=types.ThinkingConfig(thinking_budget=0),
            ),
        )
        result = json.loads(response.text)
        tables = [t for t in result.get("tables", []) if t in tables_data]
        if tables:
            return tables
    except Exception as e:
        logging.warning(f"Schema filter LLM fallback failed: {e}")

    # Final fallback: full schema
    return list(tables_data.keys())
