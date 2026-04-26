"""
OpenAI API client wrapper
"""
from openai import AsyncOpenAI
from ..config import settings
from ..logging_config import logger
from typing import Optional

openai_client = None


async def init_openai():
    """Initialize OpenAI client"""
    global openai_client
    try:
        openai_client = AsyncOpenAI(api_key=settings.openai_api_key)
        logger.info("OpenAI client initialized")
    except Exception as e:
        logger.error("Failed to initialize OpenAI client", error=str(e))
        raise


async def get_openai():
    """Get OpenAI client for dependency injection"""
    return openai_client


async def analyze_agent_description(description: str) -> dict:
    """
    Use GPT-4 to analyze and improve agent description
    Falls back to GPT-3.5 if GPT-4 fails
    """
    prompt = f"""Analyze this VS Code agent description and provide:
1. A clear, concise summary (1 sentence)
2. Key features (bullet list)
3. Suggested categories (list)
4. Potential use cases (3-5 examples)

Description: {description}

Format as JSON with keys: summary, features, categories, use_cases"""
    
    try:
        # Try GPT-4 first
        response = await openai_client.chat.completions.create(
            model="gpt-4",
            messages=[
                {"role": "user", "content": prompt}
            ],
            temperature=0.7,
            max_tokens=500,
        )
        logger.info("GPT-4 analysis successful")
        return {"model": "gpt-4", "content": response.choices[0].message.content}
    
    except Exception as e:
        logger.warning("GPT-4 failed, falling back to GPT-3.5", error=str(e))
        try:
            # Fallback to GPT-3.5
            response = await openai_client.chat.completions.create(
                model="gpt-3.5-turbo",
                messages=[
                    {"role": "user", "content": prompt}
                ],
                temperature=0.7,
                max_tokens=500,
            )
            logger.info("GPT-3.5 analysis successful")
            return {"model": "gpt-3.5", "content": response.choices[0].message.content}
        
        except Exception as fallback_error:
            logger.error("Both GPT models failed", error=str(fallback_error))
            raise


async def generate_agent_tags(agent_name: str, description: str, max_tags: int = 5) -> list:
    """Generate relevant tags for an agent using LLM"""
    try:
        response = await openai_client.chat.completions.create(
            model="gpt-4",
            messages=[
                {
                    "role": "user",
                    "content": f"Generate {max_tags} short, comma-separated tags for a VS Code agent named '{agent_name}' with description: {description}. Return only the tags, no explanation."
                }
            ],
            temperature=0.5,
            max_tokens=50,
        )
        tags = [tag.strip() for tag in response.choices[0].message.content.split(",")]
        return tags[:max_tags]
    except Exception as e:
        logger.error("Failed to generate tags", error=str(e))
        return []
