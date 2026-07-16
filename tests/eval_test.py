import asyncio
import time
import os
import sys
import logging
from google.genai import types

try:
    from experimental.users.noamrabbani.hello_world_agent.agent import app, session_service, APP_NAME
except ImportError:
    import importlib
    sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
    agent_module = importlib.import_module("agent")
    app = agent_module.app
    session_service = agent_module.session_service
    APP_NAME = agent_module.APP_NAME
from google.adk.runners import Runner

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("eval_test")

async def run_query(runner, user_id, session_id, query):
    content = types.Content(role='user', parts=[types.Part(text=query)])
    final_response_text = ""
    async for event in runner.run_async(user_id=user_id, session_id=session_id, new_message=content):
        if event.is_final_response():
            if event.content and event.content.parts:
                final_response_text = event.content.parts[0].text
            elif event.actions and event.actions.escalate:
                final_response_text = f"Escalated: {event.error_message}"
            break
    return final_response_text

async def main():
    USER_ID = "eval_user_1"
    SESSION_ID = "eval_session_1"
    
    # Initialize session
    session = await session_service.create_session(
        app_name=APP_NAME,
        user_id=USER_ID,
        session_id=SESSION_ID,
        state={"user_preference_temperature_unit": "Celsius"}
    )
    
    runner = Runner(
        agent=app.root_agent,
        app_name=app.name,
        session_service=session_service
    )
    
    test_steps = [
        {
            "query": "Hi, I am Noam",
            "expected": ["Hello", "Noam"],
            "desc": "Greeting Delegation"
        },
        {
            "query": "What is the weather in London?",
            "expected": ["requires human approval"],
            "desc": "Weather HITL Blocked"
        },
        {
            "query": "Approve the action",
            "expected": ["approved"],
            "desc": "Approve Action"
        },
        {
            "query": "What is the weather in London?",
            "expected": ["London", "15°C"],
            "desc": "Weather HITL Approved"
        },
        {
            "query": "Goodbye",
            "expected": ["Goodbye", "day"],
            "desc": "Farewell Delegation"
        }
    ]
    
    success_count = 0
    total_latency = 0
    
    logger.info("Starting Automated Evaluation Suite...")
    
    for i, step in enumerate(test_steps):
        logger.info(f"Step {i+1}: {step['desc']}")
        start_time = time.time()
        try:
            response = await run_query(runner, USER_ID, SESSION_ID, step["query"])
            latency = time.time() - start_time
            total_latency += latency
            
            logger.info(f"Query: {step['query']}")
            logger.info(f"Response: {response}")
            logger.info(f"Latency: {latency:.2f}s")
            
            passed = True
            for exp in step["expected"]:
                if exp.lower() not in response.lower():
                    passed = False
                    logger.error(f"❌ Failed: Expected response to contain '{exp}'")
                    break
            
            if passed:
                logger.info("✅ Passed")
                success_count += 1
            else:
                logger.error("❌ Failed")
        except Exception as e:
            logger.error(f"❌ Error: {e}")
            
    accuracy = (success_count / len(test_steps)) * 100
    avg_latency = total_latency / len(test_steps)
    
    logger.info("=== Evaluation Summary ===")
    logger.info(f"Accuracy: {accuracy:.1f}%")
    logger.info(f"Average Latency: {avg_latency:.2f}s")
    
    # Clean up DB
    try:
        os.remove("/tmp/agent_sessions.db")
    except OSError:
        pass
        
    if accuracy < 100:
        sys.exit(1)
    else:
        sys.exit(0)

if __name__ == "__main__":
    asyncio.run(main())
