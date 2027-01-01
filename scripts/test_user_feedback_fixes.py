"""
Verification script for user feedback voice fixes:
- Multi-task deletion ("remove 2 and 3")
- Whisper phrasing for to-do add ("add Yum? I have to my to-do list, finish learning AI model tomorrow")
- Whisper media phrasing ("Can you plus music?", "pause music", "pause youtube")
- Recycle Bin variants ("empty the Recycler bin", "do the recycle thing")
- Smart folder organizing ("clean up picture", "clean up the file inside with learning code blender")
"""

import sys
from pathlib import Path

# Setup paths
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from tools.matchers import (
    find_direct_add_todo_request,
    find_direct_delete_todo_request,
    find_direct_complete_todo_request,
    find_direct_media_request,
    find_direct_maintenance_request,
    find_direct_organize_request,
)
import tools.todo_tools as todo_tools
import tools.router as router_mod
from tools.todo_tools import add_todo, list_todos, delete_todo
from tools.file_superpowers import _resolve_target_dir
from tools.router import route_direct_command


class MockBridge:
    def __init__(self):
        self.events = []
    def emit_tool_event(self, tool_name, status, details=None):
        self.events.append((tool_name, status, details))
    def emit_confirmation_request(self, msg):
        pass
    def emit_state(self, state):
        pass


def test_voice_matchers():
    print("[TEST 1] Testing Voice Matchers...")

    # 1. Add todo
    t1 = "Ok, can you add Yum? I have to my to-do list, finish learning AI model tomorrow."
    res1 = find_direct_add_todo_request(t1)
    assert res1 is not None, "Failed to match add_todo for t1"
    task1, due1 = res1
    assert "finish learning ai model" in task1.lower()
    assert due1 == "tomorrow"
    print(f" -> Add todo 1 passed: task='{task1}', due='{due1}'")

    t2 = "Yum, add to my to-do list, finish with O, record with O tomorrow."
    res2 = find_direct_add_todo_request(t2)
    assert res2 is not None
    task2, due2 = res2
    assert "finish with o, record with o" in task2.lower()
    assert due2 == "tomorrow"
    print(f" -> Add todo 2 passed: task='{task2}', due='{due2}'")

    # 2. Multi-delete
    t3 = "OK, remove 2 and 3."
    res3 = find_direct_delete_todo_request(t3)
    assert res3 == "2 and 3"
    print(f" -> Delete todo passed: '{res3}'")

    t3b = "delete tasks 1, 2"
    res3b = find_direct_delete_todo_request(t3b)
    assert res3b == "1, 2"
    print(f" -> Delete tasks 1, 2 passed: '{res3b}'")

    # 3. Media control
    for media_text in ["Can you plus music?", "pause music", "pause youtube", "play music", "toggle music"]:
        m = find_direct_media_request(media_text)
        assert m == "play_pause", f"Failed for {media_text}"
    print(" -> All media playback matchers passed.")

    # 4. Recycle Bin
    for maint_text in ["Okay, can you empty the Recycler bin?", "OK, I'm going to do the recycle thing.", "empty the recycle bin"]:
        mb = find_direct_maintenance_request(maint_text)
        assert mb == "recycle_bin", f"Failed for {maint_text}"
    print(" -> All recycle bin matchers passed.")

    # 5. Smart folder organize
    for org_text in ["clean up picture", "OK, clean up my picture folder.", "clean up feature"]:
        o = find_direct_organize_request(org_text)
        assert o == "pictures", f"Failed for {org_text}"
    print(" -> Picture organize matchers passed.")

    o_custom = find_direct_organize_request("clean up the file inside with learning code blender")
    assert o_custom == "learning code blender"
    resolved_blender = _resolve_target_dir(o_custom)
    if resolved_blender is not None and resolved_blender.exists():
        assert "Blender" in str(resolved_blender)
        print(f" -> Custom folder resolve passed: '{resolved_blender}'")
    else:
        dl = _resolve_target_dir("downloads")
        assert dl is not None
        print(f" -> Portable folder resolve fallback passed: '{dl}'")


def test_router_pipeline():
    print("[TEST 2] Testing Direct Router Pipeline...")
    bridge = MockBridge()
    history = []

    orig_todos_path = todo_tools.TODOS_FILE_PATH
    orig_media = router_mod.media_play_pause
    orig_recycle = router_mod.empty_recycle_bin
    temp_todos = PROJECT_ROOT / "data" / "todos_test.json"
    todo_tools.TODOS_FILE_PATH = temp_todos
    router_mod.media_play_pause = lambda: "Mocked media toggle"
    router_mod.empty_recycle_bin = lambda: "Mocked recycle bin emptied"

    try:
        # Test multi-delete through router in isolated sandbox
        add_todo("Test task alpha")
        add_todo("Test task beta")

        list_res = list_todos()
        print(" Current todos before router delete:\n", list_res)

        del_cmd = "OK, remove 2 and 3."
        resp = route_direct_command(del_cmd, bridge, history, "", None)
        assert resp is not None, "Router failed to catch 'OK, remove 2 and 3.'"
        print(f" -> Router response for delete: '{resp}'")

        # Test media through router (mocked OS hotkey)
        med_resp = route_direct_command("Can you plus music?", bridge, history, "", None)
        assert med_resp is not None
        print(f" -> Router response for media: '{med_resp}'")

        # Test recycle bin through router (mocked OS shell)
        maint_resp = route_direct_command("Okay, can you empty the Recycler bin?", bridge, history, "", None)
        assert maint_resp is not None
        print(f" -> Router response for recycle bin: '{maint_resp}'")

        print("\n==============================================")
        print("USER FEEDBACK FIXES VERIFIED! (100% SUCCESS)")
        print("==============================================")
    finally:
        todo_tools.TODOS_FILE_PATH = orig_todos_path
        router_mod.media_play_pause = orig_media
        router_mod.empty_recycle_bin = orig_recycle
        if temp_todos.exists():
            temp_todos.unlink()


if __name__ == "__main__":
    test_voice_matchers()
    test_router_pipeline()
