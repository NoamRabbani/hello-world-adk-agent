from google.adk.agents.llm_agent import Agent

def say_hello(name: str) -> dict:
  """Greets the user by name.

  Args:
      name: The name of the person to greet.
  """
  return {"status": "success", "message": f"Hello, {name}!"}

root_agent = Agent(
    model='gemini-flash-latest',
    name='hello_world_agent',
    description="Greets people.",
    instruction="You are a polite assistant that greets people. Use the 'say_hello' tool when asked to greet someone.",
    tools=[say_hello],
)
