"""Lists the Gemini models your API key can use. Run from the project folder:
    python -m copilot.check_models
Then put the one you want in .env as GEMINI_MODEL=..."""

from copilot.llm_interface import get_client

print("Checking available Gemini models...\n")

try:
    for model in get_client().models.list():
        actions = getattr(model, "supported_actions", [])

        if "generateContent" in actions:
            print(model.name)

except Exception as error:
    print("Could not retrieve models:", error)
