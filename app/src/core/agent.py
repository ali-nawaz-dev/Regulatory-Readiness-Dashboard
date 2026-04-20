from langchain.agents import create_agent
from langgraph.graph.state import CompiledStateGraph
from langgraph.checkpoint.sqlite import SqliteSaver

from app.src.core.providers.factory import get_provider
from app.src.utils.settings import get_settings


settings = get_settings()


def create_base_agent(
    id: str,
    provider: str = None,
    model_name: str = None,
    tools: list = None,
    system_prompt: str = None,
    temperature: float = 1,
) -> CompiledStateGraph:
    """Creates a base agent with the specified configuration."""
    llm = get_provider(
        provider=provider,
        model_name=model_name,
        temperature=temperature,
    )

    memory = SqliteSaver.from_conn_string(
        f"sqlite:///{settings.DEFAULT_PATHS['agent_dbs']}/agent_{id}_memory.db"
    )

    agent = create_agent(
        model=llm,
        tools=tools,
        system_prompt=system_prompt,
        memory=memory,
    )
    return agent
