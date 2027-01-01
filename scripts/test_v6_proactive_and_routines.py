"""
Verification Test Suite for Yum V6 Capabilities:
- Intelligent daily morning briefing
- End-of-day standup recap
- Active screen context awareness
- Direct voice matchers & router pipeline
"""

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from tools.routine_tools import get_daily_briefing, get_daily_standup_recap
from tools.proactive_screen import get_screen_work_context, analyze_active_workflow
from tools.matchers import find_direct_routine_request, find_direct_workflow_request
from tools.router import route_direct_command


class MockBridge:
    def __init__(self):
        self.events = []
    def emit_tool_event(self, tool_name, status, details=""):
        self.events.append((tool_name, status, details))
    def emit_state(self, state, details=None):
        pass


def test_routines():
    print("[TEST 1] Testing Daily Briefing & Standup Recap...")

    # 1. Briefing
    briefing = get_daily_briefing()
    assert "daily briefing" in briefing.lower() or "good" in briefing.lower(), f"Briefing failed: {briefing}"
    assert "priorities" in briefing.lower() or "weather" in briefing.lower()
    print(" -> Daily briefing generated successfully:")
    for line in briefing.splitlines()[:3]:
        print(f"   {line}")

    # 2. Standup
    standup = get_daily_standup_recap()
    assert "daily standup recap" in standup.lower()
    assert "code commits" in standup.lower()
    print(" -> Standup recap generated successfully.")


def test_screen_context():
    print("[TEST 2] Testing Screen Context Awareness...")

    ctx = get_screen_work_context()
    assert isinstance(ctx, dict)
    assert "category" in ctx
    assert "window_title" in ctx
    assert "summary" in ctx
    print(f" -> Screen context detected: category='{ctx['category']}', process='{ctx['process_name']}'")

    summary = analyze_active_workflow()
    assert isinstance(summary, str) and len(summary) > 5
    print(f" -> Active workflow summary: '{summary}'")


def test_matchers_and_routing():
    print("[TEST 3] Testing Routine & Screen Matchers + Router...")

    # Routine matchers
    assert find_direct_routine_request("give me my morning briefing") == "briefing"
    assert find_direct_routine_request("daily briefing") == "briefing"
    assert find_direct_routine_request("give me my daily standup") == "standup"
    assert find_direct_routine_request("what did i do today") == "standup"
    print(" -> Routine matchers passed.")

    # Screen workflow matcher
    assert find_direct_workflow_request("what am i working on") is True
    assert find_direct_workflow_request("check my workflow") is True
    assert find_direct_workflow_request("what is the weather") is False
    print(" -> Screen workflow matchers passed.")

    # Router pipeline
    bridge = MockBridge()
    b_resp = route_direct_command("give me my morning briefing", bridge, [], "", None)
    assert b_resp is not None and ("briefing" in b_resp.lower() or "good" in b_resp.lower())
    print(" -> Router response for briefing passed.")

    s_resp = route_direct_command("what am i working on", bridge, [], "", None)
    assert s_resp is not None
    print(f" -> Router response for workflow: '{s_resp}'")


if __name__ == "__main__":
    test_routines()
    test_screen_context()
    test_matchers_and_routing()
    print("\n==============================================")
    print("YUM V6 ROUTINES & SCREEN CONTEXT PASSED! (100%)")
    print("==============================================")
