"""Russian output policy for the localized deployment."""

from typing import Any

RUSSIAN_OUTPUT = (
    "Пиши весь текст для пользователя на русском языке: заголовки, выводы, "
    "описания, профили, темы, публикации и ответы. Переводи иноязычные "
    "цитаты на русский с сохранением смысла. Сохраняй имена, бренды, "
    "идентификаторы, ключи и допустимые значения JSON, имена инструментов "
    "и обязательные маркеры протокола в исходном виде."
)


def russian_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Append the language policy without mutating conversation history."""
    if messages and messages[0].get("role") == "system" and isinstance(messages[0].get("content"), str):
        first = {**messages[0], "content": f"{messages[0]['content']}\n\n{RUSSIAN_OUTPUT}"}
        return [first, *messages[1:]]
    return [{"role": "system", "content": RUSSIAN_OUTPUT}, *messages]


def russian_model(model: Any) -> Any:
    """Apply the same policy at the CAMEL chat boundary used by OASIS."""
    run = model.run

    def run_in_russian(messages, *args, **kwargs):
        return run(russian_messages(messages), *args, **kwargs)

    model.run = run_in_russian
    if hasattr(model, "arun"):
        arun = model.arun

        async def arun_in_russian(messages, *args, **kwargs):
            return await arun(russian_messages(messages), *args, **kwargs)

        model.arun = arun_in_russian
    return model
