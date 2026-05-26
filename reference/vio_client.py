"""
VIO API Client - OpenAI-Compatible Interface
Reads configuration from config.yaml
"""
import os
import yaml
import openai
import numpy as np
from pathlib import Path

# Load configuration from config/config.yaml
config_path = Path(__file__).parent / "config" / "config.yaml"
with open(config_path, 'r') as f:
    config = yaml.safe_load(f)

# Get VIO configuration
vio_config = config.get('vio', {})
API_TOKEN = vio_config.get('api_token')
BASE_URL = vio_config.get('base_url', 'https://vio.automotive-wan.com:446')
HEADERS = vio_config.get('headers', {})
EMBEDDING_MODEL = vio_config.get('embedding_model', 'amazon.titan-embed-text-v2:0')

# Initialize OpenAI client with VIO configuration
client = openai.OpenAI(
    api_key=API_TOKEN,
    base_url=BASE_URL,
    default_headers=HEADERS
)

# Global variable to store available models
models_list = []


def initialize_models():
    """
    Initialize the models_list by fetching available models from VIO API.
    Should be called once at startup.
    
    Returns:
        bool: True if successful, False otherwise
    """
    global models_list
    try:
        models = client.models.list()
        models_list = [model.id for model in models.data]
        print(f"✅ Initialized {len(models_list)} models")
        return True
    except Exception as e:
        print(f"⚠️ Error initializing models: {str(e)}")
        return False


def select_model_by_name(model_name):
    """
    Select a model from models_list by name.
    
    Args:
        model_name (str): The name of the model to select
        
    Returns:
        str: The model ID if found, None otherwise
    """
    if not models_list:
        print("⚠️ Models list is empty. Call initialize_models() first.")
        return None
    
    # Try exact match first
    for model in models_list:
        if model == model_name:
            return model
    
    # Try partial match (case-insensitive)
    model_lower = model_name.lower()
    for model in models_list:
        if model_lower in model.lower():
            print(f"✅ Found model: {model}")
            return model
    
    print(f"❌ Model '{model_name}' not found in available models")
    return None


def ask_question(question, system_prompt=None, model=None, stream=False, conversation_history=None):
    """
    Send a question to the VIO API using the OpenAI-compatible endpoint.
    
    Args:
        question (str): The question to ask
        system_prompt (str, optional): System prompt to set context
        model (str, optional): The VIO model to use. Defaults to None.
        stream (bool, optional): Whether to stream the response. Defaults to False.
        conversation_history (list, optional): Previous messages in the conversation.
        
    Returns:
        str: The response from the API
        list: Updated conversation history
    """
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
        response = client.chat.completions.create(
            model=model,
            messages=messages
        )
        response_content = response.choices[0].message.content
        
        # Add assistant's response to the conversation history
        messages.append({"role": "assistant", "content": response_content})
        
        return response_content, messages
    else:
        # Streaming request
        stream_response = client.chat.completions.create(
            model=model,
            messages=messages,
            stream=True
        )
        
        # Process the streaming response
        collected_content = ""
        for chunk in stream_response:
            # Check if chunk has choices and content
            if chunk.choices and len(chunk.choices) > 0 and chunk.choices[0].delta.content is not None:
                content_piece = chunk.choices[0].delta.content
                collected_content += content_piece
                print(content_piece, end="", flush=True)
        
        print()  # Add a newline at the end
        
        # Add assistant's response to the conversation history
        messages.append({"role": "assistant", "content": collected_content})
        
        return collected_content, messages


def get_embedding(text, model=None):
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
        response = client.embeddings.create(
            model=model,
            input=input_texts
        )
        
        # Extract embedding vectors
        embeddings = [item.embedding for item in response.data]
        
        # Return single embedding or list based on input type
        return embeddings[0] if is_single_text else embeddings
    
    except Exception as e:
        print(f"Error getting embedding: {str(e)}")
        raise


def cosine_similarity(a, b):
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
    return np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b))


def list_available_models():
    """
    List all available models from the VIO API.
    
    Returns:
        list: List of available model IDs
    """
    try:
        models = client.models.list()
        return [model.id for model in models.data]
    except Exception as e:
        print(f"Error listing models: {str(e)}")
        return []


def main():
    print("VIO OpenAI-Compatible API Client")
    print(f"Configuration loaded from: {config_path}")
    print(f"Base URL: {BASE_URL}")
    print("=" * 60)
    
    # List available models
    print("\nAvailable Models:")
    models = list_available_models()
    for i, model in enumerate(models):
        print(f"{i}: {model}")
    
    if not models:
        print("No models available. Check your API configuration.")
        return
    
    # Example 1: Simple question
    print("\nExample 1: Simple question")
    response, _ = ask_question("What is the capital of France?", model=models[0] if models else None)
    print(f"Response: {response}")
    
    # Example 2: With system prompt
    print("\nExample 2: With system prompt")
    system_prompt = "You are a helpful assistant."
    response, _ = ask_question(
        "Who are you?",
        model=models[0] if models else None,
        system_prompt=system_prompt
    )
    print(f"Response: {response}")
    
    # Example 3: Working with embeddings
    print("\nExample 3: Working with embeddings")
    try:
        # Get embeddings for two similar texts
        text1 = "The quick brown fox jumps over the lazy dog"
        text2 = "A fast fox leaps above a sleepy canine"
        text3 = "Artificial intelligence is transforming industries"
        
        print("Getting embeddings for similar texts...")
        embedding1 = get_embedding(text1)
        embedding2 = get_embedding(text2)
        embedding3 = get_embedding(text3)
        
        # Calculate similarities
        similarity_similar = cosine_similarity(embedding1, embedding2)
        similarity_different = cosine_similarity(embedding1, embedding3)
        
        print(f"Similarity between similar texts: {similarity_similar:.4f}")
        print(f"Similarity between different texts: {similarity_different:.4f}")
        
        # Example of batch processing
        print("\nBatch embedding example:")
        batch_texts = ["Hello world", "How are you?", "Machine learning is fascinating"]
        batch_embeddings = get_embedding(batch_texts)
        print(f"Successfully generated {len(batch_embeddings)} embeddings")
        print(f"Embedding dimensions: {len(batch_embeddings[0])}")
        
    except Exception as e:
        print(f"Embedding example error: {str(e)}")


if __name__ == "__main__":
    main()
