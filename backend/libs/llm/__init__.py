from typing import TYPE_CHECKING

from libs.llm.errors import (
    OpenAIClientError,
    ResponseFailedError,
    ResponseIncompleteError,
    StructuredOutputParseError,
    StructuredOutputRefusalError,
)
from libs.llm.providers import (
    CHAT_COMPLETIONS_CAPABILITIES,
    ChatCompletionsCapabilities,
)
from libs.llm.types import StructuredOutputMode, ThinkingMode, ThinkingParamStyle

if TYPE_CHECKING:
    from libs.llm.openai_client import (
        OpenAIChatCompletionsClient,
        OpenAIEmbeddingsClient,
        OpenAIResponsesClient,
    )


def __getattr__(name: str) -> object:
    if name in {
        "OpenAIChatCompletionsClient",
        "OpenAIEmbeddingsClient",
        "OpenAIResponsesClient",
    }:
        from libs.llm import openai_client

        return getattr(openai_client, name)
    raise AttributeError(name)


__all__ = [
    "CHAT_COMPLETIONS_CAPABILITIES",
    "OpenAIChatCompletionsClient",
    "OpenAIResponsesClient",
    "OpenAIEmbeddingsClient",
    "OpenAIClientError",
    "ResponseFailedError",
    "ResponseIncompleteError",
    "ChatCompletionsCapabilities",
    "StructuredOutputMode",
    "StructuredOutputParseError",
    "StructuredOutputRefusalError",
    "ThinkingMode",
    "ThinkingParamStyle",
]
