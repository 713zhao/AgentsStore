"""
File processor service (T069).
Orchestrates file validation, storage, and LLM metadata extraction for agent uploads.
"""
import os
import uuid
from typing import Optional
from fastapi import UploadFile

from .file_validator import FileValidationService
from .llm_service import LLMService
from ..logging_config import logger

# Directory where agent files are stored on disk
AGENT_FILES_DIR = os.environ.get("AGENT_FILES_DIR", "/tmp/agent_files")


class FileProcessorService:
    """
    Coordinates validation, disk storage, and LLM analysis of uploaded agent files.
    """

    def __init__(
        self,
        validator: Optional[FileValidationService] = None,
        llm: Optional[LLMService] = None,
    ):
        self._validator = validator or FileValidationService()
        self._llm = llm or LLMService()

    async def process_agent_upload(
        self,
        agent_file: UploadFile,
        skills_file: Optional[UploadFile] = None,
    ) -> dict:
        """
        Validate, save, and analyse the uploaded agent file(s).

        Returns:
            {
                "agent_file_path": str,
                "skills_file_path": str | None,
                "description": str,
                "manual": str,
            }
        """
        files_to_validate = [agent_file]
        if skills_file is not None:
            files_to_validate.append(skills_file)

        contents = await self._validator.validate_files(files_to_validate)

        agent_content = contents[0]
        skills_content = contents[1] if len(contents) > 1 else None

        # Save files to disk
        base_dir = await self._ensure_upload_dir()
        batch_id = str(uuid.uuid4())

        agent_file_path = await self._save_file(base_dir, batch_id, agent_file.filename, agent_content)
        skills_file_path: Optional[str] = None
        if skills_content is not None and skills_file is not None:
            skills_file_path = await self._save_file(base_dir, batch_id, skills_file.filename, skills_content)

        # LLM analysis
        agent_text = agent_content.decode("utf-8", errors="replace")
        skills_text = skills_content.decode("utf-8", errors="replace") if skills_content else None

        try:
            llm_result = await self._llm.analyze_agent_files(agent_text, skills_text)
        except Exception as exc:
            logger.warning("LLM analysis failed, using empty metadata", error=str(exc))
            llm_result = {"description": "", "manual": ""}

        return {
            "agent_file_path": agent_file_path,
            "skills_file_path": skills_file_path,
            "description": llm_result.get("description", ""),
            "manual": llm_result.get("manual", ""),
        }

    async def _ensure_upload_dir(self) -> str:
        os.makedirs(AGENT_FILES_DIR, exist_ok=True)
        return AGENT_FILES_DIR

    async def _save_file(self, base_dir: str, batch_id: str, filename: str, content: bytes) -> str:
        dir_path = os.path.join(base_dir, batch_id)
        os.makedirs(dir_path, exist_ok=True)
        file_path = os.path.join(dir_path, filename)
        with open(file_path, "wb") as fh:
            fh.write(content)
        logger.info("Saved agent file", path=file_path, size_bytes=len(content))
        return file_path
