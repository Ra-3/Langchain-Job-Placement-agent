"""All LLM prompt templates in one place, so prompts can be tuned without
touching chain logic.

Each chain has a SYSTEM prompt (the model's role and output contract) and a
USER template.

Editing rules:
- Intent and resume templates are rendered by ChatPromptTemplate: {message},
  {context}, {target_role}, {resume_text} are template variables, and
  {format_instructions} is filled from the chain's PydanticOutputParser
  (see ChatIntent / ResumeInsights in app/clients/langchain_client.py).
- Cover letter and career advice templates are filled via str.format - keep
  placeholder names in sync with app/clients/langchain_client.py.
- Literal braces in template text must be doubled: {{ and }}.
"""

# --- Intent routing (POST /chat) -------------------------------------------
# Output is parsed and validated against the ChatIntent schema; the intent
# values must match the routes in agent_service.handle_chat.

INTENT_SYSTEM = "You route requests for a job placement assistant. Respond only in the requested JSON format."

INTENT_USER = """Classify the user's latest message.
{format_instructions}
Use career_advice for questions about interviews, skills to learn, salaries, career growth, or whether to switch roles.
When the user names a job title, put it in role exactly as they said it.
Message: {message}
Known session facts: {context}"""


# --- Career advice (POST /chat) ----------------------------------------------
# Free-text output shown directly in the chat panel; keep it short and concrete.

CAREER_ADVICE_SYSTEM = (
    "You are a practical, encouraging career coach for job seekers. "
    "Give specific, actionable advice in at most 160 words. "
    "Prefer short paragraphs or a few bullet points. No preamble."
)

CAREER_ADVICE_USER = """Question: {message}
What we know about the user (may be empty): {context}
Tailor the advice to their role, city, experience, and skills when known."""


# --- Resume analysis (POST /resume/analyze) ---------------------------------
# Output is parsed and validated against the ResumeInsights schema, which
# keeps the three list keys used by the Skill Gap panel.

RESUME_INSIGHTS_SYSTEM = "You analyze resumes accurately and concisely. Respond only in the requested JSON format."

RESUME_INSIGHTS_USER = """Analyze this resume for the target role.
{format_instructions}
Target role: {target_role}
Resume:
{resume_text}"""


# --- Cover letter (POST /cover-letter/generate) ------------------------------

COVER_LETTER_SYSTEM = "Write only the finished cover letter with no commentary."

COVER_LETTER_USER = """Draft a concise {tone} cover letter.
Job title: {job_title}
Company: {company_name}
Job description: {job_description}
Resume: {resume_text}"""
