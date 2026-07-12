from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer


OUTPUT = Path("output/pdf/sample_python_backend_resume.pdf")


def build_resume() -> None:
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    styles = getSampleStyleSheet()
    navy = colors.HexColor("#17365D")
    slate = colors.HexColor("#354052")
    muted = colors.HexColor("#65758B")

    name = ParagraphStyle(
        "Name",
        parent=styles["Title"],
        fontName="Helvetica-Bold",
        fontSize=20,
        leading=23,
        alignment=TA_CENTER,
        textColor=navy,
        spaceAfter=3,
    )
    role = ParagraphStyle(
        "Role",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=10.5,
        leading=13,
        alignment=TA_CENTER,
        textColor=slate,
        spaceAfter=3,
    )
    contact = ParagraphStyle(
        "Contact",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8.5,
        leading=11,
        alignment=TA_CENTER,
        textColor=muted,
        spaceAfter=8,
    )
    section = ParagraphStyle(
        "Section",
        parent=styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=10,
        leading=12,
        textColor=navy,
        borderColor=colors.HexColor("#B9C6D8"),
        borderWidth=0,
        borderPadding=(0, 0, 2, 0),
        spaceBefore=5,
        spaceAfter=3,
    )
    body = ParagraphStyle(
        "Body",
        parent=styles["BodyText"],
        fontName="Helvetica",
        fontSize=8.7,
        leading=11.3,
        textColor=colors.HexColor("#263238"),
        spaceAfter=2,
    )
    job = ParagraphStyle(
        "Job",
        parent=body,
        fontName="Helvetica-Bold",
        fontSize=9.2,
        leading=11.5,
        textColor=slate,
        spaceBefore=2,
        spaceAfter=2,
    )
    bullet = ParagraphStyle(
        "Bullet",
        parent=body,
        leftIndent=10,
        firstLineIndent=-6,
        bulletIndent=2,
        spaceAfter=1.2,
    )

    doc = SimpleDocTemplate(
        str(OUTPUT),
        pagesize=A4,
        rightMargin=16 * mm,
        leftMargin=16 * mm,
        topMargin=12 * mm,
        bottomMargin=12 * mm,
        title="Sample Python Backend Developer Resume",
        author="Sample Candidate",
    )

    story = [
        Paragraph("ARUN KUMAR", name),
        Paragraph("Python Backend Developer", role),
        Paragraph(
            "Bengaluru, Karnataka | +91 90000 00000 | arun.kumar@example.com | "
            "linkedin.com/in/arunkumar-dev | github.com/arunkumar-dev",
            contact,
        ),
        Paragraph("PROFESSIONAL SUMMARY", section),
        Paragraph(
            "Backend developer with 3 years of experience building reliable REST APIs and asynchronous services "
            "using Python, FastAPI, Django, PostgreSQL, and AWS. Experienced in API design, database optimization, "
            "automated testing, CI/CD, observability, and production troubleshooting in agile teams.",
            body,
        ),
        Paragraph("TECHNICAL SKILLS", section),
        Paragraph(
            "<b>Languages:</b> Python, SQL, JavaScript &nbsp;&nbsp;|&nbsp;&nbsp; "
            "<b>Backend:</b> FastAPI, Django, Flask, REST APIs, Pydantic, Celery<br/>"
            "<b>Data:</b> PostgreSQL, MySQL, Redis, SQLAlchemy, pandas &nbsp;&nbsp;|&nbsp;&nbsp; "
            "<b>Cloud/DevOps:</b> AWS, Docker, GitHub Actions, Linux<br/>"
            "<b>Quality:</b> Pytest, unit testing, integration testing, Git, Agile/Scrum",
            body,
        ),
        Paragraph("PROFESSIONAL EXPERIENCE", section),
        Paragraph("Software Engineer | TechNova Solutions, Bengaluru | Jul 2023 - Present", job),
        Paragraph("• Designed and maintained 15+ FastAPI endpoints for a multi-tenant workflow platform, serving 100K+ monthly requests.", bullet),
        Paragraph("• Reduced average API response time by 38% through PostgreSQL indexing, query tuning, and Redis caching.", bullet),
        Paragraph("• Built Celery-based background jobs for document processing, cutting synchronous request time by 60%.", bullet),
        Paragraph("• Added Pytest unit and integration suites that increased backend coverage from 62% to 87%.", bullet),
        Paragraph("• Containerized services with Docker and automated checks and deployments using GitHub Actions and AWS.", bullet),
        Paragraph("Associate Software Engineer | BrightLayer Technologies, Bengaluru | Jul 2022 - Jun 2023", job),
        Paragraph("• Developed Django REST Framework modules for customer onboarding, authentication, and reporting.", bullet),
        Paragraph("• Implemented role-based access controls and input validation, reducing authorization defects in QA.", bullet),
        Paragraph("• Collaborated with frontend and QA engineers to deliver biweekly releases and resolve production incidents.", bullet),
        Paragraph("PROJECTS", section),
        Paragraph("Personalized Job Placement Agent | Python, FastAPI, LangChain, React, PostgreSQL", job),
        Paragraph("• Built a session-aware career assistant that searches jobs, analyzes resumes, identifies skill gaps, and drafts tailored cover letters.", bullet),
        Paragraph("• Implemented PDF/DOCX/TXT resume ingestion, structured API responses, fallback handling, and automated tests.", bullet),
        Paragraph("Order Analytics API | FastAPI, PostgreSQL, Redis, Docker", job),
        Paragraph("• Created a documented analytics API with JWT authentication, cached aggregates, pagination, and containerized local deployment.", bullet),
        Paragraph("EDUCATION", section),
        Paragraph("Bachelor of Engineering in Computer Science | Visvesvaraya Technological University | 2018 - 2022", body),
        Paragraph("CERTIFICATIONS", section),
        Paragraph("AWS Certified Cloud Practitioner | Amazon Web Services | 2024", body),
        Spacer(1, 1 * mm),
        Paragraph("Sample resume for application testing - replace fictional details before real-world use.", contact),
    ]
    doc.build(story)


if __name__ == "__main__":
    build_resume()
