"""Generate five cross-industry sample resume PDFs for accuracy testing.

Each resume deliberately mirrors one of the non-tech SAMPLE_JOBS in
app/services/agent_service.py (nurse, marketer, accountant, designer, sales),
so tools/test_resume_accuracy.py can measure the pipeline end to end with a
known ground truth: which role, city, skills, and best-match job each PDF
should produce.

Run:  python tools/generate_test_resumes.py
Output: output/pdf/sample_<role>_resume.pdf (5 files)
"""

from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer


OUTPUT_DIR = Path("output/pdf")


def _styles() -> dict:
    styles = getSampleStyleSheet()
    navy = colors.HexColor("#17365D")
    slate = colors.HexColor("#354052")
    muted = colors.HexColor("#65758B")
    body = ParagraphStyle(
        "Body",
        parent=styles["BodyText"],
        fontName="Helvetica",
        fontSize=8.7,
        leading=11.3,
        textColor=colors.HexColor("#263238"),
        spaceAfter=2,
    )
    return {
        "name": ParagraphStyle(
            "Name", parent=styles["Title"], fontName="Helvetica-Bold", fontSize=20,
            leading=23, alignment=TA_CENTER, textColor=navy, spaceAfter=3,
        ),
        "role": ParagraphStyle(
            "Role", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=10.5,
            leading=13, alignment=TA_CENTER, textColor=slate, spaceAfter=3,
        ),
        "contact": ParagraphStyle(
            "Contact", parent=styles["Normal"], fontName="Helvetica", fontSize=8.5,
            leading=11, alignment=TA_CENTER, textColor=muted, spaceAfter=8,
        ),
        "section": ParagraphStyle(
            "Section", parent=styles["Heading2"], fontName="Helvetica-Bold", fontSize=10,
            leading=12, textColor=navy, spaceBefore=5, spaceAfter=3,
        ),
        "body": body,
        "job": ParagraphStyle(
            "Job", parent=body, fontName="Helvetica-Bold", fontSize=9.2, leading=11.5,
            textColor=slate, spaceBefore=2, spaceAfter=2,
        ),
        "bullet": ParagraphStyle(
            "Bullet", parent=body, leftIndent=10, firstLineIndent=-6,
            bulletIndent=2, spaceAfter=1.2,
        ),
    }


# Each spec: header block, then (kind, text) items. kind is one of
# section | body | job | bullet.
RESUMES = [
    {
        "filename": "sample_registered_nurse_resume.pdf",
        "name": "PRIYA NAIR",
        "role": "Registered Nurse",
        "contact": "Chennai, Tamil Nadu | +91 90000 11111 | priya.nair@example.com",
        "items": [
            ("section", "PROFESSIONAL SUMMARY"),
            ("body",
             "Registered Nurse having 5 years of bedside experience across multi-speciality and "
             "emergency wards. Skilled in patient care, clinical documentation, medication "
             "administration, and mentoring junior nursing staff."),
            ("section", "CORE SKILLS"),
            ("body",
             "Patient Care | Clinical Documentation | Medical Records | First Aid | Nursing | "
             "IV Therapy | Communication | Teamwork | Time Management"),
            ("section", "PROFESSIONAL EXPERIENCE"),
            ("job", "Staff Nurse | CareWell Multi-Speciality Hospital, Chennai | Jun 2022 - Present"),
            ("bullet", "• Delivered patient care for a 40-bed medical-surgical ward with a 1:8 nurse-to-patient ratio."),
            ("bullet", "• Maintained clinical documentation and medical records for 200+ admissions monthly with zero audit findings."),
            ("bullet", "• Trained 6 junior nurses on first aid, triage, and emergency response protocols."),
            ("bullet", "• Reduced medication administration errors by 30% by introducing a double-verification checklist."),
            ("job", "Junior Nurse | Sunrise Clinic, Chennai | May 2020 - May 2022"),
            ("bullet", "• Assisted in outpatient procedures and managed vitals monitoring for 60+ patients daily."),
            ("bullet", "• Organized vaccination drives covering 1,500+ community members."),
            ("section", "EDUCATION"),
            ("body", "B.Sc. Nursing | The Tamil Nadu Dr. M.G.R. Medical University | 2016 - 2020"),
            ("section", "CERTIFICATIONS"),
            ("body", "Basic Life Support (BLS) and First Aid | Indian Red Cross Society | 2023"),
        ],
    },
    {
        "filename": "sample_digital_marketing_resume.pdf",
        "name": "ARJUN MEHTA",
        "role": "Digital Marketing Specialist",
        "contact": "Mumbai, Maharashtra | +91 90000 22222 | arjun.mehta@example.com",
        "items": [
            ("section", "PROFESSIONAL SUMMARY"),
            ("body",
             "Digital Marketing Specialist bringing 3 years of experience running SEO, social media, "
             "and email marketing campaigns for D2C brands. Data-driven: plans budgets and "
             "measures everything in Google Analytics."),
            ("section", "CORE SKILLS"),
            ("body",
             "SEO | SEM | Social Media | Content Writing | Copywriting | Google Analytics | "
             "Google Ads | Email Marketing | Branding | Market Research"),
            ("section", "PROFESSIONAL EXPERIENCE"),
            ("job", "Digital Marketing Executive | GlowKart, Mumbai | Aug 2023 - Present"),
            ("bullet", "• Improved organic traffic by 85% in 9 months through SEO audits, content clusters, and link building."),
            ("bullet", "• Managed social media calendars across 4 platforms, growing followers from 12K to 45K."),
            ("bullet", "• Launched email marketing automations that lifted repeat purchases by 22%."),
            ("bullet", "• Built Google Analytics dashboards to track campaign ROI across 15+ monthly campaigns."),
            ("job", "Marketing Associate | AdSpring Agency, Mumbai | Jul 2022 - Jul 2023"),
            ("bullet", "• Wrote content writing briefs and ad copy for 10 retainer clients across finance and lifestyle."),
            ("bullet", "• Ran Google Ads search campaigns delivering a 3.2x average return on ad spend."),
            ("section", "EDUCATION"),
            ("body", "B.M.S. (Marketing) | University of Mumbai | 2019 - 2022"),
            ("section", "CERTIFICATIONS"),
            ("body", "Google Analytics Individual Qualification | Google | 2024"),
        ],
    },
    {
        "filename": "sample_accountant_resume.pdf",
        "name": "SNEHA KULKARNI",
        "role": "Accountant",
        "contact": "Delhi | +91 90000 33333 | sneha.kulkarni@example.com",
        "items": [
            ("section", "PROFESSIONAL SUMMARY"),
            ("body",
             "Accountant offering 4 years of experience in bookkeeping, GST compliance, and monthly "
             "financial reporting for trading and services firms. Comfortable owning the books "
             "end to end in Tally and Excel."),
            ("section", "CORE SKILLS"),
            ("body",
             "Tally ERP 9 | GST | Bookkeeping | Taxation | Payroll | Auditing | Excel | "
             "Budgeting | Financial Analysis | Accounting"),
            ("section", "PROFESSIONAL EXPERIENCE"),
            ("job", "Senior Accounts Executive | Mehra Trading Co., Delhi | Apr 2022 - Present"),
            ("bullet", "• Managed complete bookkeeping in Tally for a firm of 2.5 Cr annual turnover."),
            ("bullet", "• Filed monthly GST returns (GSTR-1, GSTR-3B) for 3 group entities with zero late fees in 3 years."),
            ("bullet", "• Processed payroll for 45 employees including TDS computation and Form 16 issuance."),
            ("bullet", "• Supported statutory auditing by preparing schedules that cut audit closure time by 2 weeks."),
            ("job", "Accounts Assistant | Kapoor & Associates, Delhi | Jun 2020 - Mar 2022"),
            ("bullet", "• Reconciled bank statements and vendor ledgers in Excel for 20+ clients monthly."),
            ("bullet", "• Prepared income tax and taxation workings for individual and partnership filings."),
            ("section", "EDUCATION"),
            ("body", "B.Com (Hons) | Delhi University | 2017 - 2020"),
            ("section", "CERTIFICATIONS"),
            ("body", "Tally ERP 9 with GST Certification | NIIT | 2021"),
        ],
    },
    {
        "filename": "sample_graphic_designer_resume.pdf",
        "name": "ROHAN DAS",
        "role": "Graphic Designer",
        "contact": "Bengaluru, Karnataka (open to remote) | +91 90000 44444 | rohan.das@example.com",
        "items": [
            ("section", "PROFESSIONAL SUMMARY"),
            ("body",
             "Graphic Designer offering 2 years of experience creating brand identities, social "
             "creatives, and marketing collateral. Strong portfolio across print and digital, "
             "comfortable working directly with founders and marketing teams."),
            ("section", "CORE SKILLS"),
            ("body",
             "Photoshop | Illustrator | InDesign | Figma | Canva | Graphic Design | "
             "Video Editing | Wireframing | Branding | Typography"),
            ("section", "PROFESSIONAL EXPERIENCE"),
            ("job", "Graphic Designer | Studio Kaleido, Bengaluru | Sep 2023 - Present"),
            ("bullet", "• Designed 300+ social creatives in Photoshop and Illustrator for 8 retainer brands."),
            ("bullet", "• Produced brand identity kits (logo, palette, guidelines) for 5 startups from brief to delivery."),
            ("bullet", "• Created landing-page mockups in Figma that improved client sign-off speed by 40%."),
            ("bullet", "• Delivered short-form video editing for product launches viewed 500K+ times."),
            ("job", "Design Intern | Craftly Media, Bengaluru | Jan 2023 - Aug 2023"),
            ("bullet", "• Built templates in Canva enabling the content team to self-serve 50+ posts monthly."),
            ("bullet", "• Retouched product photography and prepared print-ready files in InDesign."),
            ("section", "EDUCATION"),
            ("body", "B.Des in Communication Design | Srishti Manipal Institute | 2019 - 2023"),
            ("section", "PORTFOLIO"),
            ("body", "behance.net/rohandas-design | dribbble.com/rohandas"),
        ],
    },
    {
        "filename": "sample_sales_executive_resume.pdf",
        "name": "KAVYA REDDY",
        "role": "Sales Executive",
        "contact": "Hyderabad, Telangana | +91 90000 55555 | kavya.reddy@example.com",
        "items": [
            ("section", "PROFESSIONAL SUMMARY"),
            ("body",
             "Sales Executive bringing 3 years of B2B sales experience in SaaS and office supplies. "
             "Consistent quota-beater who owns the full cycle: lead generation, demos, "
             "negotiation, and closing."),
            ("section", "CORE SKILLS"),
            ("body",
             "Sales | B2B | Lead Generation | Negotiation | CRM (Salesforce) | Cold Calling | "
             "Communication | Presentation | Market Research | Customer Service"),
            ("section", "PROFESSIONAL EXPERIENCE"),
            ("job", "Sales Executive | CloudDesk Software, Hyderabad | Oct 2023 - Present"),
            ("bullet", "• Generated 40+ qualified B2B leads monthly through cold calling, LinkedIn outreach, and referrals."),
            ("bullet", "• Closed 1.2 Cr in new business in FY25, finishing at 118% of annual quota."),
            ("bullet", "• Maintained CRM hygiene in Salesforce with 100% next-step coverage across 200+ open opportunities."),
            ("bullet", "• Led pricing negotiation on 15 enterprise renewals, protecting margin on every deal."),
            ("job", "Inside Sales Associate | OfficeMart, Hyderabad | Jul 2022 - Sep 2023"),
            ("bullet", "• Handled 60+ outbound calls daily and booked 25 demos monthly for field reps."),
            ("bullet", "• Improved lead-to-demo conversion by 20% by qualifying with a BANT checklist."),
            ("section", "EDUCATION"),
            ("body", "B.B.A. | Osmania University | 2019 - 2022"),
            ("section", "CERTIFICATIONS"),
            ("body", "Salesforce Sales Operations Foundations | Trailhead | 2024"),
        ],
    },
]


def build_resume(spec: dict) -> Path:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = OUTPUT_DIR / spec["filename"]
    s = _styles()

    doc = SimpleDocTemplate(
        str(out_path),
        pagesize=A4,
        rightMargin=16 * mm,
        leftMargin=16 * mm,
        topMargin=12 * mm,
        bottomMargin=12 * mm,
        title=f"Sample {spec['role']} Resume",
        author="Sample Candidate",
    )

    story = [
        Paragraph(spec["name"], s["name"]),
        Paragraph(spec["role"], s["role"]),
        Paragraph(spec["contact"], s["contact"]),
    ]
    for kind, text in spec["items"]:
        story.append(Paragraph(text, s[kind]))
    story.append(Spacer(1, 1 * mm))
    story.append(
        Paragraph(
            "Sample resume for application testing - replace fictional details before real-world use.",
            s["contact"],
        )
    )
    doc.build(story)
    return out_path


if __name__ == "__main__":
    for resume_spec in RESUMES:
        path = build_resume(resume_spec)
        print(f"wrote {path}")
