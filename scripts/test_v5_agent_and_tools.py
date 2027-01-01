"""
Automated Test Suite for Yum V5 — Smart Agent:
- Terminal command execution & safety guards
- Git tools (status, log, diff, branch)
- Agent goal intent detection
- Autonomous agent goal planning
"""

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from tools.terminal_tools import run_terminal_command
from tools.git_tools import git_status, git_log, git_diff, git_branch
from tools.matchers import find_direct_git_request, find_direct_agent_goal_request
from llm.agent import is_agent_goal, plan_goal, execute_agent_goal


class MockBridge:
    def __init__(self):
        self.events = []
        self.states = []

    def emit_state(self, state, details=None):
        self.states.append((state, details))

    def emit_tool_event(self, tool_name, status, details=""):
        self.events.append((tool_name, status, details))


def test_terminal_tools():
    print("[TEST 1] Testing Terminal Command Runner & Safety Guards...")

    # Safe command
    res = run_terminal_command("echo 'Hello Yum V5 Agent'")
    assert "Hello Yum V5 Agent" in res, f"Echo failed: {res}"
    assert "Exit Code: 0" in res
    print(" -> Safe command output passed.")

    # Dangerous command blocking
    blocked_res = run_terminal_command("rmdir /s /q C:\\Windows")
    assert "Command execution blocked" in blocked_res
    print(" -> Dangerous command blocking passed.")

    blocked_res2 = run_terminal_command("format d: /q")
    assert "Command execution blocked" in blocked_res2
    print(" -> Format command blocking passed.")


def test_git_tools():
    print("[TEST 2] Testing Git Tools...")
    import subprocess
    import shutil

    sandbox = PROJECT_ROOT / "data" / "git_sandbox"
    sandbox.mkdir(parents=True, exist_ok=True)

    try:
        # Initialize test repository
        subprocess.run(["git", "init"], cwd=str(sandbox), capture_output=True, check=True)
        subprocess.run(["git", "config", "user.name", "YumTest"], cwd=str(sandbox), capture_output=True)
        subprocess.run(["git", "config", "user.email", "yum@test.local"], cwd=str(sandbox), capture_output=True)

        # Create sample file & test git_status
        test_file = sandbox / "README.md"
        test_file.write_text("# Test Repo\nHello Git", encoding="utf-8")

        status = git_status(str(sandbox))
        assert "Changes" in status or "README.md" in status or "Repository:" in status, f"Git status failed: {status}"
        print(f" -> Git status sample:\n   {status.splitlines()[0]}")

        # Test commit
        from tools.git_tools import git_commit
        commit_res = git_commit("Initial test commit", project_name=str(sandbox))
        assert "Committed" in commit_res or "Initial test commit" in commit_res, f"Commit failed: {commit_res}"
        print(f" -> Git commit output: {commit_res}")

        # Git log
        log = git_log(project_name=str(sandbox), max_commits=3)
        assert "Initial test commit" in log, f"Git log failed: {log}"
        print(f" -> Git log output:\n   {log.splitlines()[0]}")

        # Git diff after modifying
        test_file.write_text("# Test Repo\nHello Git Modified", encoding="utf-8")
        diff = git_diff(project_name=str(sandbox))
        assert "Modified" in diff or "diff" in diff, f"Git diff failed: {diff}"
        print(" -> Git diff output passed.")

        # Git branch
        branch = git_branch(project_name=str(sandbox))
        assert "master" in branch or "main" in branch or "*" in branch, f"Git branch failed: {branch}"
        print(" -> Git branch output passed.")

    finally:
        import os, stat
        def _clear_readonly(func, path_str, _exc):
            os.chmod(path_str, stat.S_IWRITE)
            func(path_str)
        if sandbox.exists():
            shutil.rmtree(sandbox, onerror=_clear_readonly)


def test_agent_matchers_and_planning():
    print("[TEST 3] Testing Agent Matchers & Planner...")

    # Test matchers
    assert is_agent_goal("Yum, check my project and find what's causing this bug") is True
    assert is_agent_goal("Check git status") is True
    assert is_agent_goal("Run the tests then fix any errors") is True
    assert is_agent_goal("what is the weather today") is False
    print(" -> Intent detection passed.")

    # Direct matchers
    git_m = find_direct_git_request("check git status")
    assert git_m is not None and git_m[0] == "git_status"

    agent_m = find_direct_agent_goal_request("check my project and find what's causing this bug")
    assert agent_m is not None
    print(" -> Direct matchers passed.")

    # Planning
    plan = plan_goal("Check my project tests and verify git status")
    assert isinstance(plan, list) and len(plan) >= 2, f"Plan failed: {plan}"
    print(f" -> Goal decomposition passed ({len(plan)} steps generated).")


def test_agent_execution_loop():
    print("[TEST 4] Testing Autonomous Execution Loop...")
    bridge = MockBridge()
    goal = "Check git status and verify terminal environment"

    report = execute_agent_goal(goal, bridge=bridge, max_steps=2)
    assert report and len(report) > 20, f"Execution failed: {report}"
    assert len(bridge.states) > 0, "No HUD bridge state emitted"
    print(" -> Autonomous execution report generated successfully:")
    for line in report.splitlines()[:4]:
        print(f"   {line}")


if __name__ == "__main__":
    test_terminal_tools()
    test_git_tools()
    test_agent_matchers_and_planning()
    test_agent_execution_loop()
    print("\n==============================================")
    print("YUM V5 SMART AGENT VERIFICATION PASSED! (100%)")
    print("==============================================")
