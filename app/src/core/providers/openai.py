import os
from langchain_openai import ChatOpenAI


def get_openai_provider(model_name: str = None, temperature: float = 1) -> ChatOpenAI:
    """Returns an instance of the OpenAI provider."""
    if os.getenv("OPENAI_API_KEY") is None:
        raise ValueError("OPENAI_API_KEY environment variable is not set.")
    api_key = os.getenv("OPENAI_API_KEY")
    
    return ChatOpenAI(
        model=model_name,
        temperature=temperature,
        api_key=api_key,
    )
