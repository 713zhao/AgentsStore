"""
File validation service for agent file uploads
Enforces: 5MB individual file limit, 15MB total limit, type checking, malicious code scanning
"""
import re
from typing import List, Optional
from fastapi import UploadFile
from ..logging_config import logger

# Size limits (bytes)
MAX_INDIVIDUAL_FILE_SIZE = 5 * 1024 * 1024   # 5 MB
MAX_TOTAL_FILE_SIZE = 15 * 1024 * 1024        # 15 MB

# Allowed file extensions for agent uploads
# Agent files: .md, .txt, .zip
# Skill files: .md (markdown documentation)
# Tool files: Any common script/config extension
ALLOWED_FILE_TYPES = {
    "text/markdown": [".md"],
    "text/plain": [".md", ".txt"],
    "application/zip": [".zip"],
    "application/octet-stream": [".md", ".zip"],
}

ALLOWED_EXTENSIONS = {
    # Agent/Skill/Doc files
    ".md", ".txt", ".zip",
    # Python
    ".py", ".pyw", ".pyc",
    # Shell scripting
    ".sh", ".bash", ".zsh",
    # Windows scripting
    ".bat", ".cmd", ".ps1", ".psm1", ".psd1",
    # JavaScript/TypeScript
    ".js", ".ts", ".jsx", ".tsx", ".mjs",
    # Ruby
    ".rb",
    # Go
    ".go",
    # Java
    ".java", ".jar",
    # C#
    ".cs", ".csproj",
    # C/C++
    ".c", ".cpp", ".h", ".hpp", ".cc", ".cxx",
    # Configuration files
    ".yaml", ".yml", ".json", ".toml", ".xml", ".ini", ".conf", ".config",
    # Other common extensions
    ".example", ".env", ".sample", ".template",
    ".pl", ".php", ".rb", ".groovy", ".scala",
    ".rs", ".swift", ".kt", ".gradle",
}

# Patterns that indicate potentially malicious content in markdown files
MALICIOUS_PATTERNS = [
    # Script injection
    r"<script[^>]*>.*?</script>",
    r"javascript:",
    # Command injection attempts in shell code blocks
    r"```[a-z]*\n.*?\brm\s+-rf\s+/",
    r"```[a-z]*\n.*?\bformat\s+[c-z]:",
    # Suspicious shell commands in code blocks
    r"```(bash|sh|powershell|cmd)\n.*?(wget|curl)\s+.*?\|\s*(bash|sh|python)",
]

COMPILED_PATTERNS = [re.compile(p, re.IGNORECASE | re.DOTALL) for p in MALICIOUS_PATTERNS]


class FileValidationError(Exception):
    """Raised when file validation fails."""
    
    def __init__(self, message: str, code: str = "FILE_VALIDATION_ERROR"):
        self.message = message
        self.code = code
        super().__init__(message)


class FileValidationService:
    """Validates uploaded agent files for size, type, and content safety."""

    async def validate_single_file(
        self, file: UploadFile, allowed_extensions: Optional[set] = None
    ) -> bytes:
        """
        Validate a single uploaded file.
        
        Args:
            file: FastAPI UploadFile object
            allowed_extensions: Set of allowed extensions (defaults to ALLOWED_EXTENSIONS)
        
        Returns:
            File content as bytes
        
        Raises:
            FileValidationError: If validation fails
        """
        if allowed_extensions is None:
            allowed_extensions = ALLOWED_EXTENSIONS

        # Check filename
        if not file.filename:
            raise FileValidationError("File must have a filename", "NO_FILENAME")

        # Check extension
        ext = self._get_extension(file.filename)
        if ext not in allowed_extensions:
            raise FileValidationError(
                f"File extension '{ext}' is not allowed. Allowed extensions: {', '.join(allowed_extensions)}",
                "INVALID_FILE_TYPE",
            )

        # Read content. Some upstream handlers may have already consumed the stream,
        # so retry once from the beginning before treating it as empty.
        content = await file.read()
        if len(content) == 0:
            await file.seek(0)
            content = await file.read()
        await file.seek(0)  # Reset file position for downstream consumers

        # Check empty file
        if len(content) == 0:
            raise FileValidationError(
                f"File '{file.filename}' is empty and cannot be uploaded",
                "EMPTY_FILE",
            )

        # Check individual file size
        if len(content) > MAX_INDIVIDUAL_FILE_SIZE:
            size_mb = len(content) / (1024 * 1024)
            raise FileValidationError(
                f"File '{file.filename}' is {size_mb:.1f}MB, exceeds 5MB limit",
                "FILE_TOO_LARGE",
            )

        # Scan for malicious content (for text files)
        if ext in {".md", ".txt"}:
            self._scan_for_malicious_content(content.decode("utf-8", errors="replace"), file.filename)

        return content

    async def validate_files(self, files: List[UploadFile]) -> List[bytes]:
        """
        Validate a list of files and enforce the 15MB cumulative total size cap.

        Returns:
            List of file content bytes in the same order as input

        Raises:
            FileValidationError: If any file fails validation or total exceeds 15MB
        """
        results: List[bytes] = []
        total_size = 0
        for file in files:
            content = await self.validate_single_file(file)
            total_size += len(content)
            if total_size > MAX_TOTAL_FILE_SIZE:
                total_mb = total_size / (1024 * 1024)
                raise FileValidationError(
                    f"total upload size {total_mb:.1f}MB exceeds 15MB limit",
                    "TOTAL_SIZE_EXCEEDED",
                )
            results.append(content)
        return results

    async def validate_agent_files(
        self, files: List[UploadFile]
    ) -> dict:
        """
        Validate a set of agent files (agent.md, skills.md, tools, etc.).
        
        Args:
            files: List of uploaded files
        
        Returns:
            Dict mapping filename to content bytes
        
        Raises:
            FileValidationError: If any validation fails
        """
        if not files:
            raise FileValidationError("At least one file is required", "NO_FILES")

        total_size = 0
        file_contents = {}

        for file in files:
            content = await self.validate_single_file(file)
            total_size += len(content)
            file_contents[file.filename] = content

            # Check cumulative total size
            if total_size > MAX_TOTAL_FILE_SIZE:
                total_mb = total_size / (1024 * 1024)
                raise FileValidationError(
                    f"Total upload size {total_mb:.1f}MB exceeds 15MB limit",
                    "TOTAL_SIZE_EXCEEDED",
                )

        logger.info(
            "Files validated successfully",
            file_count=len(files),
            total_size_kb=total_size // 1024,
        )
        return file_contents

    def _get_extension(self, filename: str) -> str:
        """Extract lowercase file extension."""
        if "." not in filename:
            return ""
        return "." + filename.rsplit(".", 1)[-1].lower()

    def _scan_for_malicious_content(self, content: str, filename: str) -> None:
        """
        Scan text content for potentially malicious patterns.
        
        Raises:
            FileValidationError: If suspicious content is found
        """
        for pattern in COMPILED_PATTERNS:
            if pattern.search(content):
                logger.warning(
                    "Suspicious content detected in uploaded file",
                    filename=filename,
                    pattern=pattern.pattern[:50],
                )
                raise FileValidationError(
                    f"File '{filename}' contains malicious or security-risk content and cannot be uploaded",
                    "SUSPICIOUS_CONTENT",
                )
