"""
LLM service for AI-powered agent file analysis (T068).
Uses VIO API with Claude 4.5 Sonnet and Claude 3.5 Sonnet fallback on RateLimitError.
"""
import json
import re
from typing import Optional
import openai

from ..logging_config import logger
from ..external import vio_client

# Models will be loaded from VIO config
PRIMARY_MODEL = vio_client.PRIMARY_MODEL
FALLBACK_MODEL = vio_client.FALLBACK_MODEL
MAX_DESCRIPTION_LENGTH = 500

SYSTEM_PROMPT = (
    "You are a technical documentation assistant. Analyze the provided VS Code agent file(s) "
    "and return a JSON object with exactly two keys: "
    '"description" (a concise one-paragraph summary, max 500 characters) and '
    '"manual" (markdown-formatted usage instructions). '
    "Return ONLY the JSON object with no other text."
)

FORM_ANALYSIS_SYSTEM_PROMPT = (
    "You are a VS Code agent file analyzer. Analyze the provided file content and return a JSON "
    "object with exactly these keys: "
    '"name" (short agent name, max 80 chars, alphanumeric/spaces/hyphens/underscores only; '
    "derive it from the file's heading, title, or filename if no explicit name is given), "
    '"description" (concise one-paragraph summary of what the agent does, max 500 chars; '
    "you MUST generate this even if the file is brief — describe the agent's purpose and capabilities), "
    '"category" (one of: productivity, debugging, testing, formatting, documentation), '
    '"contributors" (JSON array of contributor names, GitHub usernames like @user, or email '
    'addresses extracted from the file content; empty array [] if none are found), '
    '"manual" (markdown-formatted step-by-step usage instructions for this agent, max 1500 chars; '
    "you MUST generate this — include ## Usage, ## Examples, ## Tips sections describing how to use the agent), "
    '"is_valid_vscode_agent" (boolean: true if this is a VS Code Copilot customization file such as '
    "an .instructions.md, .prompt.md, .agent.md, copilot-instructions.md, or a ZIP containing such "
    "files; false if it appears to be an unrelated document), "
    '"validation_message" (empty string if valid; brief explanation if is_valid_vscode_agent is false). '
    "Return ONLY the JSON object with no other text. Every field is required — do not omit any."
)



def _extract_from_content(content: str, filename: str = "") -> dict:
    """
    Extract basic agent metadata directly from file content without LLM.
    Used as a fallback when the LLM is unavailable or returns empty fields.
    """
    VALID_CATEGORIES = {"productivity", "debugging", "testing", "formatting", "documentation"}
    lines = content.splitlines()

    # --- name: first heading, then YAML frontmatter title, then filename ---
    name = ""
    for line in lines[:30]:
        stripped = line.strip()
        if stripped.startswith("# "):
            name = stripped[2:].strip()[:80]
            break
        if stripped.startswith("## ") and not name:
            name = stripped[3:].strip()[:80]

    if not name:
        fm_match = re.search(r"^---\s*\n(.*?)\n---", content, re.DOTALL)
        if fm_match:
            title_m = re.search(r"^(?:title|name)\s*:\s*(.+)$", fm_match.group(1), re.MULTILINE | re.IGNORECASE)
            if title_m:
                name = title_m.group(1).strip("\"' ")[:80]

    if not name and filename:
        name = re.sub(r"\.(?:md|zip|txt)$", "", filename, flags=re.IGNORECASE)
        name = re.sub(r"[-_]", " ", name).strip().title()[:80]

    # --- description: first substantial paragraph (skip frontmatter / headings) ---
    description = ""
    in_frontmatter = content.startswith("---")
    for line in lines:
        stripped = line.strip()
        if in_frontmatter:
            if stripped == "---" and line != content.split("\n")[0]:
                in_frontmatter = False
            continue
        if not stripped or stripped.startswith("#") or stripped.startswith("```") or stripped.startswith("<"):
            continue
        if len(stripped) > 30:
            description = stripped[:MAX_DESCRIPTION_LENGTH]
            break

    # --- manual: restructure file content as a basic manual ---
    # Take the first 1200 chars of the file as manual content
    manual_body = content[:1200].strip()
    manual = f"## Usage\n\n{manual_body}\n\n## Tips\n\n- Review the agent instructions above before using\n- Attach relevant files to your Copilot conversation for best results"

    # --- category: keyword heuristic ---
    content_lower = content.lower()
    category = "productivity"
    if any(k in content_lower for k in ("debug", "error", "exception", "breakpoint", "stack trace")):
        category = "debugging"
    elif any(k in content_lower for k in ("test", "unit test", "spec", "jest", "pytest", "coverage")):
        category = "testing"
    elif any(k in content_lower for k in ("format", "lint", "prettier", "eslint", "style guide")):
        category = "formatting"
    elif any(k in content_lower for k in ("doc", "comment", "readme", "documentation", "manual")):
        category = "documentation"
    if category not in VALID_CATEGORIES:
        category = "productivity"

    # --- contributors: look for author/contributors in frontmatter ---
    contributors: list = []
    author_m = re.search(r"^(?:author|contributors?)\s*:\s*(.+)$", content, re.MULTILINE | re.IGNORECASE)
    if author_m:
        raw = author_m.group(1).strip("\"' []")
        if raw:
            contributors = [c.strip() for c in re.split(r"[,;]", raw) if c.strip()][:5]

    return {
        "name": name,
        "description": description,
        "category": category,
        "contributors": contributors,
        "manual": manual[:1500],
        "is_valid_vscode_agent": True,
        "validation_message": "",
    }


def parse_llm_result(response_text: str) -> dict:
    """
    Extract description and manual from a raw LLM text response.

    Handles:
    - Clean JSON string
    - JSON embedded in ```json ... ``` markdown fence
    - Fallback to empty strings on any parse failure
    - Truncation of description at 500 chars
    """
    if not response_text or not response_text.strip():
        return {"description": "", "manual": ""}

    text = response_text.strip()

    # Strip markdown code fences if present
    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    if fence_match:
        text = fence_match.group(1).strip()

    try:
        data = json.loads(text)
    except (json.JSONDecodeError, ValueError):
        return {"description": "", "manual": ""}

    description = str(data.get("description") or "")
    manual = str(data.get("manual") or "")

    if len(description) > MAX_DESCRIPTION_LENGTH:
        description = description[:MAX_DESCRIPTION_LENGTH]

    return {"description": description, "manual": manual}


def parse_form_analysis(response_text: str) -> dict:
    """
    Extract form-fill fields and validation result from a raw LLM text response.

    Returns dict with keys: name, description, category, contributors,
    is_valid_vscode_agent, validation_message.
    Falls back to safe defaults on parse failure.
    """
    VALID_CATEGORIES = {"productivity", "debugging", "testing", "formatting", "documentation"}

    defaults = {
        "name": "",
        "description": "",
        "category": "productivity",
        "contributors": [],
        "manual": "",
        "is_valid_vscode_agent": True,
        "validation_message": "",
    }

    if not response_text or not response_text.strip():
        return defaults

    text = response_text.strip()
    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    if fence_match:
        text = fence_match.group(1).strip()

    try:
        data = json.loads(text)
    except (json.JSONDecodeError, ValueError):
        return defaults

    name = str(data.get("name") or "")[:80]
    description = str(data.get("description") or "")[:MAX_DESCRIPTION_LENGTH]
    category = str(data.get("category") or "productivity").lower()
    if category not in VALID_CATEGORIES:
        category = "productivity"
    manual = str(data.get("manual") or "")[:1500]
    is_valid = bool(data.get("is_valid_vscode_agent", True))
    validation_message = str(data.get("validation_message") or "")

    raw_contributors = data.get("contributors", [])
    if isinstance(raw_contributors, list):
        contributors = [str(c).strip() for c in raw_contributors if str(c).strip()][:20]
    else:
        contributors = []

    return {
        "name": name,
        "description": description,
        "category": category,
        "contributors": contributors,
        "manual": manual,
        "is_valid_vscode_agent": is_valid,
        "validation_message": validation_message,
    }


class LLMService:
    """Wraps the VIO API to analyze agent files and produce structured metadata."""

    def __init__(self):
        """Initialize LLM service with VIO client."""
        self._client = vio_client.client

    async def analyze_agent_files(
        self,
        agent_file_content: str,
        skills_file_content: Optional[str] = None,
    ) -> dict:
        """
        Call the LLM with agent file contents and return parsed metadata.

        Tries PRIMARY_MODEL first; falls back to FALLBACK_MODEL on RateLimitError.

        Returns:
            dict with keys: description, manual
        """
        user_message = self._build_user_message(agent_file_content, skills_file_content)

        result = await self._call_with_fallback(user_message)
        return parse_llm_result(result)

    async def analyze_for_publish_form(self, agent_file_content: str, filename: str = "") -> dict:
        """
        Analyze an agent file and return form-fill data + validation result.

        Falls back to content extraction when LLM is unavailable.

        Returns:
            dict with keys: name, description, category, contributors, manual,
                            is_valid_vscode_agent, validation_message
        """
        user_message = f"## File Content\n\n{agent_file_content}"
        llm_result = None
        try:
            raw = await self._call_with_fallback_prompt(FORM_ANALYSIS_SYSTEM_PROMPT, user_message)
            llm_result = parse_form_analysis(raw)
        except Exception as exc:
            logger.warning("LLM form analysis failed, using content fallback", error=str(exc))

        # Fill any empty fields from content extraction fallback
        fallback = _extract_from_content(agent_file_content, filename)
        if llm_result is None:
            return fallback

        # Patch empty fields with fallback values
        if not llm_result.get("name"):
            llm_result["name"] = fallback["name"]
        if not llm_result.get("description"):
            llm_result["description"] = fallback["description"]
        if not llm_result.get("manual"):
            llm_result["manual"] = fallback["manual"]
        if not llm_result.get("contributors"):
            llm_result["contributors"] = fallback["contributors"]

        return llm_result

    async def _call_with_fallback(self, user_message: str) -> str:
        """Try PRIMARY_MODEL, fall back to FALLBACK_MODEL on RateLimitError."""
        return await self._call_with_fallback_prompt(SYSTEM_PROMPT, user_message)

    async def _call_with_fallback_prompt(self, system_prompt: str, user_message: str) -> str:
        """Try PRIMARY_MODEL with a custom system prompt, fall back on RateLimitError."""
        try:
            return await self._call_model_with_prompt(PRIMARY_MODEL, system_prompt, user_message)
        except openai.RateLimitError:
            logger.warning(f"VIO rate limit hit, falling back to {FALLBACK_MODEL}")
            return await self._call_model_with_prompt(FALLBACK_MODEL, system_prompt, user_message)
        except Exception as exc:
            # Additional error handling for other VIO API errors
            logger.warning(f"LLM service error with {PRIMARY_MODEL}: {str(exc)}")
            try:
                return await self._call_model_with_prompt(FALLBACK_MODEL, system_prompt, user_message)
            except Exception as fallback_exc:
                logger.error(f"Fallback model also failed: {str(fallback_exc)}")
                raise

    async def _call_model(self, model: str, user_message: str) -> str:
        return await self._call_model_with_prompt(model, SYSTEM_PROMPT, user_message)

    async def _call_model_with_prompt(self, model: str, system_prompt: str, user_message: str) -> str:
        """Call VIO API with the specified model and prompts."""
        response_content, _ = await vio_client.ask_question(
            question=user_message,
            system_prompt=system_prompt,
            model=model,
            temperature=0.2,
            max_tokens=2500,
        )
        return response_content

    def _build_user_message(
        self,
        agent_file_content: str,
        skills_file_content: Optional[str],
    ) -> str:
        parts = [f"## Agent File\n\n{agent_file_content}"]
        if skills_file_content:
            parts.append(f"## Skills File\n\n{skills_file_content}")
        return "\n\n".join(parts)
