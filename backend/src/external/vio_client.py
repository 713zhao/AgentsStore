"""
VIO API Client - OpenAI-Compatible Interface
Reads configuration from config.yaml
"""
import os
import yaml
from pathlib import Path
from typing import Optional, Union, List, Tuple, Any

try:
    import numpy as np
    HAS_NUMPY = True
except ImportError:
    HAS_NUMPY = False
    np = None

try:
    import openai
    HAS_OPENAI = True
except ImportError:
    HAS_OPENAI = False
    openai = None

# Load configuration from config/config.yaml
config_path = Path(__file__).parent.parent.parent / "config" / "config.yaml"
with open(config_path, 'r') as f:
    config = yaml.safe_load(f)


def _get_env(name: str) -> Optional[str]:
    """Read env vars, including Windows User/Machine values not inherited by this process."""
    value = os.getenv(name)
    if value:
        return value
    if os.name != "nt":
        return None
    try:
        import winreg
        locations = [
            (winreg.HKEY_CURRENT_USER, r"Environment"),
            (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
        ]
        for root, key_path in locations:
            try:
                with winreg.OpenKey(root, key_path) as key:
                    registry_value, _ = winreg.QueryValueEx(key, name)
                    if registry_value:
                        return str(registry_value)
            except OSError:
                continue
    except Exception:
        return None
    return None

# Get VIO configuration
vio_config = config.get('vio', {})
API_TOKEN = _get_env('VIO_API_TOKEN') or vio_config.get('api_token')
BASE_URL = _get_env('VIO_BASE_URL') or vio_config.get('base_url', 'https://vio.automotive-wan.com:446')
HEADERS = vio_config.get('headers', {})
EMBEDDING_MODEL = _get_env('VIO_EMBEDDING_MODEL') or vio_config.get('embedding_model', 'amazon.titan-embed-text-v2:0')
PRIMARY_MODEL = _get_env('VIO_PRIMARY_MODEL') or vio_config.get('primary_model', 'Claude 4.5 Sonnet')
FALLBACK_MODEL = _get_env('VIO_FALLBACK_MODEL') or vio_config.get('fallback_model', 'Claude 3.5 Sonnet')

# Initialize OpenAI client with VIO configuration only if openai is available
if HAS_OPENAI and API_TOKEN:
    client = openai.AsyncOpenAI(
        api_key=API_TOKEN,
        base_url=BASE_URL,
        default_headers=HEADERS
    )
else:
    client = None

# Global variable to store available models
models_list = []


async def initialize_models():
    """
    Initialize the models_list by fetching available models from VIO API.
    Should be called once at startup.
    
    Returns:
        bool: True if successful, False otherwise
    """
    global models_list
    try:
        models = await client.models.list()
        models_list = [model.id for model in models.data]
        return True
    except Exception as e:
        return False


def select_model_by_name(model_name: str) -> Optional[str]:
    """
    Select a model from models_list by name.
    
    Args:
        model_name (str): The name of the model to select
        
    Returns:
        str: The model ID if found, None otherwise
    """
    if not models_list:
        return None
    
    # Try exact match first
    for model in models_list:
        if model == model_name:
            return model
    
    # Try partial match (case-insensitive)
    model_lower = model_name.lower()
    for model in models_list:
        if model_lower in model.lower():
            return model
    
    return None


async def ask_question(
    question: str,
    system_prompt: Optional[str] = None,
    model: Optional[str] = None,
    stream: bool = False,
    conversation_history: Optional[List[dict]] = None,
    temperature: float = 0.2,
    max_tokens: int = 2500,
) -> Tuple[str, List[dict]]:
    """
    Send a question to the VIO API using the OpenAI-compatible endpoint.
    
    Args:
        question (str): The question to ask
        system_prompt (str, optional): System prompt to set context
        model (str, optional): The VIO model to use. Defaults to PRIMARY_MODEL.
        stream (bool, optional): Whether to stream the response. Defaults to False.
        conversation_history (list, optional): Previous messages in the conversation.
        temperature (float, optional): Sampling temperature. Defaults to 0.2.
        max_tokens (int, optional): Maximum response tokens. Defaults to 2500.
        
    Returns:
        Tuple[str, List[dict]]: The response content and updated conversation history
    """
    if model is None:
        model = PRIMARY_MODEL
    
    # Initialize messages with conversation history or empty list
    if conversation_history:
        messages = conversation_history.copy()
    else:
        messages = []
        
        # Add system prompt if provided and not already in history
        if system_prompt and not any(msg.get('role') == 'system' for msg in messages):
            messages.append({"role": "system", "content": system_prompt})
    
    # Add user question to messages
    messages.append({"role": "user", "content": question})
    
    # Make the API call
    if not stream:
        # Standard request
        response = await client.chat.completions.create(
            model=model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        response_content = response.choices[0].message.content or ""
        
        # Add assistant's response to the conversation history
        messages.append({"role": "assistant", "content": response_content})
        
        return response_content, messages
    else:
        # Streaming request
        stream_response = await client.chat.completions.create(
            model=model,
            messages=messages,
            stream=True,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        
        # Process the streaming response
        collected_content = ""
        async for chunk in stream_response:
            # Check if chunk has choices and content
            if chunk.choices and len(chunk.choices) > 0 and chunk.choices[0].delta.content is not None:
                content_piece = chunk.choices[0].delta.content
                collected_content += content_piece
        
        # Add assistant's response to the conversation history
        messages.append({"role": "assistant", "content": collected_content})
        
        return collected_content, messages


async def get_embedding(
    text: Union[str, List[str]],
    model: Optional[str] = None
) -> Union[List[float], List[List[float]]]:
    """
    Get embedding for a text using the VIO API.
    
    Args:
        text (str or list): The text to embed. Can be a single string or a list of strings.
        model (str, optional): The embedding model to use. Defaults to configured embedding model.
        
    Returns:
        list or list of lists: The embedding vector(s)
    """
    if model is None:
        model = EMBEDDING_MODEL
    
    try:
        # Handle both single strings and lists of strings
        is_single_text = isinstance(text, str)
        input_texts = [text] if is_single_text else text
        
        # Get embeddings from API
        response = await client.embeddings.create(
            model=model,
            input=input_texts
        )
        
        # Extract embedding vectors
        embeddings = [item.embedding for item in response.data]
        
        # Return single embedding or list based on input type
        return embeddings[0] if is_single_text else embeddings
    
    except Exception as e:
        raise


def cosine_similarity(a: List[float], b: List[float]) -> float:
    """
    Calculate cosine similarity between two vectors.
    
    Args:
        a (list): First vector
        b (list): Second vector
        
    Returns:
        float: Cosine similarity score (0-1)
    """
    a = np.array(a)
    b = np.array(b)
    return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b)))


async def list_available_models() -> List[str]:
    """
    List all available models from the VIO API.
    
    Returns:
        list: List of available model IDs
    """
    try:
        models = await client.models.list()
        return [model.id for model in models.data]
    except Exception as e:
        return []
