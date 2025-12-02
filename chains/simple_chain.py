from __future__ import annotations

from langchain_core.prompts import PromptTemplate
from langchain_core.runnables import RunnableSequence


class SimpleLLMChain:
    """
    Lightweight replacement for the deprecated langchain LLMChain.
    """

    def __init__(self, llm, prompt: PromptTemplate):
        self._chain: RunnableSequence = prompt | llm

    def run(self, **kwargs):
        result = self._chain.invoke(kwargs)
        return getattr(result, "content", result)

