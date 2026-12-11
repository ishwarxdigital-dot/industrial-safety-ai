"""Command-line copilot. Uses the same engine as the dashboard, so both always agree."""

from copilot.copilot_engine import answer_question


def main():

    print("=" * 50)
    print("       INDUSTRIAL SAFETY AI COPILOT")
    print("=" * 50)

    print("\nAsk me an industrial safety question.")
    print("Try: 'is it safe now?', 'write an incident report', 'which hazards recur?'")
    print("Type 'exit' to close the Copilot.")

    while True:

        question = input("\nYou: ").strip()

        if question.lower() == "exit":
            print("Copilot: Session ended.")
            break

        if not question:
            continue

        print("\nCopilot:", answer_question(question))


if __name__ == "__main__":
    main()
