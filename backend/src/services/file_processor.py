"""
File processor service (T069).
Orchestrates file validation, storage, and LLM metadata extraction for agent uploads.
"""
import os
import json
import uuid
import hashlib
from typing import Optional, List
from fastapi import UploadFile

from .file_validator import FileValidationService
from .llm_service import LLMService
from ..logging_config import logger


class FileProcessorService:
    """
    Coordinates validation, disk storage, and LLM analysis of uploaded agent files.
    Implements content-based deduplication for skills and tools files.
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
        agent_file: Optional[UploadFile] = None,
        skills_files: Optional[List[UploadFile]] = None,
        skill_folder_name: Optional[str] = None,
        tool_files: Optional[List[UploadFile]] = None,
        tool_folder_name: Optional[str] = None,
        agent_files_dir: str = "./data/agent_files",
    ) -> dict:
        """
        Validate, save, and analyse the uploaded agent file(s) with folder-based organization.
        
        Storage structure:
        - agents/ → agent.md files (one file per version)
        - skills/{skill_folder_name}/ → all skill files
        - tools/{tool_folder_name}/ → all tool files
        
        At least one of agent_file, skills_files, or tool_files must be provided.
        Skills and tools are organized by folder name (user-provided or folder name from upload).

        Returns:
            {
                "agent_file_path": str or None,
                "skills_folder_name": str or None,
                "tools_folder_name": str or None,
                "description": str,
                "manual": str,
            }
        """
        files_to_validate = []
        if agent_file:
            files_to_validate.append(agent_file)
        if skills_files:
            files_to_validate.extend(skills_files)
        if tool_files:
            files_to_validate.extend(tool_files)

        contents = await self._validator.validate_files(files_to_validate)

        content_idx = 0
        agent_content = None
        if agent_file:
            agent_content = contents[content_idx]
            content_idx += 1

        skills_contents = contents[content_idx:content_idx + len(skills_files or [])]
        content_idx += len(skills_files or [])
        tools_contents = contents[content_idx:]

        # Save files to disk
        base_dir = await self._ensure_upload_dir(agent_files_dir)

        # Save agent file to agents/ folder
        agent_file_path = None
        if agent_file and agent_content:
            agents_dir = os.path.join(base_dir, "agents")
            agent_file_path = await self._save_file_to_folder(agents_dir, agent_file.filename, agent_content)
        
        # Save skills files to skills/{folder_name}/ (all files in one folder)
        skills_folder_name = None
        if skills_files and skills_contents and skill_folder_name:
            skills_dir = os.path.join(base_dir, "skills", skill_folder_name)
            for skill_file, skill_content in zip(skills_files, skills_contents):
                await self._save_file_to_folder(skills_dir, skill_file.filename, skill_content)
            skills_folder_name = skill_folder_name
        
        # Save tools files to tools/{folder_name}/ (all files in one folder)
        tools_folder_name = None
        if tool_files and tools_contents and tool_folder_name:
            tools_dir = os.path.join(base_dir, "tools", tool_folder_name)
            for tool_file, tool_content in zip(tool_files, tools_contents):
                await self._save_file_to_folder(tools_dir, tool_file.filename, tool_content)
            tools_folder_name = tool_folder_name

        # LLM analysis (only analyze if agent file is provided)
        agent_text = None
        if agent_content:
            agent_text = agent_content.decode("utf-8", errors="replace")
        
        skills_text = None
        if skills_contents:
            skills_text = '\n\n'.join(
                c.decode("utf-8", errors="replace") for c in skills_contents
            )

        try:
            llm_result = await self._llm.analyze_agent_files(agent_text, skills_text)
        except Exception as exc:
            logger.warning("LLM analysis failed, using empty metadata", error=str(exc))
            llm_result = {"description": "", "manual": ""}

        return {
            "agent_file_path": agent_file_path,
            "skills_file_path": skills_folder_name,
            "tools_file_path": tools_folder_name,
            "skills_folder_name": skills_folder_name,
            "tools_folder_name": tools_folder_name,
            "description": llm_result.get("description", ""),
            "manual": llm_result.get("manual", ""),
        }

    async def _ensure_upload_dir(self, agent_files_dir: str) -> str:
        os.makedirs(agent_files_dir, exist_ok=True)
        return agent_files_dir

    async def _save_file_to_folder(self, dir_path: str, filename: str, content: bytes) -> str:
        """Save a file to the specified folder, creating folder if needed."""
        os.makedirs(dir_path, exist_ok=True)
        file_path = os.path.join(dir_path, filename)
        with open(file_path, "wb") as fh:
            fh.write(content)
        logger.info("Saved file to folder", path=file_path, size_bytes=len(content))
        return file_path
