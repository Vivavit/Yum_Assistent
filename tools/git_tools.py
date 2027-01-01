"""
Git integration tools for Yum V5 — Smart Agent.
Enables inspecting Git repository status, diffs, commits, branches, and logging
with tools.safety workspace/protected-path enforcement and UI confirmation on commit.
"""

import re
import subprocess
from pathlib import Path
from typing import Optional, Tuple

from config import PROJECT_ROOT, PROJECTS
from tools.audit import audit_tool_event
from tools.dispatcher import require_confirmation
from tools.safety import is_inside_approved_roots, is_protected_path, validate_path_access

MAX_DIFF_CHARS = 4000
_VALID_BRANCH_RE = re.compile(r"^[A-Za-z0-9._/+-]+$")


def _resolve_git_repo(
    project_name: Optional[str],
    for_write: bool = False,
) -> Tuple[Optional[Path], Optional[str]]:
    """Find and validate a Git repository directory strictly within approved workspace roots."""
    if not project_name or project_name.strip() in ("", ".", "default", "current"):
        candidate = PROJECT_ROOT.resolve()
    else:
        p_lower = project_name.strip().lower()
        candidate = None
        for name, path_val in PROJECTS.items():
            if name.lower() == p_lower or name.lower() in p_lower or p_lower in name.lower():
                candidate = Path(path_val).resolve()
                break
        if candidate is None:
            p = Path(project_name.strip()).expanduser().resolve()
            if not p.exists() or not p.is_dir():
                return None, f"Git error: repository path '{project_name}' does not exist."
            candidate = p

    err = validate_path_access(candidate, for_write=for_write, require_approved_root=True)
    if err:
        return None, err
    return candidate, None


def _run_git(args: list[str], cwd: Path, timeout: int = 15) -> tuple[int, str, str]:
    """Run a git command in the target directory."""
    try:
        proc = subprocess.run(
            ["git"] + args,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=timeout,
            shell=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return proc.returncode, proc.stdout.strip(), proc.stderr.strip()
    except FileNotFoundError:
        return 1, "", "Git executable not found in system PATH."
    except subprocess.TimeoutExpired:
        return 1, "", f"Git command timed out after {timeout} seconds."
    except Exception as e:
        return 1, "", str(e)


def git_status(project_name: Optional[str] = None) -> str:
    """Check the current Git branch and file status (staged, modified, untracked files)."""
    repo, err = _resolve_git_repo(project_name, for_write=False)
    if err or repo is None:
        return err or "Git status error: invalid repository."

    code, stdout, stderr = _run_git(["status", "--short", "--branch"], repo)

    audit_tool_event("git_status", {"repo": str(repo), "code": code}, "executed")
    if code != 0:
        return f"Git status error in {repo.name}: {stderr or 'Not a git repository.'}"

    if not stdout:
        return f"Git repository {repo.name} is clean. No changed or untracked files."

    lines = stdout.splitlines()
    branch_line = lines[0] if lines else "## Unknown branch"
    changed_files = lines[1:] if len(lines) > 1 else []

    summary = [f"Repository: {repo.name} ({branch_line.replace('##', '').strip()})"]
    if changed_files:
        summary.append(f"Changes ({len(changed_files)} files):")
        for f in changed_files[:20]:
            summary.append(f"  {f}")
        if len(changed_files) > 20:
            summary.append(f"  ... and {len(changed_files) - 20} more files.")
    else:
        summary.append("Working tree clean (no modified files).")

    return "\n".join(summary)


def git_diff(
    project_name: Optional[str] = None,
    staged: bool = False,
    file_path: Optional[str] = None,
) -> str:
    """Show code diffs for unstaged or staged changes in an approved project."""
    repo, err = _resolve_git_repo(project_name, for_write=False)
    if err or repo is None:
        return err or "Git diff error: invalid repository."

    args = ["diff"]
    if staged:
        args.append("--staged")
    if file_path:
        clean_fp = file_path.strip()
        if clean_fp.startswith("-"):
            return "Git diff error: invalid file path."
        resolved_fp = (repo / clean_fp).resolve()
        if (
            not resolved_fp.is_relative_to(repo)
            or not is_inside_approved_roots(resolved_fp)
            or is_protected_path(resolved_fp, for_write=False)
        ):
            return f"Access blocked: cannot diff protected or out-of-repo file '{clean_fp}'."
        rel_fp = str(resolved_fp.relative_to(repo))
        args.extend(["--", rel_fp])

    code, stdout, stderr = _run_git(args, repo)
    audit_tool_event("git_diff", {"repo": str(repo), "staged": staged}, "executed")

    if code != 0:
        return f"Git diff error: {stderr}"
    if not stdout:
        mode_str = "staged" if staged else "unstaged"
        return f"No {mode_str} diffs found in {repo.name}."

    if len(stdout) > MAX_DIFF_CHARS:
        half = MAX_DIFF_CHARS // 2
        stdout = f"{stdout[:half]}\n... [diff truncated {len(stdout) - MAX_DIFF_CHARS} chars] ...\n{stdout[-half:]}"

    return f"Git diff ({'staged' if staged else 'unstaged'}):\n{stdout}"


def git_log(project_name: Optional[str] = None, max_commits: int = 5) -> str:
    """Show recent commit history (hash, author, date, and commit message)."""
    repo, err = _resolve_git_repo(project_name, for_write=False)
    if err or repo is None:
        return err or "Git log error: invalid repository."

    limit = max(1, min(20, int(max_commits or 5)))
    args = ["log", f"-n{limit}", "--pretty=format:%h - %an (%ar): %s"]

    code, stdout, stderr = _run_git(args, repo)
    audit_tool_event("git_log", {"repo": str(repo), "limit": limit}, "executed")

    if code != 0:
        return f"Git log error: {stderr}"
    if not stdout:
        return f"No commits found in repository {repo.name}."

    return f"Recent commits for {repo.name}:\n{stdout}"


def git_commit(
    message: str,
    project_name: Optional[str] = None,
    add_all: bool = True,
) -> str:
    """Stage changes and create a Git commit with a descriptive message (requires UI confirmation)."""
    msg = (message or "").strip()
    if not msg:
        return "Error: Commit message cannot be empty."

    repo, err = _resolve_git_repo(project_name, for_write=True)
    if err or repo is None:
        return err or "Git commit error: invalid repository."

    approved, deny_msg = require_confirmation(
        "git_commit",
        f"Commit changes in '{repo.name}' with message:\n{msg}",
    )
    if not approved:
        return deny_msg

    if add_all:
        add_code, _, add_err = _run_git(["add", "-A"], repo)
        if add_code != 0:
            return f"Git add error: {add_err}"

    commit_code, commit_out, commit_err = _run_git(["commit", "-m", msg], repo)
    audit_tool_event(
        "git_commit",
        {"repo": str(repo), "message": msg},
        "completed" if commit_code == 0 else "failed",
    )

    if commit_code != 0:
        return f"Git commit failed: {commit_err or commit_out}"

    return f"Committed successfully in {repo.name}:\n{commit_out.splitlines()[0] if commit_out else msg}"


def git_branch(
    project_name: Optional[str] = None,
    branch_name: Optional[str] = None,
) -> str:
    """List branches or switch/create a new branch in an approved project."""
    repo, err = _resolve_git_repo(project_name, for_write=bool(branch_name))
    if err or repo is None:
        return err or "Git branch error: invalid repository."

    if not branch_name:
        code, stdout, stderr = _run_git(["branch", "-a"], repo)
        if code != 0:
            return f"Git branch error: {stderr}"
        return f"Branches in {repo.name}:\n{stdout}"

    b_name = branch_name.strip()
    if b_name.startswith("-") or ".." in b_name or not _VALID_BRANCH_RE.match(b_name):
        return f"Git branch error: invalid branch name '{b_name}'."

    code, stdout, _ = _run_git(["branch", "--list", "--", b_name], repo)
    if stdout:
        sw_code, sw_out, sw_err = _run_git(["checkout", b_name], repo)
        if sw_code != 0:
            return f"Git checkout failed: {sw_err or sw_out}"
        return f"Switched to branch '{b_name}': {sw_out or sw_err}"
    else:
        cr_code, cr_out, cr_err = _run_git(["checkout", "-b", b_name], repo)
        if cr_code != 0:
            return f"Git branch creation failed: {cr_err or cr_out}"
        return f"Created and switched to new branch '{b_name}': {cr_out or cr_err}"
