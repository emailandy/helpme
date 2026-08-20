"""
Repository Scanner and In-Memory Context Loader.
Recursively scans codebases, respects .gitignore, detects file types,
and prepares structured context for Claude Opus 5.0.
"""

import os
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple
from pydantic import BaseModel, Field
import pathspec

# Default directory patterns to ignore
DEFAULT_IGNORES = [
    ".git",
    ".github",
    ".venv",
    "venv",
    "env",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".coverage",
    "htmlcov",
    ".tox",
    "dist",
    "build",
    ".next",
    ".nuxt",
    ".turbo",
    "out",
    "target",
    "bin",
    "obj",
    ".idea",
    ".vscode",
    ".DS_Store",
    "*.pyc",
    "*.pyo",
    "*.pyd",
    "*.so",
    "*.dylib",
    "*.dll",
    "*.exe",
    "*.bin",
    "*.lock",
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "Cargo.lock",
    "poetry.lock",
    "*.png",
    "*.jpg",
    "*.jpeg",
    "*.gif",
    "*.ico",
    "*.svg",
    "*.mp4",
    "*.mp3",
    "*.wav",
    "*.pdf",
    "*.zip",
    "*.tar",
    "*.gz",
    "*.7z",
    "*.parquet",
    "*.sqlite",
    "*.db",
]

# High priority configuration and documentation files
KEY_ARCHITECTURE_FILES = {
    "readme.md",
    "readme",
    "architecture.md",
    "contributing.md",
    "pyproject.toml",
    "setup.py",
    "requirements.txt",
    "package.json",
    "tsconfig.json",
    "cargo.toml",
    "go.mod",
    "dockerfile",
    "docker-compose.yml",
    "docker-compose.yaml",
    "makefile",
    "cmakelists.txt",
    "pom.xml",
    "build.gradle",
}


class FileInfo(BaseModel):
    """Metadata and content for an indexed repository file."""
    rel_path: str
    abs_path: str
    extension: str
    size_bytes: int
    line_count: int
    is_key_file: bool = False
    content: Optional[str] = None
    estimated_tokens: int = 0


class RepoSnapshot(BaseModel):
    """In-memory representation and summary of a scanned codebase."""
    root_path: str
    repo_name: str
    total_files: int
    total_lines: int
    total_bytes: int
    total_tokens: int
    languages: Dict[str, int] = Field(default_factory=dict)
    file_tree: str = ""
    key_files_content: Dict[str, str] = Field(default_factory=dict)
    all_files: Dict[str, FileInfo] = Field(default_factory=dict)

    def get_summary_text(self) -> str:
        """Format a human-readable summary of the scanned repository."""
        lang_str = ", ".join(f"{k}: {v} files" for k, v in sorted(self.languages.items(), key=lambda x: x[1], reverse=True)[:6])
        return (
            f"📁 Repository: {self.repo_name} ({self.root_path})\n"
            f"📊 Metrics: {self.total_files} files, {self.total_lines:,} lines of code, ~{self.total_tokens:,} tokens\n"
            f"🛠 Languages: {lang_str or 'Mixed'}\n"
            f"🔑 Key Docs/Configs Loaded: {len(self.key_files_content)} files"
        )


class RepoScanner:
    """Scans and loads a target repository into memory."""

    def __init__(
        self,
        max_file_size_kb: int = 150,
        max_total_context_tokens: int = 120000
    ):
        self.max_file_size_bytes = max_file_size_kb * 1024
        self.max_total_context_tokens = max_total_context_tokens

    def is_binary_file(self, file_path: Path) -> bool:
        """Check if file is binary by reading initial bytes."""
        try:
            with open(file_path, "rb") as f:
                chunk = f.read(1024)
                if b"\x00" in chunk:
                    return True
            return False
        except Exception:
            return True

    def _load_gitignore_spec(self, root_dir: Path) -> pathspec.PathSpec:
        """Load .gitignore patterns combined with default ignore list."""
        patterns = list(DEFAULT_IGNORES)
        gitignore_path = root_dir / ".gitignore"
        if gitignore_path.is_file():
            try:
                with open(gitignore_path, "r", encoding="utf-8", errors="ignore") as f:
                    for line in f:
                        line = line.strip()
                        if line and not line.startswith("#"):
                            patterns.append(line)
            except Exception:
                pass
        return pathspec.PathSpec.from_lines("gitwildmatch", patterns)

    def scan(self, repo_path_str: str) -> RepoSnapshot:
        """
        Scan repository at path and build in-memory snapshot.
        """
        root_path = Path(os.path.expanduser(repo_path_str)).resolve()
        if not root_path.exists() or not root_path.is_dir():
            raise FileNotFoundError(f"Repository path does not exist or is not a directory: {repo_path_str}")

        spec = self._load_gitignore_spec(root_path)
        all_files: Dict[str, FileInfo] = {}
        languages: Dict[str, int] = {}
        key_files_content: Dict[str, str] = {}
        total_lines = 0
        total_bytes = 0
        total_tokens = 0

        # Collect and filter files
        tree_entries: List[str] = []

        for dirpath, dirnames, filenames in os.walk(root_path):
            current_dir = Path(dirpath)
            rel_dir = current_dir.relative_to(root_path)

            # Filter directories
            filtered_dirnames = []
            for d in dirnames:
                dir_rel_path = str(rel_dir / d) if str(rel_dir) != "." else d
                if not spec.match_file(dir_rel_path) and not spec.match_file(dir_rel_path + "/"):
                    filtered_dirnames.append(d)
            dirnames[:] = filtered_dirnames

            for fname in filenames:
                file_abs = current_dir / fname
                rel_file = str(file_abs.relative_to(root_path))

                if spec.match_file(rel_file):
                    continue

                if self.is_binary_file(file_abs):
                    continue

                try:
                    size = file_abs.stat().st_size
                except Exception:
                    continue

                ext = file_abs.suffix.lower() or fname.lower()
                is_key = fname.lower() in KEY_ARCHITECTURE_FILES or any(
                    rel_file.lower().startswith(p) for p in ["docs/", "doc/", "specs/"]
                )

                content_str = None
                lines = 0
                tokens = 0

                # Read text content if within size limit
                if size <= self.max_file_size_bytes:
                    try:
                        with open(file_abs, "r", encoding="utf-8", errors="replace") as f:
                            content_str = f.read()
                            lines = content_str.count("\n") + (1 if content_str else 0)
                            tokens = max(1, len(content_str) // 4)
                    except Exception:
                        content_str = None

                file_info = FileInfo(
                    rel_path=rel_file,
                    abs_path=str(file_abs),
                    extension=ext,
                    size_bytes=size,
                    line_count=lines,
                    is_key_file=is_key,
                    content=content_str,
                    estimated_tokens=tokens
                )

                all_files[rel_file] = file_info
                languages[ext] = languages.get(ext, 0) + 1
                total_lines += lines
                total_bytes += size
                total_tokens += tokens

                if is_key and content_str:
                    key_files_content[rel_file] = content_str

        # Generate file tree visualization
        file_tree = self._build_tree_str(list(all_files.keys()))

        return RepoSnapshot(
            root_path=str(root_path),
            repo_name=root_path.name,
            total_files=len(all_files),
            total_lines=total_lines,
            total_bytes=total_bytes,
            total_tokens=total_tokens,
            languages=languages,
            file_tree=file_tree,
            key_files_content=key_files_content,
            all_files=all_files
        )

    def _build_tree_str(self, paths: List[str], max_lines: int = 150) -> str:
        """Build an ASCII tree directory representation."""
        if not paths:
            return "(Empty repository)"

        paths = sorted(paths)
        tree_dict = {}
        for p in paths:
            parts = p.split("/")
            curr = tree_dict
            for part in parts:
                curr = curr.setdefault(part, {})

        lines = []

        def _render(d: dict, prefix: str = ""):
            items = list(d.items())
            for i, (key, sub) in enumerate(items):
                is_last = i == (len(items) - 1)
                connector = "└── " if is_last else "├── "
                lines.append(f"{prefix}{connector}{key}")
                if len(lines) >= max_lines:
                    lines.append(f"{prefix}    ... [truncated]")
                    return
                if sub:
                    sub_prefix = f"{prefix}    " if is_last else f"{prefix}│   "
                    _render(sub, sub_prefix)

        _render(tree_dict)
        return "\n".join(lines)
