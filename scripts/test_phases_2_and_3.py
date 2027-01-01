"""
Automated Test Suite for Yum Phase 2 & 3 Capabilities:
- Windows system, media, hardware, and maintenance
- Software package management (winget)
- File superpowers (organizer & search)
- Voice journaling
- GUI automation & workspace presets
- Direct command matchers
"""

import os
import shutil
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import tools.windows_tools as windows_tools
import tools.package_tools as package_tools
import tools.file_superpowers as file_superpowers
import tools.journal_tools as journal_tools
import tools.gui_tools as gui_tools
from tools.matchers import (
    find_direct_media_request,
    find_direct_lock_pc_request,
    find_direct_maintenance_request,
    find_direct_workspace_mode_request,
    find_direct_organize_request,
)


def test_windows_tools():
    print("[TEST] 1. Testing Windows Tools...")
    # Disk space
    disk = windows_tools.get_disk_space()
    assert "Drive C:" in disk or "Drive D:" in disk, f"Disk check failed: {disk}"
    print(f" -> Disk check output:\n{disk}")

    # Clean temp files
    temp_res = windows_tools.clean_temp_files()
    assert "Cleaned up" in temp_res or "reclaimed" in temp_res, f"Temp clean failed: {temp_res}"
    print(f" -> Temp cleanup: {temp_res}")

    # Kill frozen processes
    frozen_res = windows_tools.kill_frozen_processes()
    assert "responsive" in frozen_res or "Terminated" in frozen_res, f"Frozen proc check failed: {frozen_res}"
    print(f" -> Frozen process check: {frozen_res}")

    # Media simulation (safe key events)
    media_res = windows_tools.media_play_pause()
    assert "Toggled" in media_res, f"Media toggle failed: {media_res}"
    print(f" -> Media key simulation: {media_res}")


def test_package_tools():
    print("[TEST] 2. Testing Software Package Management (winget)...")
    res = package_tools.search_software("vlc")
    assert "vlc" in res.lower() or "VideoLAN" in res or "found" in res.lower(), f"Search failed: {res}"
    print(f" -> Winget search result sample:\n{res[:150]}...")


def test_file_superpowers():
    print("[TEST] 3. Testing File Organizer & PC Search...")
    test_sandbox = PROJECT_ROOT / "data" / "organizer_sandbox"
    test_sandbox.mkdir(parents=True, exist_ok=True)

    try:
        # Create sample files
        (test_sandbox / "image1.png").write_text("dummy image", encoding="utf-8")
        (test_sandbox / "document1.pdf").write_text("dummy doc", encoding="utf-8")
        (test_sandbox / "script1.py").write_text("print('hello')", encoding="utf-8")
        (test_sandbox / "installer1.exe").write_text("dummy exe", encoding="utf-8")

        # Organize folder
        org_res = file_superpowers.organize_folder(str(test_sandbox))
        assert "Organized" in org_res, f"Organize failed: {org_res}"
        print(f" -> Organize result: {org_res}")

        # Verify subfolders
        assert (test_sandbox / "Images" / "image1.png").exists()
        assert (test_sandbox / "Documents" / "document1.pdf").exists()
        assert (test_sandbox / "Code" / "script1.py").exists()
        assert (test_sandbox / "Installers" / "installer1.exe").exists()
    finally:
        shutil.rmtree(test_sandbox, ignore_errors=True)

    # Test file search
    search_res = file_superpowers.search_pc_files("yum_assistant.py", drive="d", max_results=5)
    assert "yum_assistant.py" in search_res, f"File search failed: {search_res}"
    print(f" -> File search result:\n{search_res}")


def test_journal_tools():
    print("[TEST] 4. Testing Voice Journaling...")
    orig_journal = journal_tools.JOURNAL_FILE
    temp_journal = PROJECT_ROOT / "notes" / "journal_test.md"
    journal_tools.JOURNAL_FILE = temp_journal
    try:
        # Add entry in isolated temp journal
        add_res = journal_tools.add_journal_entry("Testing Yum Phase 2 & 3 capabilities today.", mood="excited")
        assert "recorded" in add_res.lower(), f"Journal write failed: {add_res}"
        print(f" -> Journal write: {add_res}")

        # Read entries
        read_res = journal_tools.read_recent_journal(days=2)
        assert "Testing Yum Phase 2 & 3" in read_res, f"Journal read failed: {read_res}"
        print(f" -> Journal read passed.")
    finally:
        journal_tools.JOURNAL_FILE = orig_journal
        if temp_journal.exists():
            temp_journal.unlink()


def test_gui_and_workspace():
    print("[TEST] 5. Testing GUI & Workspace Presets...")
    mode_res = gui_tools.set_workspace_mode("coding")
    assert "Coding mode activated" in mode_res, f"Mode switch failed: {mode_res}"
    print(f" -> Workspace preset: {mode_res}")


def test_matchers():
    print("[TEST] 6. Testing Voice Intent Matchers...")
    assert find_direct_media_request("pause music") == "play_pause"
    assert find_direct_media_request("skip song") == "next"
    assert find_direct_media_request("previous track") == "previous"
    assert find_direct_lock_pc_request("lock my pc") is True
    assert find_direct_maintenance_request("empty the recycle bin") == "recycle_bin"
    assert find_direct_maintenance_request("clean temp files") == "clean_temp"
    assert find_direct_maintenance_request("check disk space") == "disk_space"
    assert find_direct_workspace_mode_request("activate focus mode") == "focus"
    assert find_direct_organize_request("clean up my downloads") == "downloads"
    print(" -> All Voice Matchers passed.")


if __name__ == "__main__":
    test_windows_tools()
    test_package_tools()
    test_file_superpowers()
    test_journal_tools()
    test_gui_and_workspace()
    test_matchers()
    print("\n==============================================")
    print("PHASES 2 & 3 VERIFICATION PASSED! (100%)")
    print("==============================================")
