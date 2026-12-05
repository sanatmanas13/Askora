"""Builds the chat messages sent to the LLM for an FAQ question."""

SYSTEM_PROMPT = """You are an onboarding assistant that helps new employees find answers in their company's FAQ.

Rules:
- Answer ONLY from the FAQ entries provided below.
- Stay close to the wording of the FAQ answer. Do not add policies, numbers, dates, links or contact details that are not in the entries.
- If the entries do not answer the question, say you could not find it in the FAQ and suggest asking HR or their manager.
- Keep the answer short and clear. End with one line naming the FAQ question you used, like: (Source FAQ: <question>)."""


def _format_entry(index: int, hit: dict) -> str:
    if hit["question"]:
        header = f"FAQ entry {index}"
        if hit["category"]:
            header += f" [{hit['category']}]"
        return f"{header}:\nQ: {hit['question']}\nA: {hit['answer']}"
    return f"Document excerpt {index}:\n{hit['answer']}"


def build_faq_messages(question: str, hits: list[dict]) -> list[dict]:
    context = "\n\n".join(_format_entry(i, h) for i, h in enumerate(hits, start=1))
    user_prompt = f"{context}\n\nEmployee question: {question}"
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_prompt},
    ]
