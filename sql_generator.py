import json
from dataclasses import dataclass

from google import genai
from google.genai import types

import prompts

SQL_RESPONSE_SCHEMA = types.Schema(
    type=types.Type.OBJECT,
    properties={
        "sql": types.Schema(type=types.Type.STRING),
        "explanation": types.Schema(type=types.Type.STRING),
        "ambiguity": types.Schema(
            type=types.Type.OBJECT,
            nullable=True,
            properties={
                "assumption": types.Schema(type=types.Type.STRING),
                "alternatives": types.Schema(
                    type=types.Type.ARRAY,
                    items=types.Schema(type=types.Type.STRING),
                ),
            },
            required=["assumption", "alternatives"],
        ),
    },
    required=["sql", "explanation", "ambiguity"],
)


@dataclass
class RetryContext:
    previous_sql: str
    error_message: str


@dataclass
class AmbiguityInfo:
    assumption: str
    alternatives: list


@dataclass
class GeneratorResult:
    sql: str
    explanation: str
    ambiguity: AmbiguityInfo | None


def generate_sql(
    question: str,
    schema_context: str,
    temporal_expressions: dict,
    client: genai.Client,
    model: str,
    retry_context: RetryContext | None = None,
) -> GeneratorResult:
    if retry_context:
        user_prompt = prompts.format_retry_prompt(
            question,
            schema_context,
            temporal_expressions,
            retry_context.previous_sql,
            retry_context.error_message,
        )
    else:
        user_prompt = prompts.format_generator_prompt(
            question, schema_context, temporal_expressions
        )

    response = client.models.generate_content(
        model=model,
        contents=user_prompt,
        config=types.GenerateContentConfig(
            system_instruction=prompts.SQL_GENERATOR_SYSTEM,
            response_schema=SQL_RESPONSE_SCHEMA,
            response_mime_type="application/json",
            max_output_tokens=8192,
            thinking_config=types.ThinkingConfig(thinking_budget=512),
        ),
    )
    try:
        result = json.loads(response.text)
    except json.JSONDecodeError as e:
        raise ValueError(
            f"Model returned malformed JSON (likely truncated). "
            f"Response length: {len(response.text)} chars. Error: {e}"
        ) from e

    ambiguity = None
    if result.get("ambiguity"):
        ambiguity = AmbiguityInfo(
            assumption=result["ambiguity"]["assumption"],
            alternatives=result["ambiguity"].get("alternatives", []),
        )

    return GeneratorResult(
        sql=result["sql"].strip(),
        explanation=result["explanation"].strip(),
        ambiguity=ambiguity,
    )
