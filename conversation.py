import re
from dataclasses import dataclass
from datetime import datetime

from google import genai
from google.genai import types

import prompts

_CONTEXT_SIGNALS = re.compile(
    r'\b(it|that|those|them|these|also|instead|break\s+down|what\s+about|'
    r'same|above|below|previous|show\s+me\s+more)\b'
    r'|now\s+filter'
    r'|now\s+only'
    r'|instead\s+of',
    re.IGNORECASE,
)


@dataclass
class Turn:
    original_q: str
    rewritten_q: str
    sql: str
    result_summary: str
    timestamp: datetime


class ConversationSession:
    def __init__(self, max_rewriter_turns: int = 10):
        self.turns: list[Turn] = []
        self.max_rewriter_turns = max_rewriter_turns

    def _needs_rewrite(self, question: str) -> bool:
        if _CONTEXT_SIGNALS.search(question):
            return True
        words = question.split()
        if len(words) < 5 and not any(
            w[0].isupper() for w in words if len(w) > 1
        ):
            return True
        return False

    def rewrite_question(
        self, question: str, client: genai.Client, model: str
    ) -> str:
        if not self.turns:
            return question

        if not self._needs_rewrite(question):
            return question

        recent = self.turns[-self.max_rewriter_turns :]
        user_prompt = prompts.format_rewriter_prompt(recent, question)

        response = client.models.generate_content(
            model=model,
            contents=user_prompt,
            config=types.GenerateContentConfig(
                system_instruction=prompts.REWRITER_SYSTEM,
                max_output_tokens=300,
                thinking_config=types.ThinkingConfig(thinking_budget=0),
            ),
        )
        rewritten = response.text.strip()
        # Strip surrounding quotes if the model added them
        if rewritten.startswith('"') and rewritten.endswith('"'):
            rewritten = rewritten[1:-1]
        return rewritten or question

    def add_turn(self, turn: Turn) -> None:
        self.turns.append(turn)
