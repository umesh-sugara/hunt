from fastapi import APIRouter, Depends, HTTPException, UploadFile, status
from pydantic import BaseModel

from hunt.auth.dependencies import get_current_user
from hunt.auth.models import User
from hunt.ingest import github, linkedin, resume
from hunt.ingest.builder import commit_persona
from hunt.persona.models import PersonaIn, PersonaOut
from hunt.persona.repo import PersonaRepo


router = APIRouter()


class GitHubIngestRequest(BaseModel):
    username: str


class LinkedInIngestRequest(BaseModel):
    raw: dict


@router.get("", response_model=PersonaOut)
async def get_persona(user: User = Depends(get_current_user)) -> PersonaOut:
    return PersonaRepo(str(user.id)).fetch()


@router.post("/ingest/resume", response_model=PersonaOut, status_code=status.HTTP_201_CREATED)
async def ingest_resume(
    file: UploadFile, user: User = Depends(get_current_user)
) -> PersonaOut:
    if file.content_type not in {"application/pdf", "text/plain"}:
        raise HTTPException(415, "only PDF or plain text resumes supported")
    raw = await file.read()
    if file.content_type == "application/pdf":
        persona = await resume.parse_pdf(raw)
    else:
        persona = await resume.parse_text(raw.decode("utf-8", errors="replace"))
    commit_persona(str(user.id), persona)
    return PersonaRepo(str(user.id)).fetch()


@router.post("/ingest/github", response_model=PersonaOut, status_code=status.HTTP_201_CREATED)
async def ingest_github(
    req: GitHubIngestRequest, user: User = Depends(get_current_user)
) -> PersonaOut:
    projects = await github.fetch_user_repos(req.username)
    persona = PersonaIn(projects=projects)
    commit_persona(str(user.id), persona)
    return PersonaRepo(str(user.id)).fetch()


@router.post("/ingest/linkedin", response_model=PersonaOut, status_code=status.HTTP_201_CREATED)
async def ingest_linkedin(
    req: LinkedInIngestRequest, user: User = Depends(get_current_user)
) -> PersonaOut:
    persona = linkedin.normalize(req.raw)
    commit_persona(str(user.id), persona)
    return PersonaRepo(str(user.id)).fetch()
