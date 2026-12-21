from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from libs.llm.openai_client.chat_completions import OpenAIChatCompletionsClient
    from libs.llm.openai_client.embeddings import OpenAIEmbeddingsClient
    from libs.llm.openai_client.responses import OpenAIResponsesClient


def __getattr__(name: str) -> object:
    if name == "OpenAIChatCompletionsClient":
        from .chat_completions import OpenAIChatCompletionsClient

        return OpenAIChatCompletionsClient
    if name == "OpenAIResponsesClient":
        from .responses import OpenAIResponsesClient

        return OpenAIResponsesClient
    if name == "OpenAIEmbeddingsClient":
        from .embeddings import OpenAIEmbeddingsClient

        return OpenAIEmbeddingsClient
    raise AttributeError(name)


__all__ = [
    "OpenAIChatCompletionsClient",
    "OpenAIEmbeddingsClient",
    "OpenAIResponsesClient",
]
