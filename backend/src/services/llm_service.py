"""
LLM service for AI-powered agent file analysis (T068).
Uses VIO API with Claude 4.5 Sonnet and Claude 3.5 Sonnet fallback on RateLimitError.
"""
import json
import re
from typing import List, Optional

try:
    import openai
    HAS_OPENAI = True
except ImportError:
    HAS_OPENAI = False
    openai = None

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
    '"name" (short 2-5 word action-oriented agent name, max 80 chars, alphanumeric/spaces/hyphens/underscores only; '
    "NO emoji, NO symbols, NO leading punctuation — plain text only; "
    "IMPORTANT: if the file has YAML frontmatter with a 'name:' field, use that value as the agent name (stripped of quotes); "
    "otherwise derive a meaningful name from the agent's actual purpose and capabilities — "
    "do NOT use structural section headings like 'Role', 'Tool Suite', 'Workflow', 'Instructions', 'Context', 'Guidelines', 'Overview', 'Copilot Instructions', 'Configuration', 'Constraints'; "
    "example good names: 'Code Review Assistant', 'Confluence Manager', 'Test Generator', 'Bug Fixer'), "
    '"description" (concise one-paragraph summary of what the agent does, max 500 chars; '
    "you MUST generate this even if the file is brief — describe the agent's purpose and capabilities), "
    '"category" (one of: requirements, design, implementation, module-integration-test, system-test, processes, others — these are ASPICE V-Model phases), '
    '"contributors" (JSON array of contributor names, GitHub usernames like @user, or email '
    'addresses extracted from the file content; empty array [] if none are found), '
    '"manual" (markdown-formatted usage guide for this agent, max 2000 chars; '
    "you MUST generate this — include these sections: "
    "## Usage (how to invoke and interact with the agent), "
    "## Examples (2-3 concrete example prompts), "
    "## Installation (REQUIRED: step-by-step instructions for where to place each attached file so VS Code can pick it up — "
    "agent .md files go in `.github/` or `.vscode/`, "
    "skill .md files go in `.github/skills/`, "
    "tool scripts (.py/.bat/.sh/.ps1) go in `.github/tools/` or a project subfolder; "
    "list every attached file with its recommended destination path), "
    "## Tips (best practices and advanced usage)), "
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

    # --- name: YAML frontmatter 'name:' first, then headings, then filename ---
    # Skip generic structural headings that aren't meaningful agent names
    _SKIP_HEADINGS = {
        "role", "object", "role and object", "instructions", "overview",
        "introduction", "context", "rules", "guidelines", "copilot instructions",
        "agent instructions", "system prompt", "prompt", "background", "description",
        "tool suite", "workflow", "constraints", "configuration",
    }
    name = ""
    # Priority 1: explicit 'name:' or 'title:' in YAML frontmatter
    fm_match_early = re.search(r"^---\s*\n(.*?)\n---", content, re.DOTALL)
    if fm_match_early:
        fm_name_m = re.search(r'^(?:name|title)\s*:\s*["\']?(.+?)["\']?\s*$',
                              fm_match_early.group(1), re.MULTILINE | re.IGNORECASE)
        if fm_name_m:
            candidate = fm_name_m.group(1).strip()[:80]
            candidate_norm = re.sub(r"[^\w\s]", "", candidate, flags=re.UNICODE).strip().lower()
            if candidate_norm not in _SKIP_HEADINGS and len(candidate) > 2:
                name = candidate
    # Priority 2: first meaningful # or ## heading (only if frontmatter gave nothing)
    if not name:
        for line in lines[:40]:
            stripped = line.strip()
            if stripped.startswith("# "):
                candidate = stripped[2:].strip()[:80]
                candidate_norm = re.sub(r"[^\w\s]", "", candidate, flags=re.UNICODE).strip().lower()
                if candidate_norm not in _SKIP_HEADINGS and len(candidate) > 3:
                    name = candidate
                    break
            if stripped.startswith("## ") and not name:
                candidate = stripped[3:].strip()[:80]
                candidate_norm = re.sub(r"[^\w\s]", "", candidate, flags=re.UNICODE).strip().lower()
                if candidate_norm not in _SKIP_HEADINGS and len(candidate) > 3:
                    name = candidate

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
    category = "others"
    if any(k in content_lower for k in ("requirement", "user story", "use case", "stakeholder", "specification")):
        category = "requirements"
    elif any(k in content_lower for k in ("architecture", "design", "uml", "diagram", "component", "interface")):
        category = "design"
    elif any(k in content_lower for k in ("implement", "code", "develop", "build", "refactor", "debug", "fix")):
        category = "implementation"
    elif any(k in content_lower for k in ("unit test", "module test", "integration test", "jest", "pytest", "coverage")):
        category = "module-integration-test"
    elif any(k in content_lower for k in ("system test", "e2e", "end-to-end", "acceptance test", "validation")):
        category = "system-test"
    elif any(k in content_lower for k in ("process", "workflow", "ci", "cd", "pipeline", "release", "deploy")):
        category = "processes"
    if category not in VALID_CATEGORIES:
        category = "others"

    # --- contributors: look for author/contributors in frontmatter ---
    contributors: list = []
    author_m = re.search(r"^(?:author|contributors?)\s*:\s*(.+)$", content, re.MULTILINE | re.IGNORECASE)
    if author_m:
        raw = author_m.group(1).strip("\"' []")
        if raw:
            contributors = [c.strip() for c in re.split(r"[,;]", raw) if c.strip()][:5]
    # Always ensure name ends with 'Agent'
    if name and not name.lower().endswith('agent'):
        name = (name + ' Agent')[:80]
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
    VALID_CATEGORIES = {"requirements", "design", "implementation", "module-integration-test", "system-test", "processes", "others"}

    defaults = {
        "name": "",
        "description": "",
        "category": "others",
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
    # Strip emoji and leading/trailing symbols from the name
    name = re.sub(r"[\U0001F000-\U0001FFFF\U0001F300-\U0001F9FF\U00002600-\U000026FF\U00002700-\U000027BF\U0000FE00-\U0000FEFF]", "", name).strip()
    # If the cleaned name is a known structural heading, discard it
    _KNOWN_SKIP = {"role", "object", "role and object", "instructions", "overview",
                   "introduction", "context", "rules", "guidelines", "copilot instructions",
                   "agent instructions", "system prompt", "prompt", "background", "description"}
    if name.lower() in _KNOWN_SKIP:
        name = ""
    # If name is still empty, try extracting the first top-level heading from the manual
    if not name and manual:
        _manual_heading = re.search(r"^#\s+(.+)$", manual, re.MULTILINE)
        if _manual_heading:
            _candidate = _manual_heading.group(1).strip()[:80]
            _candidate_norm = re.sub(r"[^\w\s]", "", _candidate, flags=re.UNICODE).strip().lower()
            if _candidate_norm not in _KNOWN_SKIP and len(_candidate) > 3:
                name = _candidate
    # Always ensure name ends with 'Agent'
    if name and not name.lower().endswith('agent'):
        name = (name + ' Agent')[:80]
    name = name[:80]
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

    async def analyze_for_publish_form(
        self,
        agent_file_content: str,
        filename: str = "",
        skill_files: Optional[List[str]] = None,
        tool_files: Optional[List[str]] = None,
    ) -> dict:
        """
        Analyze an agent file and return form-fill data + validation result.

        Falls back to content extraction when LLM is unavailable.

        Returns:
            dict with keys: name, description, category, contributors, manual,
                            is_valid_vscode_agent, validation_message
        """
        user_message = f"## File: {filename}\n\n{agent_file_content}"

        # Append file listing so the LLM can generate installation steps
        if skill_files or tool_files:
            user_message += "\n\n## Attached Files"
            if skill_files:
                user_message += "\n### Skill Files\n" + "\n".join(f"- {f}" for f in skill_files)
            if tool_files:
                user_message += "\n### Tool Files\n" + "\n".join(f"- {f}" for f in tool_files)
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

    async def analyze_catalog_item(self, kind: str, name: str, git_path: str, content: str) -> dict:
        """
        Analyze a catalog item and return structured metadata.
        
        Returns:
            dict with keys: description, tags, maturity_status, etc.
        """
        user_message = f"## {kind.title()}: {name}\n## Path: {git_path}\n\n{content}"
        system_prompt = (
            "Analyze this catalog item and return a JSON object with: "
            '"description" (one-paragraph summary, max 500 chars), '
            '"tags" (list of relevant tags), '
            '"maturity_status" (one of: new, beta, ready, stable), '
            '"kind" (one of: agents, skills, scripts, mcp-servers, hooks, schedulers). '
            "Return ONLY the JSON object."
        )
        
        result = await self._call_with_fallback_prompt(system_prompt, user_message)
        
        text = result.strip()
        fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
        if fence_match:
            text = fence_match.group(1).strip()
        try:
            data = json.loads(text)
        except (json.JSONDecodeError, ValueError):
            data = {}
        
        return {
            "description": data.get("description", "")[:500],
            "tags": data.get("tags", []) if isinstance(data.get("tags"), list) else [],
            "maturity_status": data.get("maturity_status", "new"),
            "kind": kind,
        }


def fallback_catalog_analysis(kind: str, name: str, git_path: str, content: str) -> dict:
    """
    Fallback analysis for catalog items when LLM is unavailable.
    Extracts basic metadata directly from content.
    """
    description = ""
    for line in content.splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and not stripped.startswith("---"):
            description = stripped[:500]
            break
    
    # Tag heuristic based on content
    tags = []
    content_lower = content.lower()
    if "test" in content_lower:
        tags.append("testing")
    if "debug" in content_lower:
        tags.append("debugging")
    if "code" in content_lower or "agent" in content_lower:
        tags.append("code")
    if "productivity" in content_lower:
        tags.append("productivity")
    
    return {
        "description": description,
        "tags": tags,
        "maturity_status": "new",
        "kind": kind,
        }
