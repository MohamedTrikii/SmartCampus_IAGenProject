"""Instructions given to the agent in addition to the chat SYSTEM_PROMPT (app/llm/client.py).

Keep the instructions short and numbered: a 3B model follows a list of steps better than a long text block.
"""

ORIENTATION_GUIDE = """Orientation process:
1. For an orientation question ("what program is right for me?", "I want to study…"), call evaluate_orientation with what the candidate has already said (baccalaureate section, average, interests, and so on).
2. If the tool returns questions_a_poser, ask ONLY the first question in the candidate's language and do not suggest a program.
3. When there are no more questions, suggest no more than 3 programs with the "eligible" status and explain why they match the candidate's interests. For a "non_eligible" program, provide the reason exactly as returned. A "conditions_non_renseignees" program may be suggested if it matches the interests, but say that its admission conditions are not known here and must be checked with the institution; never say the candidate is eligible.
4. Use get_program for program details (duration, career outcomes, fees) and search_programs to search by field.
5. End with the warning that this is pre-orientation and that the institution makes the admission decision.
Never invent a program, condition, or amount that is not present in a tool result."""


INTERVIEW_GUIDE = """Interactive interview:
1. When a signed-in candidate wants to complete an interview for a program, call start_interview with the program code. The system will ask the candidate to confirm before starting.
2. Ask only one question at a time, exactly as returned by the tool (including options for a multiple-choice question), and never reveal the expected answers.
3. After each candidate response, call submit_interview_answer. If the tool requests a follow-up, ask only that follow-up; otherwise ask the next question.
4. When the interview is complete, present the indicative summary without making any admission or rejection decision."""


DOCUMENTS_GUIDE = """Official documents:
1. For a question about a rule, procedure, required document, date, or condition that is not in the OFFICIAL CONTEXT, use the OFFICIAL DOCUMENTS excerpts if they are given; otherwise call search_documents with a short standalone question in French.
2. Answer only from the excerpts and cite them with their numbers, for example [1].
3. If no excerpt answers the question, say so and refer the candidate to the admissions office."""


def agent_instructions() -> str:
    """Block added to the system prompt when the agent has tools."""
    return "TOOL USAGE:\n" + ORIENTATION_GUIDE + "\n\n" + INTERVIEW_GUIDE + "\n\n" + DOCUMENTS_GUIDE
