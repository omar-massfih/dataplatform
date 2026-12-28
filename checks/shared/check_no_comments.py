from __future__ import annotations

import ast
import sys
import tokenize
from pathlib import Path

SKIP_DIRS = {
    ".git",
    ".venv",
    "venv",
    "__pycache__",
    ".ruff_cache",
    ".pytest_cache",
    ".mypy_cache",
    "node_modules",
    ".tox",
    "target",
    "logs",
    "dbt_packages",
}
SKIP_SUFFIXES = {
    ".lock",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".ico",
    ".woff",
    ".woff2",
    ".ttf",
    ".otf",
    ".zip",
    ".gz",
    ".tgz",
    ".parquet",
    ".duckdb",
    ".pyc",
    ".pyo",
    ".so",
    ".dll",
    ".exe",
    ".bin",
}
SKIP_NAMES = {
    ".git",
    "uv.lock",
    "package-lock.json",
}
PYTHON_SUFFIXES = {".py", ".pyi"}
JINJA_SUFFIXES = {".j2"}
YAML_SUFFIXES = {".yml", ".yaml"}
TOML_SUFFIXES = {".toml"}
SQL_SUFFIXES = {".sql"}
SHELL_SUFFIXES = {".sh", ".bash", ".zsh", ".ps1"}
HASH_SUFFIXES = {".cfg", ".ini", ".env", ".example"}
JSON_SUFFIXES = {".json"}
HASH_NAMES = {
    ".gitignore",
    ".dockerignore",
    ".python-version",
    ".env",
}
DOCKER_NAMES = {"Dockerfile", "Containerfile"}
MAKE_NAMES = {"Makefile", "makefile", "GNUmakefile"}
MARKDOWN_SUFFIXES = {".md", ".markdown"}
ALLOWED_MARKDOWN = {
    ".agents/skills/design-and-implement/SKILL.md",
    "AGENTS.md",
    "README.md",
}


class Finding:
    def __init__(self, path: str, line: int, message: str) -> None:
        self.path = path
        self.line = line
        self.message = message

    def render(self) -> str:
        return f"{self.path}:{self.line}: {self.message}"


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def rel(path: Path, root: Path) -> str:
    resolved_path = path.resolve()
    resolved_root = root.resolve()
    relative = resolved_path.relative_to(resolved_root)
    return relative.as_posix()


def is_skipped_dir(name: str) -> bool:
    return name in SKIP_DIRS


def should_skip_file(path: Path) -> bool:
    if path.name in SKIP_NAMES:
        return True
    suffix = path.suffix.lower()
    if suffix in SKIP_SUFFIXES:
        return True
    return False


def iter_files(root: Path) -> list[Path]:
    files: list[Path] = []
    paths = root.rglob("*")
    for path in sorted(paths):
        if not path.is_file():
            continue
        relative = path.relative_to(root)
        if any(is_skipped_dir(part) for part in relative.parts[:-1]):
            continue
        if should_skip_file(path):
            continue
        files.append(path)
    return files


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def check_python(path: Path, root: Path) -> list[Finding]:
    findings: list[Finding] = []
    relative = rel(path, root)
    try:
        with tokenize.open(path) as handle:
            generated = tokenize.generate_tokens(handle.readline)
            tokens = list(generated)
    except (tokenize.TokenError, SyntaxError, UnicodeDecodeError) as err:
        return [Finding(relative, 1, f"could not tokenize Python: {err}")]
    for token in tokens:
        if token.type != tokenize.COMMENT:
            continue
        line_no = token.start[0]
        text = token.string
        if line_no == 1 and text.startswith("#!"):
            continue
        finding = Finding(relative, line_no, "comment is forbidden")
        findings.append(finding)
    try:
        text = path.read_text(encoding="utf-8")
        filename = str(path)
        tree = ast.parse(text, filename=filename)
    except (SyntaxError, UnicodeDecodeError) as err:
        message = f"could not parse Python: {err}"
        finding = Finding(relative, 1, message)
        findings.append(finding)
        return findings
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if not node.body:
            continue
        first = node.body[0]
        if not isinstance(first, ast.Expr):
            continue
        value = first.value
        if isinstance(value, ast.Constant) and isinstance(value.value, str):
            finding = Finding(relative, first.lineno, "docstring is forbidden")
            findings.append(finding)
    return findings


def scan_quoted(
    line: str,
    index: int,
    quote: str,
    escape: bool,
    doubled: bool,
) -> int:
    index += 1
    length = len(line)
    while index < length:
        char = line[index]
        if escape and char == "\\" and quote == '"':
            index += 2
            continue
        if char != quote:
            index += 1
            continue
        if doubled and index + 1 < length and line[index + 1] == quote:
            index += 2
            continue
        return index + 1
    return length


def hash_comment_index(line: str, require_word_boundary: bool) -> int | None:
    index = 0
    length = len(line)
    while index < length:
        char = line[index]
        if char in {"'", '"'}:
            index = scan_quoted(line, index, char, True, char == "'")
            continue
        if char != "#":
            index += 1
            continue
        if not require_word_boundary:
            return index
        if index == 0 or line[index - 1].isspace():
            return index
        index += 1
    return None


def check_hash_lines(
    path: Path,
    root: Path,
    text: str,
    require_word_boundary: bool,
    allow_shebang: bool,
) -> list[Finding]:
    findings: list[Finding] = []
    relative = rel(path, root)
    lines = text.splitlines()
    for line_no, line in enumerate(lines, start=1):
        index = hash_comment_index(line, require_word_boundary)
        if index is None:
            continue
        if allow_shebang and line_no == 1 and line[index:].startswith("#!"):
            continue
        finding = Finding(relative, line_no, "comment is forbidden")
        findings.append(finding)
    return findings


def yaml_block_header(line: str) -> bool:
    stripped = line.rstrip()
    if not stripped:
        return False
    index = hash_comment_index(stripped, True)
    if index is not None:
        stripped = stripped[:index].rstrip()
    if not stripped:
        return False
    token = stripped.split()[-1]
    if token[0] not in {"|", ">"}:
        return False
    return all(char in "+-0123456789" for char in token[1:])


def line_indent(line: str) -> int:
    stripped = line.lstrip(" ")
    return len(line) - len(stripped)


def opened_block_indent(indent: int, parent_indent: int, block_indent: int | None) -> int | None:
    if indent > parent_indent:
        return indent
    return block_indent


def check_yaml(path: Path, root: Path, text: str) -> list[Finding]:
    findings: list[Finding] = []
    relative = rel(path, root)
    lines = text.splitlines()
    block_indent: int | None = None
    pending_block = False
    parent_indent = 0
    for line_no, line in enumerate(lines, start=1):
        if pending_block and line.strip() == "":
            continue
        if pending_block:
            indent = line_indent(line)
            pending_block = False
            block_indent = opened_block_indent(indent, parent_indent, block_indent)
        if block_indent is not None and line.strip() == "":
            continue
        if block_indent is not None and line_indent(line) >= block_indent:
            continue
        if block_indent is not None:
            block_indent = None
        index = hash_comment_index(line, True)
        if index is not None:
            finding = Finding(relative, line_no, "comment is forbidden")
            findings.append(finding)
            content = line[:index]
        else:
            content = line
        if yaml_block_header(content):
            pending_block = True
            parent_indent = line_indent(content)
    return findings


def toml_comment_index(
    line: str,
    in_basic: bool,
    in_literal: bool,
    in_multi_basic: bool,
    in_multi_literal: bool,
) -> tuple[int | None, bool, bool, bool, bool]:
    index = 0
    while index < len(line):
        if in_multi_basic and line.startswith('"""', index):
            in_multi_basic = False
            index += 3
            continue
        if in_multi_basic and line[index] == "\\":
            index += 2
            continue
        if in_multi_basic:
            index += 1
            continue
        if in_multi_literal and line.startswith("'''", index):
            in_multi_literal = False
            index += 3
            continue
        if in_multi_literal:
            index += 1
            continue
        if in_basic and line[index] == "\\":
            index += 2
            continue
        if in_basic and line[index] == '"':
            in_basic = False
            index += 1
            continue
        if in_basic:
            index += 1
            continue
        if in_literal and line[index] == "'":
            in_literal = False
            index += 1
            continue
        if in_literal:
            index += 1
            continue
        if line.startswith('"""', index):
            in_multi_basic = True
            index += 3
            continue
        if line.startswith("'''", index):
            in_multi_literal = True
            index += 3
            continue
        if line[index] == '"':
            in_basic = True
            index += 1
            continue
        if line[index] == "'":
            in_literal = True
            index += 1
            continue
        if line[index] == "#":
            return index, in_basic, in_literal, in_multi_basic, in_multi_literal
        index += 1
    return None, in_basic, in_literal, in_multi_basic, in_multi_literal


def check_toml(path: Path, root: Path, text: str) -> list[Finding]:
    findings: list[Finding] = []
    relative = rel(path, root)
    lines = text.splitlines()
    line_no = 1
    in_basic = False
    in_literal = False
    in_multi_basic = False
    in_multi_literal = False
    while line_no <= len(lines):
        line = lines[line_no - 1]
        found = toml_comment_index(line, in_basic, in_literal, in_multi_basic, in_multi_literal)
        index, in_basic, in_literal, in_multi_basic, in_multi_literal = found
        if index is not None:
            finding = Finding(relative, line_no, "comment is forbidden")
            findings.append(finding)
        line_no += 1
        if not in_multi_basic and not in_multi_literal:
            in_basic = False
            in_literal = False
    return findings


def skip_line(text: str, index: int) -> int:
    length = len(text)
    while index < length and text[index] != "\n":
        index += 1
    return index


def skip_block_comment(text: str, index: int, line_no: int) -> tuple[int, int]:
    length = len(text)
    while index < length:
        if text[index] == "\n":
            line_no += 1
        if text[index] == "*" and index + 1 < length and text[index + 1] == "/":
            return index + 2, line_no
        index += 1
    return index, line_no


def check_sql(path: Path, root: Path, text: str) -> list[Finding]:
    findings: list[Finding] = []
    relative = rel(path, root)
    line_no = 1
    index = 0
    in_single = False
    in_double = False
    in_block = False
    in_jinja = False
    length = len(text)
    while index < length:
        char = text[index]
        if index + 1 < length:
            nxt = text[index + 1]
        else:
            nxt = ""
        if char == "\n":
            line_no += 1
            index += 1
            continue
        if in_block and char == "*" and nxt == "/":
            in_block = False
            index += 2
            continue
        if in_block:
            index += 1
            continue
        if in_jinja and char == "#" and nxt == "}":
            in_jinja = False
            index += 2
            continue
        if in_jinja:
            index += 1
            continue
        if in_single and char == "'" and nxt == "'":
            index += 2
            continue
        if in_single and char == "'":
            in_single = False
            index += 1
            continue
        if in_single:
            index += 1
            continue
        if in_double and char == '"' and nxt == '"':
            index += 2
            continue
        if in_double and char == '"':
            in_double = False
            index += 1
            continue
        if in_double:
            index += 1
            continue
        if char == "'":
            in_single = True
            index += 1
            continue
        if char == '"':
            in_double = True
            index += 1
            continue
        if char == "-" and nxt == "-":
            finding = Finding(relative, line_no, "comment is forbidden")
            findings.append(finding)
            index = skip_line(text, index)
            continue
        if char == "/" and nxt == "*":
            finding = Finding(relative, line_no, "comment is forbidden")
            findings.append(finding)
            in_block = True
            index += 2
            continue
        if char == "{" and nxt == "#":
            finding = Finding(relative, line_no, "comment is forbidden")
            findings.append(finding)
            in_jinja = True
            index += 2
            continue
        index += 1
    return findings


def check_json(path: Path, root: Path, text: str) -> list[Finding]:
    findings: list[Finding] = []
    relative = rel(path, root)
    line_no = 1
    index = 0
    in_string = False
    length = len(text)
    while index < length:
        char = text[index]
        if index + 1 < length:
            nxt = text[index + 1]
        else:
            nxt = ""
        if char == "\n":
            line_no += 1
            index += 1
            continue
        if in_string and char == "\\":
            index += 2
            continue
        if in_string and char == '"':
            in_string = False
            index += 1
            continue
        if in_string:
            index += 1
            continue
        if char == '"':
            in_string = True
            index += 1
            continue
        if char == "/" and nxt == "/":
            finding = Finding(relative, line_no, "comment is forbidden")
            findings.append(finding)
            index = skip_line(text, index)
            continue
        if char == "/" and nxt == "*":
            finding = Finding(relative, line_no, "comment is forbidden")
            findings.append(finding)
            index, line_no = skip_block_comment(text, index, line_no)
            continue
        index += 1
    return findings


def check_docker(path: Path, root: Path, text: str) -> list[Finding]:
    findings: list[Finding] = []
    relative = rel(path, root)
    lines = text.splitlines()
    for line_no, line in enumerate(lines, start=1):
        if line.lstrip().startswith("#"):
            finding = Finding(relative, line_no, "comment is forbidden")
            findings.append(finding)
    return findings


def check_jinja(path: Path, root: Path, text: str) -> list[Finding]:
    findings: list[Finding] = []
    relative = rel(path, root)
    lines = text.splitlines()
    for line_no, line in enumerate(lines, start=1):
        if "{#" in line:
            finding = Finding(relative, line_no, "comment is forbidden")
            findings.append(finding)
    hash_findings = check_hash_lines(path, root, text, True, False)
    for finding in hash_findings:
        line = lines[finding.line - 1]
        if "{#" in line:
            continue
        findings.append(finding)
    return findings


def check_gitignore(path: Path, root: Path, text: str) -> list[Finding]:
    findings: list[Finding] = []
    relative = rel(path, root)
    lines = text.splitlines()
    for line_no, line in enumerate(lines, start=1):
        stripped = line.lstrip()
        if stripped.startswith("#"):
            finding = Finding(relative, line_no, "comment is forbidden")
            findings.append(finding)
    return findings


def classify(path: Path) -> str | None:
    name = path.name
    suffix = path.suffix.lower()
    if suffix in PYTHON_SUFFIXES:
        return "python"
    if suffix in JINJA_SUFFIXES:
        return "jinja"
    if suffix in YAML_SUFFIXES:
        return "yaml"
    if suffix in TOML_SUFFIXES:
        return "toml"
    if suffix in SQL_SUFFIXES:
        return "sql"
    if suffix in SHELL_SUFFIXES:
        return "shell"
    if suffix in JSON_SUFFIXES:
        return "json"
    if suffix in HASH_SUFFIXES or name.endswith(".env.example"):
        return "hash"
    if name in {".gitignore", ".dockerignore"}:
        return "gitignore"
    if name in HASH_NAMES or name.startswith(".env"):
        return "hash"
    if name in DOCKER_NAMES or name.startswith("Dockerfile"):
        return "docker"
    if name in MAKE_NAMES:
        return "hash"
    return None


def is_markdown(path: Path) -> bool:
    return path.suffix.lower() in MARKDOWN_SUFFIXES


def check_file(path: Path, root: Path) -> list[Finding]:
    relative = rel(path, root)
    if is_markdown(path) and relative in ALLOWED_MARKDOWN:
        return []
    if is_markdown(path):
        return [Finding(relative, 1, "markdown file is not allowed")]
    kind = classify(path)
    if kind is None:
        return [Finding(relative, 1, "unsupported file type")]
    if kind == "python":
        return check_python(path, root)
    try:
        text = read_text(path)
    except UnicodeDecodeError:
        return [Finding(relative, 1, "unsupported file type")]
    if kind == "yaml":
        return check_yaml(path, root, text)
    if kind == "toml":
        return check_toml(path, root, text)
    if kind == "sql":
        return check_sql(path, root, text)
    if kind == "jinja":
        return check_jinja(path, root, text)
    if kind == "json":
        return check_json(path, root, text)
    if kind == "docker":
        return check_docker(path, root, text)
    if kind == "gitignore":
        return check_gitignore(path, root, text)
    if kind == "shell":
        return check_hash_lines(path, root, text, True, True)
    return check_hash_lines(path, root, text, True, False)


def check_tree(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    for path in iter_files(root):
        found = check_file(path, root)
        findings.extend(found)
    return findings


def main(argv: list[str] | None = None) -> int:
    if argv is None:
        args = sys.argv[1:]
    else:
        args = argv
    if args:
        root = Path(args[0]).resolve()
    else:
        root = repo_root()
    findings = check_tree(root)
    for finding in findings:
        line = finding.render()
        print(line)
    if findings:
        return 1
    return 0


if __name__ == "__main__":
    status = main()
    raise SystemExit(status)
