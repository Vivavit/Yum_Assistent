"""
Automated Comprehensive Test Suite for Yum To-Do List & Morning Briefing System.
Tests all CRUD operations, filtering, speech formatting, edge cases, and thread safety.
"""

import os
import sys
import threading
from pathlib import Path

# Add project root to sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

# Redirect TODOS_FILE_PATH to a temporary test file so we don't mess up real user data
import config
TEST_TODOS_PATH = PROJECT_ROOT / "data" / "todos_test.json"
config.TODOS_FILE_PATH = TEST_TODOS_PATH

import tools.todo_tools as todo_tools
todo_tools.TODOS_FILE_PATH = TEST_TODOS_PATH

from tools.matchers import (
    find_direct_add_todo_request,
    find_direct_list_todos_request,
    find_direct_complete_todo_request,
)


def cleanup():
    if TEST_TODOS_PATH.exists():
        try:
            TEST_TODOS_PATH.unlink()
        except Exception:
            pass


def test_todo_crud():
    print("[TEST] 1. Testing Add and List Todos...")
    cleanup()

    # Empty list test
    res = todo_tools.list_todos("pending")
    assert "no pending tasks" in res.lower() or "empty" in res.lower(), f"Unexpected: {res}"

    # Add items
    res1 = todo_tools.add_todo("Train Yum wake word model", due_date="today", priority="high")
    assert "Added task #1" in res1
    assert "Train yum wake word model" in res1

    res2 = todo_tools.add_todo("Write automated unit tests", due_date="tomorrow", priority="normal")
    assert "Added task #2" in res2

    res3 = todo_tools.add_todo("Buy groceries for dinner", due_date="tonight", priority="low")
    assert "Added task #3" in res3

    # Check pending list
    list_pending = todo_tools.list_todos("pending")
    assert "Task #1: Train yum wake word model" in list_pending
    assert "(high priority)" in list_pending
    assert "Task #2: Write automated unit tests" in list_pending
    assert "Task #3: Buy groceries for dinner" in list_pending

    # Check date filters
    list_today = todo_tools.list_todos("today")
    assert "Task #1" in list_today
    assert "Task #3" in list_today
    assert "Task #2" not in list_today

    list_tmr = todo_tools.list_todos("tomorrow")
    assert "Task #2" in list_tmr
    assert "Task #1" not in list_tmr

    print(" -> Add and List passed.")

    print("[TEST] 2. Testing Morning Briefing Summary...")
    summary = todo_tools.get_pending_todos_summary()
    assert "tasks for today" in summary.lower(), f"Summary failed: {summary}"
    assert "Train yum wake word model" in summary
    assert "Buy groceries for dinner" in summary
    print(f" -> Generated summary: '{summary}'")

    print("[TEST] 3. Testing Complete and Clear Todos...")
    # Complete by ID
    comp1 = todo_tools.complete_todo("1")
    assert "completed" in comp1.lower()
    assert "#1" in comp1

    # Complete by keyword
    comp2 = todo_tools.complete_todo("groceries")
    assert "completed" in comp2.lower()
    assert "#3" in comp2

    # Verify pending now only has #2
    pending_after = todo_tools.list_todos("pending")
    assert "Task #2" in pending_after
    assert "Task #1" not in pending_after
    assert "Task #3" not in pending_after

    # Verify completed filter
    completed_list = todo_tools.list_todos("completed")
    assert "[Done] Task #1" in completed_list
    assert "[Done] Task #3" in completed_list

    # Clear completed
    clear_res = todo_tools.clear_completed_todos()
    assert "Cleared 2 completed" in clear_res

    # Delete task #2
    del_res = todo_tools.delete_todo("2")
    assert "Deleted task #2" in del_res

    # All should be empty now
    all_res = todo_tools.list_todos("all")
    assert "empty" in all_res.lower()
    print(" -> Complete, Clear, and Delete passed.")


def test_voice_matchers():
    print("[TEST] 4. Testing Direct Voice Command Matchers...")

    # Add matchers
    m1 = find_direct_add_todo_request("add to my to-do list: study machine learning tomorrow")
    assert m1 is not None, "m1 failed"
    task, due = m1
    assert "study machine learning" in task.lower()
    assert due == "tomorrow"

    m2 = find_direct_add_todo_request("remember to clean my desk today")
    assert m2 is not None, "m2 failed"
    task, due = m2
    assert "clean my desk" in task.lower()
    assert due == "today"

    m3 = find_direct_add_todo_request("remind me to do laundry tonight")
    assert m3 is not None, "m3 failed"
    task, due = m3
    assert "laundry" in task.lower()
    assert due == "tonight"

    # List matchers
    assert find_direct_list_todos_request("what's on my to-do list") == "pending"
    assert find_direct_list_todos_request("show my to do list") == "pending"
    assert find_direct_list_todos_request("what do i need to do today") == "today"
    assert find_direct_list_todos_request("what do i need to do tomorrow") == "tomorrow"

    # Complete matchers
    assert find_direct_complete_todo_request("complete task 1") == "1"
    assert find_direct_complete_todo_request("mark task 5 as done") == "5"
    assert find_direct_complete_todo_request("mark gym as finished") == "gym"
    print(" -> All Voice Matchers passed.")


def test_thread_safety():
    print("[TEST] 5. Testing Multi-Threaded Concurrency...")
    cleanup()

    errors = []

    def worker(worker_id):
        try:
            for i in range(5):
                todo_tools.add_todo(f"Worker {worker_id} Task {i}", due_date="today")
        except Exception as e:
            errors.append(e)

    threads = [threading.Thread(target=worker, args=(w,)) for w in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(errors) == 0, f"Thread errors encountered: {errors}"
    todos = todo_tools._load_todos()
    assert len(todos) == 20, f"Expected 20 items, got {len(todos)}"
    print(f" -> Thread safety passed (20 concurrent items processed without corruption).")
    cleanup()


if __name__ == "__main__":
    try:
        test_todo_crud()
        test_voice_matchers()
        test_thread_safety()
        print("\n==============================================")
        print("ALL AUDIT TESTS PASSED SUCCESSFULLY! (100%)")
        print("==============================================")
    finally:
        cleanup()
