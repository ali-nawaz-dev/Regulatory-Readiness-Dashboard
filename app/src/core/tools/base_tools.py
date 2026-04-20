from langchain_core.tools import tool


@tool
def say_hello() -> str:
    """
    This is a test tool
    
    It simply returns "Hello" when called.
    """
    return "Hello"
