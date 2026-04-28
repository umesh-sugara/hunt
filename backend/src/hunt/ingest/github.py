import httpx

from hunt.config import get_settings
from hunt.persona.models import ProjectIn


GITHUB_API = "https://api.github.com"


async def fetch_user_repos(
    username: str,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> list[ProjectIn]:
    settings = get_settings()
    headers = {"Accept": "application/vnd.github+json"}
    if settings.github_token:
        headers["Authorization"] = f"Bearer {settings.github_token}"

    async with httpx.AsyncClient(
        base_url=GITHUB_API, headers=headers, transport=transport, timeout=15.0
    ) as client:
        r = await client.get(f"/users/{username}/repos", params={"per_page": 100, "sort": "updated"})
        r.raise_for_status()
        repos = r.json()

    out: list[ProjectIn] = []
    for repo in repos:
        if repo.get("fork") or repo.get("archived"):
            continue
        out.append(
            ProjectIn(
                name=repo["name"],
                url=repo.get("html_url"),
                description=repo.get("description"),
                stars=repo.get("stargazers_count"),
                primary_language=repo.get("language"),
                skills=[repo["language"]] if repo.get("language") else [],
            )
        )
    return out
