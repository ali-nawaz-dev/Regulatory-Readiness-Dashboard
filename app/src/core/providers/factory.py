from app.src.core.providers.openai import get_openai_provider


def get_provider(provider: str = None, model_name: str = None, temperature: float = 1):
    """Returns a provider instance based on the specified configuration."""
    match provider:
        case "openai":
            return get_openai_provider(model_name=model_name, temperature=temperature)
        case _:
            raise ValueError(f"Unsupported provider: {provider}")
