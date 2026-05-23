"""L3 Shell backend — execute pre-registered shell tools in subprocess.

Design: docs/design/概要设计/L3-安全执行引擎.md §4.2
"""

from __future__ import annotations

import asyncio
import glob as glob_mod
import hashlib
import os
import re
import shutil
import time
from pathlib import Path, PurePosixPath

from .types import ActionRequest, ActionResult, ExecutionAudit, FileReadResult
from src.common.enums import L3ErrorCode
from src.common.session_key import SessionKey


async def execute_shell(
    request: ActionRequest,
    workspace_path: PurePosixPath,
    session_key: SessionKey,
) -> ActionResult:
    """Execute a pre-registered shell tool.

    Args:
        request: The action request (shell_tool or shell_command).
        workspace_path: Agent's workspace root path.
        session_key: Session for audit.
    """
    start_time = time.monotonic()
    tool_name = request.shell_tool or "shell_free_mode"
    params = request.params
    wp = Path(str(workspace_path))

    try:
        # Ensure workspace exists
        wp.mkdir(parents=True, exist_ok=True)

        if tool_name == "file_read_with_hash":
            result_data = _file_read_with_hash(wp, params)
        elif tool_name == "file_write":
            result_data = _file_write(wp, params)
        elif tool_name == "file_append":
            result_data = _file_append(wp, params)
        elif tool_name == "file_edit":
            result_data = _file_edit(wp, params)
        elif tool_name == "grep_search":
            result_data = _grep_search(wp, params)
        elif tool_name == "glob_list":
            result_data = _glob_list(wp, params)
        elif tool_name == "file_delete":
            result_data = _file_delete(wp, params)
        elif tool_name == "file_move":
            result_data = _file_move(wp, params)
        elif tool_name == "mkdir":
            result_data = _mkdir(wp, params)
        elif tool_name == "file_stat":
            result_data = _file_stat(wp, params)
        elif tool_name == "tree_list":
            result_data = _tree_list(wp, params)
        elif tool_name == "shell_free_mode":
            return ActionResult(
                action_id=request.action_id,
                status="failure",
                error="Shell free mode not implemented in v1",
                error_code=L3ErrorCode.EXEC_FAILED,
            )
        else:
            return ActionResult(
                action_id=request.action_id,
                status="failure",
                error=f"Unknown shell tool: {tool_name}",
                error_code=L3ErrorCode.TOOL_NOT_FOUND,
            )

        duration_ms = int((time.monotonic() - start_time) * 1000)

        audit = ExecutionAudit(
            agent_id=request.agent_id,
            session_key=session_key,
            tool_name=tool_name,
            backend="shell",
            exit_code=0,
            duration_ms=duration_ms,
            timestamp=start_time,
            workspace_path=str(workspace_path),
            stdout_preview=(
                str(result_data)[:1024] if not isinstance(result_data, str) else result_data[:1024]
            ),
        )

        return ActionResult(
            action_id=request.action_id,
            status="success",
            result=result_data,
            execution_audit=audit,
        )

    except PermissionError as e:
        return ActionResult(
            action_id=request.action_id,
            status="failure",
            error=str(e),
            error_code=L3ErrorCode.PERM_DENIED,
        )
    except (OSError, ValueError) as e:
        return ActionResult(
            action_id=request.action_id,
            status="failure",
            error=str(e),
            error_code=L3ErrorCode.EXEC_FAILED,
        )


# ═══════════════════════════════════════════════════════════════════
# Tool implementations
# ═══════════════════════════════════════════════════════════════════


def _resolve(wp: Path, rel_path: str) -> Path:
    """Resolve a relative path within workspace. Raise PermissionError if outside."""
    target = (wp / rel_path).resolve()
    if not str(target).startswith(str(wp.resolve())):
        raise PermissionError(f"Path '{rel_path}' is outside workspace")
    return target


def _file_read_with_hash(wp: Path, params: dict) -> dict:
    path = _resolve(wp, params["path"])
    if not path.exists():
        raise FileNotFoundError(f"File not found: {params['path']}")
    content = path.read_text()
    sha = hashlib.sha256(content.encode()).hexdigest()[:16]
    return {"content": content, "hash": sha, "path": str(path), "size": len(content)}


def _file_write(wp: Path, params: dict) -> dict:
    path = _resolve(wp, params["path"])
    content = params["content"]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
    return {"path": str(path), "bytes_written": len(content)}


def _file_append(wp: Path, params: dict) -> dict:
    path = _resolve(wp, params["path"])
    content = params["content"]
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a") as f:
        f.write(content)
    return {"path": str(path), "bytes_appended": len(content)}


def _file_edit(wp: Path, params: dict) -> dict:
    path = _resolve(wp, params["path"])
    old_str = params.get("old_string", "")
    new_str = params.get("new_string", "")
    if not path.exists():
        raise FileNotFoundError(f"File not found: {params['path']}")
    content = path.read_text()
    if old_str not in content:
        return {"path": str(path), "replaced": False, "reason": "old_string not found"}
    new_content = content.replace(old_str, new_str, 1)
    path.write_text(new_content)
    return {"path": str(path), "replaced": True}


def _grep_search(wp: Path, params: dict) -> dict:
    pattern = params["pattern"]
    search_path = params.get("path", ".")
    target = _resolve(wp, search_path)
    matches = []
    if target.is_file():
        try:
            content = target.read_text()
            for i, line in enumerate(content.splitlines(), 1):
                if re.search(pattern, line):
                    matches.append({"line": i, "content": line[:200]})
        except Exception:
            pass
    elif target.is_dir():
        for f in target.rglob("*"):
            if f.is_file():
                try:
                    content = f.read_text()
                    for i, line in enumerate(content.splitlines(), 1):
                        if re.search(pattern, line):
                            matches.append({
                                "file": str(f.relative_to(wp)),
                                "line": i,
                                "content": line[:200],
                            })
                except Exception:
                    continue
    return {"pattern": pattern, "matches": matches, "count": len(matches)}


def _glob_list(wp: Path, params: dict) -> dict:
    pattern = params["pattern"]
    target = _resolve(wp, ".")
    files = sorted(target.glob(pattern))
    return {
        "pattern": pattern,
        "files": [str(f.relative_to(wp)) for f in files if f.is_file()],
        "directories": [str(d.relative_to(wp)) for d in files if d.is_dir()],
        "count": len(files),
    }


def _file_delete(wp: Path, params: dict) -> dict:
    path = _resolve(wp, params["path"])
    if not path.exists():
        raise FileNotFoundError(f"File not found: {params['path']}")
    is_dir = path.is_dir()
    if is_dir:
        shutil.rmtree(path)
    else:
        path.unlink()
    return {"path": str(path), "deleted": True, "was_directory": is_dir}


def _file_move(wp: Path, params: dict) -> dict:
    source = _resolve(wp, params["source"])
    dest = _resolve(wp, params["dest"])
    if not source.exists():
        raise FileNotFoundError(f"Source not found: {params['source']}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(source), str(dest))
    return {"source": str(source), "dest": str(dest), "moved": True}


def _mkdir(wp: Path, params: dict) -> dict:
    path = _resolve(wp, params["path"])
    created = not path.exists()
    path.mkdir(parents=True, exist_ok=True)
    return {"path": str(path), "created": created}


def _file_stat(wp: Path, params: dict) -> dict:
    path = _resolve(wp, params["path"])
    if not path.exists():
        raise FileNotFoundError(f"File not found: {params['path']}")
    st = path.stat()
    return {
        "path": str(path),
        "size": st.st_size,
        "mtime": st.st_mtime,
        "is_file": path.is_file(),
        "is_dir": path.is_dir(),
    }


def _tree_list(wp: Path, params: dict) -> dict:
    target_path = params.get("path", ".")
    target = _resolve(wp, target_path)
    tree = []
    for root, dirs, files in os.walk(str(target)):
        rel_root = Path(root).relative_to(wp)
        for d in sorted(dirs):
            tree.append(str(rel_root / d) + "/")
        for f in sorted(files):
            tree.append(str(rel_root / f))
    return {"path": str(target), "entries": tree, "count": len(tree)}
