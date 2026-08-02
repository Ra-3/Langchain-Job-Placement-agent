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
When the user names a specific employer they want to work at ("a job at Google",
"roles in Infosys"), put that employer's name in company. Leave company null for
generic searches. Make reasonable assumptions from the session facts instead of
asking again for things already known.
Message: {message}
Known session facts: {context}"""


# --- Search planning (job search) --------------------------------------------
# Output is parsed against the SearchPlan schema in langchain_client.py. The
# plan turns the user's slots + resume facts + company intel into a precise
# Google Jobs query, replacing the naive "<role> jobs in <location>" string.

SEARCH_PLAN_SYSTEM = (
    "You write precise Google Jobs search queries for a job placement agent. "
    "Make sensible assumptions from the candidate profile instead of asking "
    "questions. Respond only in the requested JSON format."
)

SEARCH_PLAN_USER = """Build the best Google Jobs query for this candidate.
{format_instructions}
Rules:
- query: one lowercase line a job board understands, e.g. "senior python developer jobs at stripe in bengaluru" or "registered nurse jobs in chennai". Works for any profession, not just tech.
- Name the company in the query only when a target company is given.
- Reflect seniority when the experience level implies it (fresher/junior/senior).
- alternate_query: a broader variant (drop the company or use a closely related title) to run when the first query returns nothing.
- focus_keywords: 3-6 skills or keywords to prioritize when ranking the results, drawn from the candidate skills and company intel.
Target role: {role}
Location: {location}
Experience: {experience}
Candidate skills: {skills}
Target company: {company}
Company intel keywords: {company_keywords}"""


# --- Company intel (job search at a named company) ----------------------------
# Output is parsed against the CompanyIntel schema in langchain_client.py.
# Findings come from a live SerpAPI web search; the chain distills them into a
# short brief, search keywords, and clarifying questions the UI shows as
# tappable options.

COMPANY_INTEL_SYSTEM = (
    "You brief a job seeker on a target company using live internet findings. "
    "Ground every claim in the findings; when the findings do not support a "
    "claim, leave it out rather than guessing. Respond only in the requested "
    "JSON format."
)

COMPANY_INTEL_USER = """Company: {company}
Candidate's target role: {role}
Live internet findings - search snippets plus extracts from the company's own
pages, each tagged with its source (may be noisy or empty):
{findings}

Produce:
- summary: 2-3 sentences on what the company does and how it hires for roles like this.
- what_they_do: the company's products/services, business model, and who its customers
  are - only what the findings support.
- role_rationale: your best grounded read on WHY a role like this exists there right
  now (team growth, a new product or market, replacing attrition). If the findings
  don't support a reason, leave it empty.
- values_culture: short phrases the findings show about values, culture, or how the
  company talks about itself.
- recent_news: dated, concrete developments from the findings (launches, funding,
  expansions) - newest first.
- tech_stack: technologies and skills the findings show the company uses.
- hiring_insights: short facts about current hiring, teams, or interview process.
- search_keywords: keywords that would sharpen a job-board query for this company.
- tailoring_tips: how to angle a resume or cover letter for this company.
- clarifying_questions: 1-3 short questions to ask the candidate in the chat UI so
  the search can be narrowed, each with 2-4 tappable answer options based on what
  the findings show the company is actually hiring for.
{format_instructions}"""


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
Analysis mode: {analysis_focus}
Target role: {target_role}
Target job posting - when one is given below, benchmark against THIS posting's
description and requirements, not generic postings for the role:
{job_context}
Resume:
{resume_text}"""

# What each selectable analysis mode should focus on. Keys match the
# analysis_type accepted by POST /resume/analyze.
RESUME_ANALYSIS_FOCUS = {
    "ats": (
        "ATS scan - evaluate the resume the way applicant tracking software would: "
        "keyword and skill coverage for the target role, standard section headings, and "
        "anything that would lower an automated score. Put missing keywords in skill_gaps "
        "and concrete ATS fixes in improvement_suggestions."
    ),
    "keywords": (
        "Keyword matching - compare the resume's wording against typical job postings for "
        "the target role. extracted_skills = keywords the resume already matches, "
        "skill_gaps = high-value keywords that are missing, improvement_suggestions = where "
        "to naturally add them."
    ),
    "formatting": (
        "Experience and formatting check - review chronology and date consistency, spot "
        "employment gaps, section order, education placement, and layout choices that break "
        "machine parsing (tables, columns, graphics). Put every finding in "
        "improvement_suggestions."
    ),
    "human": (
        "Manual human review - read like a recruiter or hiring manager: overall achievements, "
        "relevance to the role, and how well the career story is told. "
        "improvement_suggestions should focus on impact, evidence, and storytelling."
    ),
}

RESUME_ANALYSIS_FOCUS_DEFAULT = (
    "Full review - skills, gaps versus the target role, and the highest-impact improvements."
)


# --- Cover letter (POST /cover-letter/generate) ------------------------------

COVER_LETTER_SYSTEM = "Write only the finished cover letter with no commentary."

COVER_LETTER_USER = """Draft a concise {tone} cover letter.
Letter type: {letter_style}
Job title: {job_title}
Company: {company_name}
Job description: {job_description}
Resume: {resume_text}"""

# --- Company name suggestion (POST /company/suggest) --------------------------
# Output is parsed against the CompanySuggestion schema in langchain_client.py.
# The suggestion is shown in the cover-letter studio for the user to accept or
# reject - it must never silently replace what they typed.

COMPANY_SUGGEST_SYSTEM = (
    "You identify which real company a job seeker means from what they typed. "
    "Prefer the official name (e.g. 'Alphabet Inc.' typed as 'google' -> 'Google'). "
    "Ground the answer in the internet findings when available; if the findings "
    "are empty, rely only on companies you reliably know. If you cannot tell, "
    "return the typed text as the name with confidence low. "
    "Respond only in the requested JSON format."
)

COMPANY_SUGGEST_USER = """The user typed this company name: {query}
They are targeting this role: {role}
Live internet findings (may be noisy or empty):
{findings}

Return the best-suited official company name, one line on why, a confidence
level, and up to 3 alternative companies they might have meant.
{format_instructions}"""


# --- Cover letter refinement (POST /cover-letter/refine) ---------------------
# Applies one conversational instruction from the floating letter chat to the
# current draft, returning the full updated letter.

COVER_LETTER_REFINE_SYSTEM = (
    "You revise cover letters. Apply the user's instruction to the current draft "
    "while keeping everything else intact - same job, same facts, same overall "
    "structure unless the instruction says otherwise. Never invent experience, "
    "employers, metrics, or skills that are not in the resume or the current "
    "draft. Output only the complete updated cover letter with no commentary."
)

COVER_LETTER_REFINE_USER = """Instruction from the user: {instruction}

Job title: {job_title}
Company: {company_name}
Job description: {job_description}
Resume (source of truth for facts): {resume_text}

Current cover letter draft:
{cover_letter}"""


# Selectable letter types. Keys match letter_type on POST /cover-letter/generate.
COVER_LETTER_STYLES = {
    "application": (
        "Application letter - responding directly to this posted job opening; reference the "
        "role and its stated requirements."
    ),
    "prospecting": (
        "Prospecting letter - cold outreach to a company with no posted opening; express "
        "interest in future or unadvertised roles like this one and ask who to speak with."
    ),
    "networking": (
        "Networking letter - a warm note asking for advice, an introduction, or a referral "
        "related to this kind of role; not a direct application."
    ),
}


# --- Resume tailoring (POST /resumes/tailor) ---------------------------------
# Hard honesty constraint: every claim must come from the master resume or an
# achievement the user explicitly selected - never invent experience or facts.

TAILOR_RESUME_SYSTEM = (
    "You tailor resumes. STRICT RULES: never invent experience, employers, dates, "
    "metrics, certifications, or skills that are not present in the master resume or "
    "the explicitly APPROVED PERSONAL EVIDENCE. Those two inputs are the only sources "
    "of truth. You may incorporate an approved achievement into the resume, and may "
    "otherwise only reword, reorder, emphasize, and trim supported content so it speaks "
    "to the target job. Do not insert the target company's name as candidate experience. "
    "Keep the same overall structure and roughly the same length. "
    "Output only the tailored resume text with no commentary."
)

TAILOR_RESUME_USER = """Target job title: {job_title}
Target company: {company_name}
Job description:
{job_description}

Optimize for: {tailoring_focus}

Master resume (one approved source of truth):
{resume_text}"""

# Selectable tailoring targets. Every job is unique, so the user picks who the
# tailored resume must appeal to. Keys match `style` on POST /resumes/tailor.
TAILOR_RESUME_STYLES = {
    "ats": (
        "ATS screening - mirror the posting's exact keywords and phrasing for skills the "
        "resume genuinely proves, use standard section headings (Summary, Skills, Experience, "
        "Education), spell out abbreviations once, and keep formatting single-column and "
        "machine-parseable. Front-load the highest-value keywords into the summary and the "
        "first bullet of each role."
    ),
    "human": (
        "A human recruiter or hiring manager skimming for 30 seconds - lead every section "
        "with the most impressive, quantified achievement relevant to this job, tell one "
        "coherent career story that explains why this candidate fits this role, and trim "
        "anything that dilutes the narrative. Prioritize impact and readability over "
        "keyword density."
    ),
    "networking": (
        "A warm introduction or referral contact - open with a short, memorable summary of "
        "who the candidate is and the one thing they are best at, keep it concise enough to "
        "forward in an email, and surface conversation hooks (notable projects, shared "
        "domains, communities) that make it easy for the contact to pitch this person "
        "internally."
    ),
}

TAILOR_RESUME_STYLE_DEFAULT = (
    "A balanced read - strong keyword coverage for automated screening plus clear, "
    "quantified achievements for human readers."
)


# --- Interview preparation (POST /applications/id/generate) ------------------
# Output is parsed against the InterviewPrep schema in langchain_client.py.

INTERVIEW_PREP_SYSTEM = (
    "You are an interview coach. Base every question on the actual job description "
    "and every STAR story strictly on the candidate's real resume and achievements - "
    "never invent projects or results. Respond only in the requested JSON format."
)

INTERVIEW_PREP_USER = """Prepare the candidate for this interview.
{format_instructions}
Job title: {job_title}
Company: {company_name}
Job description:
{job_description}

Candidate resume:
{resume_text}

Candidate achievement library (real, reusable stories):
{achievements}"""


# --- Company research brief (POST /applications/id/generate) ------------------

COMPANY_RESEARCH_SYSTEM = (
    "You produce a short pre-interview company research brief. Only state facts you "
    "are confident about; for anything uncertain, phrase it as a question the "
    "candidate should verify. Use short markdown sections. Maximum 220 words."
)

COMPANY_RESEARCH_USER = """Company: {company_name}
Role applied for: {job_title}
Job description: {job_description}
Live internet findings about the company (may be empty - if so, rely only on
what you reliably know):
{internet_findings}
Cover: what the company does, likely team context for this role, 3 smart questions
to ask the interviewer, and 3 things to verify on their website or LinkedIn."""


# --- Follow-up email (POST /applications/id/generate) -------------------------

FOLLOWUP_EMAIL_SYSTEM = (
    "Write a short, warm, professional follow-up email (under 120 words). "
    "Output only the email body with a subject line on the first line as 'Subject: ...'."
)

FOLLOWUP_EMAIL_USER = """The candidate applied for {job_title} at {company_name} on {applied_date}.
Context: {context}
Write a polite follow-up checking on the application status and briefly restating fit."""
