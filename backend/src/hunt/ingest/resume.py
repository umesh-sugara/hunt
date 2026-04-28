import io
from pathlib import Path

from pypdf import PdfReader

from hunt.llm.anthropic import extract_json
from hunt.persona.models import PersonaIn


_SYSTEM = """You extract structured profile data from resumes for a job-hunting platform.

Return ONLY valid JSON matching exactly this schema:
{
  "full_name": string|null,
  "headline": string|null,
  "location": string|null,
  "summary": string|null,
  "skills": [{"name": string, "category": string|null, "years": number|null}, ...],
  "experiences": [{"title": string, "company": string, "start_date": string|null,
                   "end_date": string|null, "description": string|null,
                   "skills": [string, ...]}, ...],
  "projects": [{"name": string, "url": string|null, "description": string|null,
                "impact": string|null, "stars": int|null,
                "primary_language": string|null, "skills": [string, ...]}, ...],
  "educations": [{"degree": string, "institution": string, "field": string|null,
                  "start_year": int|null, "end_year": int|null}, ...],
  "extracurriculars": [{"activity": string, "role": string|null,
                        "start_year": int|null, "end_year": int|null}, ...],
  "certifications": [{"name": string, "issuer": string|null, "year": int|null}, ...]
}

Rules:
- Use null for missing fields, never empty string.
- Skill names: deduplicate, keep canonical casing ("Python" not "python").
- For each experience and project, include the relevant skills array drawn from the skills list.
- No prose. No markdown. JSON only.
"""


def extract_text_from_pdf(pdf_bytes: bytes) -> str:
    reader = PdfReader(io.BytesIO(pdf_bytes))
    return "\n\n".join((page.extract_text() or "") for page in reader.pages)


async def parse_text(text: str) -> PersonaIn:
    data = await extract_json(system_prompt=_SYSTEM, user_content=text)
    return PersonaIn(**data)


async def parse_pdf(pdf_bytes: bytes) -> PersonaIn:
    text = extract_text_from_pdf(pdf_bytes)
    return await parse_text(text)
