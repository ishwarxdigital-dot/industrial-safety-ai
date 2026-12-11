"""Gemini access. Nothing here runs at import time, so the dashboard still starts without
a key, without the google-genai package, or without internet. Callers check
llm_available() and fall back to local answers."""

import os

from dotenv import load_dotenv

load_dotenv()

MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash")
ERROR_PREFIXES = ("Gemini is temporarily overloaded", "Gemini API rate limit",
                  "Gemini API error", "Gemini returned an empty", "Gemini is not available")

_client = None


def llm_available():
    return bool(os.getenv("GEMINI_API_KEY"))


def is_error(text):
    return str(text).startswith(ERROR_PREFIXES)


def get_client():
    """Create the Gemini client on first use."""
    global _client
    if _client is None:
        api_key = os.getenv("GEMINI_API_KEY")
        if not api_key:
            raise ValueError("Gemini API key not found! Put GEMINI_API_KEY=... in the .env file.")
        from google import genai
        from google.genai import types
        _client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(
                timeout=15000,
                retry_options=types.HttpRetryOptions(attempts=1)
            )
        )
    return _client


def generate_response(prompt):

    if not llm_available():
        return "Gemini is not available: GEMINI_API_KEY is missing."

    try:
        from google.genai import types

        print("Connecting to Gemini...", flush=True)

        response = get_client().models.generate_content(
            model=MODEL,
            contents=prompt,
            config=types.GenerateContentConfig(
                max_output_tokens=600
            )
        )

        print("Response received!", flush=True)

        if response.text:
            return response.text

        return "Gemini returned an empty response."

    except ImportError:
        return "Gemini is not available: run pip install google-genai."

    except Exception as error:

        error_message = str(error)

        if "503" in error_message:
            return (
                "Gemini is temporarily overloaded. "
                "Please try again shortly."
            )

        if "429" in error_message:
            return (
                "Gemini API rate limit reached. "
                "Please try again later."
            )

        print("Gemini error:", error_message, flush=True)

        return "Gemini API error: " + error_message
