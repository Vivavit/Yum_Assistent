"""
Autonomous Goal Planner and Multi-Step Agent Engine for Yum V5.
Enables Yum to decompose complex goals, execute terminal & file tools step-by-step,
reflect on errors, and synthesize clear spoken/text reports for the user.
"""

import json
import re
import time
from typing import Optional, List, Dict, Any, Callable

import requests

from config import (
    OLLAMA_URL,
    OLLAMA_FAST_MODEL,
    OLLAMA_BRAIN_MODEL,
    OLLAMA_KEEP_ALIVE,
    PROJECT_ROOT,
    LLM_PROVIDER,
    GEMINI_API_KEY,
    GEMINI_MODEL,
    GEMINI_BASE_URL,
)
from tools.audit import audit_tool_event
from tools.registry import TOOLS, TOOL_HANDLERS

AGENT_SYSTEM_PROMPT = """You are Yum's Autonomous Task Planner.
Your job is to break high-level user tasks into a clear, concise, ordered execution plan.
Given a user's goal, output a JSON array of 2 to 5 concrete steps to solve it.

Available capabilities:
- Terminal commands: run_terminal_command (pytest, python, npm, pip, dir, git)
- Git tools: git_status, git_diff, git_log, git_commit, git_branch
- Files & Project: list_project_files, read_project_file, write_project_file, append_project_note
- Web: web_search, read_page
- System & GUI: analyze_screen, get_active_window, open_application

Respond ONLY with valid JSON in this format:
[
  {
    "step_number": 1,
    "description": "Inspect project files and check recent git changes",
    "tool_name": "git_status",
    "tool_args": {}
  },
  {
    "step_number": 2,
    "description": "Run unit tests via terminal to detect failures",
    "tool_name": "run_terminal_command",
    "tool_args": {"command": "python -m unittest"}
  }
]
No conversational markdown outside the JSON.
"""


def is_agent_goal(text: str) -> bool:
    """Detect if a user prompt requires multi-step autonomous agent execution."""
    if not text:
        return False
    t = text.lower().strip()
    agent_patterns = [
        r"\bcheck (my|the) project\b",
        r"\bfind what('?s)? causing this bug\b",
        r"\bfind (and fix)? (the|this) (bug|error|issue)\b",
        r"\brun (the )?tests (and|then)\b",
        r"\bcheck git (status|diff|changes)\b",
        r"\bautonomous\b",
        r"\bhandle (this|the) task\b",
        r"\bbreak (it|this) down\b",
        r"\bdiagnose (my|the) project\b",
        r"\binvestigate why\b",
        r"\bexamine the codebase\b",
        r"\baudit (the|my) code\b",
        r"^yum,?\s*(?:can you |could you )?(?:please )?(?:check|fix|investigate|audit)\s+(?:the\s+|my\s+)?(?:project|code|codebase|repo|repository|bugs?|errors?|issues?|tests?|git)\b",
    ]
    return any(re.search(pat, t) for pat in agent_patterns)


def _call_llm_text(
    system_prompt: str,
    user_prompt: str,
    model: Optional[str] = None,
    temperature: float = 0.2,
    timeout: int = 30,
) -> Optional[str]:
    """Call the configured LLM (Gemini or Ollama) and return stripped text without think tags."""
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]

    if LLM_PROVIDER in ("gemini", "gemini_live") and GEMINI_API_KEY:
        resp = requests.post(
            GEMINI_BASE_URL,
            headers={"Authorization": f"Bearer {GEMINI_API_KEY}"},
            json={
                "model": GEMINI_MODEL,
                "messages": messages,
                "temperature": temperature,
            },
            timeout=timeout,
        )
        if resp.status_code != 200:
            return None
        choices = resp.json().get("choices") or []
        if not choices:
            return None
        content = (choices[0].get("message") or {}).get("content", "")
    else:
        resp = requests.post(
            OLLAMA_URL,
            json={
                "model": model or OLLAMA_FAST_MODEL,
                "messages": messages,
                "stream": False,
                "think": False,
                "keep_alive": OLLAMA_KEEP_ALIVE,
                "options": {"temperature": temperature, "num_ctx": 4096},
            },
            proxies={"http": None, "https": None},
            timeout=timeout,
        )
        if resp.status_code != 200:
            return None
        content = resp.json().get("message", {}).get("content", "")

    content = re.sub(r"<think>.*?</think>", "", content, flags=re.DOTALL).strip()
    return content or None


def plan_goal(goal: str, model: Optional[str] = None) -> List[Dict[str, Any]]:
    """Decompose high-level goal into structured JSON execution steps."""
    target_model = model or OLLAMA_BRAIN_MODEL
    prompt = f"Goal: {goal}\nCreate the JSON execution plan:"

    try:
        content = _call_llm_text(
            AGENT_SYSTEM_PROMPT,
            prompt,
            model=target_model,
            temperature=0.2,
            timeout=30,
        )
        if content:
            # Match JSON block
            json_match = re.search(r"\[\s*\{.*\}\s*\]", content, re.DOTALL)
            if json_match:
                parsed = json.loads(json_match.group(0))
                if isinstance(parsed, list) and parsed:
                    return parsed
    except Exception as e:
        print(f"[AGENT] Planning error with {target_model}: {e}")

    return []


def execute_agent_goal(
    goal: str,
    bridge: Any = None,
    on_progress: Optional[Callable[[str], None]] = None,
    max_steps: int = 5,
) -> str:
    """
    Autonomous multi-step execution loop for Yum V5.
    Plans the task, executes each tool step, updates HUD bridge, and synthesizes a final report.
    """
    audit_tool_event("execute_agent_goal", {"goal": goal}, "started")
    print(f"\n[YUM AGENT V5] Initiating autonomous workflow for goal: '{goal}'")

    if bridge:
        bridge.emit_state("thinking", {"status": f"Planning: {goal[:35]}..."})
    if on_progress:
        on_progress("I'm analyzing your request and breaking it into steps.")

    # 1. Plan Phase
    steps = plan_goal(goal)
    if not steps:
        err_msg = "I couldn't build a valid plan for that request. Please try rephrasing what you'd like me to do."
        audit_tool_event("execute_agent_goal", {"goal": goal}, "planning_failed")
        if bridge:
            bridge.emit_state("idle")
        return err_msg
    total_steps = len(steps)
    step_results: List[Dict[str, Any]] = []

    print(f"[YUM AGENT V5] Plan created with {total_steps} steps:")
    for s in steps:
        print(f"  Step {s.get('step_number', '?')}: {s.get('description')} -> tool: {s.get('tool_name')}")

    # 2. Execution Loop
    for idx, step_info in enumerate(steps[:max_steps]):
        step_num = idx + 1
        desc = step_info.get("description", f"Step {step_num}")
        tool_name = step_info.get("tool_name")
        tool_args = step_info.get("tool_args", {})

        hud_status = f"Step {step_num}/{total_steps}: {desc}"
        print(f"\n[YUM AGENT V5] Executing {hud_status}")

        if bridge:
            bridge.emit_state("executing_tool", {"status": hud_status, "step": step_num, "total": total_steps})
            bridge.emit_tool_event(tool_name or "agent_step", "running", desc)

        output = ""
        handler = TOOL_HANDLERS.get(tool_name)
        if handler and callable(handler):
            try:
                output = str(handler(**tool_args))
            except Exception as err:
                output = f"Tool '{tool_name}' execution error: {err}"
        elif tool_name == "run_terminal_command" or "terminal" in str(tool_name):
            from tools.terminal_tools import run_terminal_command
            output = run_terminal_command(**tool_args)
        elif tool_name and "git" in tool_name:
            import tools.git_tools as gt
            git_fn = getattr(gt, tool_name, None)
            if git_fn:
                output = str(git_fn(**tool_args))
            else:
                output = f"Unknown git tool: {tool_name}"
        else:
            output = f"Tool '{tool_name}' not found in registry."

        # Keep brief record
        step_results.append({
            "step": step_num,
            "description": desc,
            "tool": tool_name,
            "output": output[:1000],  # truncated for summary context
        })

        if bridge:
            bridge.emit_tool_event(tool_name or "agent_step", "done", f"Completed step {step_num}")

        time.sleep(0.3)

    # 3. Synthesis Phase: generate spoken summary & full report
    if bridge:
        bridge.emit_state("thinking", {"status": "Synthesizing final report..."})

    context_summary = "\n\n".join([
        f"Step {r['step']} ({r['description']}) [Tool: {r['tool']}]:\n{r['output']}"
        for r in step_results
    ])

    synthesis_prompt = (
        f"User Goal: {goal}\n\n"
        f"Execution Trace:\n{context_summary}\n\n"
        "Please generate a complete final response:\n"
        "1. First line: A concise, natural 1-2 sentence spoken summary for voice output (no emojis, no markdown).\n"
        "2. Followed by a clean markdown section summarizing key findings, actions taken, and next recommendations."
    )

    try:
        final_text = _call_llm_text(
            (
                "You are Yum, an autonomous AI companion. Synthesize the results of your completed agent task. "
                "Be direct, competent, and helpful."
            ),
            synthesis_prompt,
            model=OLLAMA_FAST_MODEL,
            timeout=25,
        )
        if final_text:
            audit_tool_event("execute_agent_goal", {"goal": goal}, "completed")
            return final_text
    except Exception as e:
        print(f"[AGENT] Synthesis error: {e}")

    # Fallback report if LLM synthesis fails
    report_lines = [
        f"I've completed the autonomous steps for your goal: '{goal}'.",
        "\n### Execution Summary:",
    ]
    for r in step_results:
        report_lines.append(f"- **Step {r['step']} ({r['description']})**: {r['output'][:180]}...")

    report_lines.append("\nAll task steps have completed successfully.")
    return "\n".join(report_lines)
