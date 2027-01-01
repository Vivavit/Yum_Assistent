"""
Ollama LLM client with multi-round tool-calling and streaming sentence-by-sentence TTS for Yum.
"""

import json
import re
from typing import Optional, List, Dict, Any, Callable
import requests

from config import (
    LLM_PROVIDER,
    GEMINI_API_KEY,
    GEMINI_MODEL,
    GEMINI_BASE_URL,
    OLLAMA_URL,
    OLLAMA_MODEL,
    OLLAMA_FAST_MODEL,
    OLLAMA_BRAIN_MODEL,
    OLLAMA_KEEP_ALIVE,
    MAX_TOOL_ROUNDS,
    MAX_TOOL_RESULT_CHARS,
)
from tools.registry import TOOLS, TOOL_HANDLERS, audit_tool_event, select_tools_for_query
from llm.history import truncate_tool_content, sanitize_untrusted_text


class _GeminiFallbackError(RuntimeError):
    """Raised on retryable Gemini REST failures (HTTP 429/5xx/network) to trigger Ollama fallback."""


def is_complex_or_creative_request(text: str) -> bool:
    """Detect if request requires the Big Brain model (deep brainstorming, file creation, complex reasoning)."""
    if not text:
        return False
    t = text.lower()
    brain_indicators = [
        "brainstorm", "creative", "architect", "deeply", "complex",
        "create", "make a", "write", "organize", "setup",
        "essay", "story", "explanation", "analyze", "compare",
        "step by step", "guide", "design", "ideas", "idea",
        "blank project", "new project", "note", "script", "code",
        "can you make", "can you create", "can you write",
    ]
    return any(indicator in t for indicator in brain_indicators)


def _split_into_sentences(text: str) -> List[str]:
    """Split text into spoken sentence units, preserving numbered lists (e.g. 1., 2.)."""
    parts = re.split(r'((?<!\b\d)[.!?]+(?:\s+|$))', text)
    sentences = []
    current = ""
    for part in parts:
        current += part
        if re.search(r'(?<!\b\d)[.!?]+(?:\s+|$)', part):
            s = current.strip()
            if s and not re.match(r'^\d+[\.\)]?$', s):
                sentences.append(s)
                current = ""
    if current.strip():
        sentences.append(current.strip())
    return sentences


_ACTION_PROMISE_RE = re.compile(
    r"(?:"
    r"\b(?:let me|i'll|i will|i'm going to|im going to|hang tight|one sec|give me a (?:sec|second|moment)|"
    r"opening|launching|firing up|playing|searching|researching|looking up|checking|digging up|pulling up|"
    r"how about i|want me to)\b"
    r".*\b(?:youtube|website|web|online|internet|search|research|latest|info|information|article|ai|"
    r"artificial intelligence|topic|news|app|application|browser|music|song|video|timer|alarm|reminder|"
    r"file|note|volume|brightness|screen|window|todo|to-do|pc|computer|for you|that up|it up)\b"
    r")|\b(?:spin some tunes|queue up some)\b",
    re.IGNORECASE | re.DOTALL,
)


def _to_openai_messages(messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Convert Yum/Ollama messages into OpenAI-compatible messages for Gemini.

    Converts orphaned `role: "tool"` messages (e.g., from direct web_search routing
    without a preceding assistant tool_calls turn) into user context messages so
    Gemini REST does not reject them with HTTP 400.
    """
    converted: List[Dict[str, Any]] = []
    pending_tool_ids: List[str] = []
    emitted_tool_ids = set()
    call_counter = 0

    for msg in messages:
        role = msg.get("role", "user")
        if role == "assistant" and msg.get("tool_calls"):
            openai_calls = []
            pending_tool_ids = []
            for tc in msg.get("tool_calls", []):
                call_counter += 1
                call_id = tc.get("id") or f"call_{call_counter}"
                fn = tc.get("function") or {}
                args = fn.get("arguments", {})
                if not isinstance(args, str):
                    args = json.dumps(args, ensure_ascii=False)
                openai_calls.append({
                    "id": call_id,
                    "type": "function",
                    "function": {
                        "name": fn.get("name", ""),
                        "arguments": args,
                    },
                })
                pending_tool_ids.append(call_id)
                emitted_tool_ids.add(call_id)
            converted.append({
                "role": "assistant",
                "content": msg.get("content") or "",
                "tool_calls": openai_calls,
            })
        elif role == "tool":
            explicit_id = msg.get("tool_call_id")
            if explicit_id and explicit_id in emitted_tool_ids:
                tool_id = explicit_id
                if explicit_id in pending_tool_ids:
                    pending_tool_ids.remove(explicit_id)
            elif pending_tool_ids:
                tool_id = pending_tool_ids.pop(0)
            else:
                # Orphaned tool output (no matching assistant tool_call) -> pass as user context
                converted.append({
                    "role": "user",
                    "content": f"[Tool result]\n{str(msg.get('content', ''))}",
                })
                continue
            converted.append({
                "role": "tool",
                "tool_call_id": tool_id,
                "content": str(msg.get("content", "")),
            })
        else:
            pending_tool_ids = []
            converted.append({
                "role": role,
                "content": str(msg.get("content", "")),
            })
    return converted


def _chat_with_gemini(
    history: List[Dict[str, str]],
    memory_context: Optional[str] = None,
    on_sentence: Optional[Callable[[str], None]] = None,
    abort_check: Optional[Callable[[], bool]] = None,
    tool_mode: str = "fast",
) -> str:
    """Multi-round tool-calling chat via Gemini's OpenAI-compatible REST endpoint."""
    import copy

    consecutive_failures = 0
    user_text = ""
    for msg in reversed(history):
        if msg.get("role") == "user":
            user_text = msg.get("content", "")
            break

    base_sys_msg = dict(history[0])
    if isinstance(base_sys_msg.get("content"), str):
        base_sys_msg["content"] = re.sub(r"(?m)^\s*/no_think\s*\n?", "", base_sys_msg["content"])

    ephemeral_messages: List[Dict[str, Any]] = [base_sys_msg]
    if memory_context and memory_context != "No relevant memory context.":
        safe_mem = sanitize_untrusted_text(memory_context, max_len=2500)
        ephemeral_messages.append({
            "role": "system",
            "content": f"MEMORY CONTEXT (User Facts & Preferences):\n{safe_mem}",
        })

    ephemeral_tail = copy.deepcopy(history[1:])
    for m in ephemeral_tail:
        if m.get("role") == "tool" and isinstance(m.get("content"), str):
            m["content"] = truncate_tool_content(m["content"], MAX_TOOL_RESULT_CHARS)
    tool_already_executed = bool(ephemeral_tail and ephemeral_tail[-1].get("role") == "tool")
    if tool_already_executed:
        ephemeral_tail.append({
            "role": "system",
            "content": (
                "[SYSTEM NOTE: The tool above ALREADY executed. Summarize the real results clearly "
                "in 1-2 natural spoken sentences for the user.]"
            ),
        })
    ephemeral_messages.extend(ephemeral_tail)

    active_tools = [] if tool_already_executed else select_tools_for_query(user_text, mode=tool_mode)
    headers = {
        "Authorization": f"Bearer {GEMINI_API_KEY}",
        "Content-Type": "application/json",
    }

    for round_number in range(MAX_TOOL_ROUNDS):
        if abort_check and abort_check():
            return ""

        print(f"\n[LLM] Gemini Round {round_number + 1} (Model: {GEMINI_MODEL})")
        want_stream = bool(on_sentence)
        payload: Dict[str, Any] = {
            "model": GEMINI_MODEL,
            "messages": _to_openai_messages(ephemeral_messages),
            "temperature": 0.7,
        }
        if want_stream:
            payload["stream"] = True
        if active_tools:
            payload["tools"] = active_tools

        try:
            response = requests.post(
                GEMINI_BASE_URL,
                headers=headers,
                json=payload,
                timeout=90,
                stream=want_stream,
            )
        except requests.RequestException as error:
            raise _GeminiFallbackError(f"I can't reach Gemini right now: {error}") from error

        if response.status_code == 429 or response.status_code >= 500:
            raise _GeminiFallbackError(
                f"Gemini returned HTTP {response.status_code}: {response.text[:200]}"
            )
        if response.status_code != 200:
            raise RuntimeError(f"Gemini returned HTTP {response.status_code}: {response.text[:300]}")

        content_type = (response.headers.get("content-type") or "").lower()
        aborted = False
        streamed_sentences = False
        if want_stream and "text/event-stream" in content_type:
            content_parts: List[str] = []
            sentence_buf = ""
            tc_accum: Dict[int, Dict[str, Any]] = {}
            for raw_line in response.iter_lines(decode_unicode=True):
                if abort_check and abort_check():
                    aborted = True
                    response.close()
                    break
                if not raw_line or not raw_line.startswith("data:"):
                    continue
                chunk_str = raw_line[5:].strip()
                if chunk_str == "[DONE]":
                    break
                try:
                    chunk = json.loads(chunk_str)
                except json.JSONDecodeError:
                    continue
                delta = ((chunk.get("choices") or [{}])[0].get("delta")) or {}
                piece = delta.get("content") or ""
                if piece:
                    content_parts.append(piece)
                    sentence_buf += piece
                    match = re.search(r'^(.*?(?<!\b\d)[.!?]+(?:\s+|\n+))(.*)$', sentence_buf, flags=re.DOTALL)
                    while match:
                        done_s = re.sub(r'^(?:Yum|Assistant|AI):\s*', '', match.group(1).strip(), flags=re.IGNORECASE).strip()
                        sentence_buf = match.group(2)
                        if done_s and len(done_s) > 2:
                            on_sentence(done_s)
                            streamed_sentences = True
                        match = re.search(r'^(.*?(?<!\b\d)[.!?]+(?:\s+|\n+))(.*)$', sentence_buf, flags=re.DOTALL)
                for tc_delta in delta.get("tool_calls") or []:
                    idx = int(tc_delta.get("index", 0))
                    entry = tc_accum.setdefault(idx, {"id": "", "function": {"name": "", "arguments": ""}})
                    if tc_delta.get("id"):
                        entry["id"] = tc_delta["id"]
                    fn_d = tc_delta.get("function") or {}
                    if fn_d.get("name"):
                        entry["function"]["name"] += fn_d["name"]
                    if fn_d.get("arguments"):
                        entry["function"]["arguments"] += fn_d["arguments"]
            if aborted:
                return ""
            if sentence_buf.strip() and not tc_accum:
                rem = re.sub(r'^(?:Yum|Assistant|AI):\s*', '', sentence_buf.strip(), flags=re.IGNORECASE).strip()
                if rem:
                    on_sentence(rem)
                    streamed_sentences = True
            content = "".join(content_parts).strip()
            raw_tool_calls = [tc_accum[k] for k in sorted(tc_accum)]
        else:
            data = response.json()
            choices = data.get("choices") or []
            if not choices:
                raise RuntimeError("Gemini returned an empty response.")

            msg = choices[0].get("message") or {}
            content = (msg.get("content") or "").strip()
            raw_tool_calls = msg.get("tool_calls") or []

        if not raw_tool_calls:
            if abort_check and abort_check():
                return ""
            clean_final = re.sub(r'^(?:Yum|Assistant|AI):\s*', '', content, flags=re.IGNORECASE).strip()
            print(f"Yum: {clean_final}")
            if on_sentence and clean_final and not streamed_sentences:
                for sentence in _split_into_sentences(clean_final):
                    if abort_check and abort_check():
                        return ""
                    on_sentence(sentence)
            if abort_check and abort_check():
                return ""
            history.append({"role": "assistant", "content": clean_final})
            return clean_final

        # Normalize tool calls into Yum/Ollama format while keeping call IDs for Gemini
        normalized_calls = []
        for idx, tc in enumerate(raw_tool_calls, start=1):
            fn = tc.get("function") or {}
            raw_args = fn.get("arguments", "{}")
            if isinstance(raw_args, str):
                try:
                    parsed_args = json.loads(raw_args)
                except json.JSONDecodeError:
                    parsed_args = {}
            elif isinstance(raw_args, dict):
                parsed_args = raw_args
            else:
                parsed_args = {}
            normalized_calls.append({
                "id": tc.get("id") or f"call_{round_number + 1}_{idx}",
                "function": {
                    "name": fn.get("name", ""),
                    "arguments": parsed_args,
                },
            })

        assistant_tool_msg = {
            "role": "assistant",
            "content": content,
            "tool_calls": normalized_calls,
        }
        history.append(assistant_tool_msg)
        ephemeral_messages.append(assistant_tool_msg)

        for call in normalized_calls:
            tool_name = call["function"]["name"]
            arguments = call["function"]["arguments"]
            call_id = call["id"]

            print(f"[TOOL CALL] {tool_name} {arguments}")
            handler = TOOL_HANDLERS.get(tool_name)
            if handler is None:
                supported_tools = ", ".join(sorted(TOOL_HANDLERS.keys()))
                result = json.dumps({
                    "success": False,
                    "error": "Unknown tool",
                    "action": tool_name,
                    "message": f"Supported tools: {supported_tools}",
                })
            else:
                try:
                    result = handler(**arguments)
                except (TypeError, KeyError, ValueError) as error:
                    result = json.dumps({
                        "success": False,
                        "error": "Invalid arguments",
                        "action": tool_name,
                        "message": str(error),
                    })
                except Exception as error:
                    result = json.dumps({
                        "success": False,
                        "error": "Tool execution failed",
                        "action": tool_name,
                        "message": str(error),
                    })

            history_result = truncate_tool_content(result, MAX_TOOL_RESULT_CHARS)

            history.append({
                "role": "tool",
                "tool_call_id": call_id,
                "content": history_result,
            })
            ephemeral_messages.append({
                "role": "tool",
                "tool_call_id": call_id,
                "content": history_result,
            })
            audit_tool_event(tool_name, arguments, result)

            res_str = str(result).strip().lower()
            is_failure = (
                '{"success": false' in str(result)
                or '{"success":false' in str(result)
                or res_str.startswith(("error:", "execution error", "tool execution failed", "failed:"))
            )
            if is_failure:
                consecutive_failures += 1
                if consecutive_failures >= 3:
                    fail_msg = "I ran into too many errors trying to do that. Let's try something else."
                    if on_sentence:
                        on_sentence(fail_msg)
                    return fail_msg
            else:
                consecutive_failures = 0

    raise RuntimeError("Yum reached the tool-call limit without producing an answer.")


def chat_with_llm(
    history: List[Dict[str, str]],
    memory_context: Optional[str] = None,
    on_sentence: Optional[Callable[[str], None]] = None,
    force_model: Optional[str] = None,
    abort_check: Optional[Callable[[], bool]] = None,
    enable_thinking: bool = False,
    tool_mode: str = "fast",
) -> str:
    """
    Send messages to the configured LLM provider (Gemini API or Ollama),
    handle tool calling rounds, and return the final response.
    When on_sentence is provided, streams the conversational answer sentence-by-sentence.
    """
    if LLM_PROVIDER == "gemini":
        if GEMINI_API_KEY:
            try:
                return _chat_with_gemini(
                    history=history,
                    memory_context=memory_context,
                    on_sentence=on_sentence,
                    abort_check=abort_check,
                    tool_mode=tool_mode,
                )
            except _GeminiFallbackError as err:
                print(f"[ROUTER] Gemini REST unavailable ({err}) — falling back to Ollama.")
        else:
            print("[ROUTER] LLM_PROVIDER=gemini but GEMINI_API_KEY is empty — falling back to Ollama.")

    consecutive_failures = 0

    # Extract latest user message to determine route
    user_text = ""
    for msg in reversed(history):
        if msg.get("role") == "user":
            user_text = msg.get("content", "")
            break

    # Determine active model
    if force_model:
        active_model = force_model
    elif is_complex_or_creative_request(user_text) and OLLAMA_BRAIN_MODEL != OLLAMA_MODEL:
        active_model = OLLAMA_BRAIN_MODEL
        print(f"[ROUTER] Complex/creative task detected -> Big Brain: {active_model}")
        if on_sentence:
            if "brainstorm" in user_text.lower() or "idea" in user_text.lower():
                on_sentence("On it! Let me brainstorm some good ideas for you.")
            elif "create" in user_text.lower() or "write" in user_text.lower() or "file" in user_text.lower():
                on_sentence("Sure thing, let me put that together for you.")
            else:
                on_sentence("Got it, working through that now.")
    else:
        active_model = OLLAMA_BRAIN_MODEL if is_complex_or_creative_request(user_text) else OLLAMA_MODEL
        print(f"[ROUTER] Model: {active_model} (thinking={enable_thinking})")

    # Build ephemeral message list for Ollama without mutating history
    base_sys_msg = dict(history[0])
    if enable_thinking and isinstance(base_sys_msg.get("content"), str):
        base_sys_msg["content"] = re.sub(r"(?m)^\s*/no_think\s*\n?", "", base_sys_msg["content"])
    ephemeral_messages = [base_sys_msg]
    if memory_context and memory_context != "No relevant memory context.":
        safe_mem = sanitize_untrusted_text(memory_context, max_len=2000)
        ephemeral_messages.append({
            "role": "system",
            "content": f"MEMORY CONTEXT (User Facts & Preferences):\n{safe_mem}",
        })
    import copy
    ephemeral_tail = copy.deepcopy(history[1:])
    for m in ephemeral_tail:
        if m.get("role") == "tool" and isinstance(m.get("content"), str):
            m["content"] = truncate_tool_content(m["content"], MAX_TOOL_RESULT_CHARS)
    tool_already_executed = bool(ephemeral_tail and ephemeral_tail[-1].get("role") == "tool")
    if tool_already_executed:
        ephemeral_tail.append({
            "role": "system",
            "content": (
                "[SYSTEM NOTE: The tool above ALREADY executed. Summarize the real facts/results clearly "
                "in 1-2 natural spoken sentences for the user. Never say 'hang tight' or promise to search again.]"
            ),
        })
    elif ephemeral_tail and ephemeral_tail[-1].get("role") == "user":
        reminder = (
            "\n\n[SYSTEM REMINDER: Reply directly to the user's newest message in 1-2 natural, engaging spoken sentences as their witty best friend. "
            "Plain spoken text only with natural contractions and pacing (no markdown, no emojis, no 'Yum:' prefix, no *actions*). "
            "If the user wants an action performed (e.g. research/search the web, play music/YouTube, open an app, set a timer/alarm, type text, sleep PC) "
            "and a matching tool is available, you MUST emit a tool_call immediately instead of talking or asking clarifying questions.]"
        )
        ephemeral_tail[-1]["content"] = str(ephemeral_tail[-1].get("content", "")) + reminder

    ephemeral_messages.extend(ephemeral_tail)

    active_tools = [] if tool_already_executed else select_tools_for_query(user_text, mode=tool_mode)
    corrective_retry_used = False

    for round_number in range(MAX_TOOL_ROUNDS):
        print()
        print(f"[LLM] Round {round_number + 1} (Model: {active_model})")

        ctx_size = 8192 if len(active_tools) > 8 else 4096
        defer_round1_tts = bool(active_tools) and round_number == 0 and not corrective_retry_used
        payload = {
            "model": active_model,
            "messages": ephemeral_messages,
            "stream": True,
            "think": enable_thinking,
            "keep_alive": OLLAMA_KEEP_ALIVE,
            "options": {
                "num_ctx": ctx_size,
            },
        }
        if active_tools:
            payload["tools"] = active_tools

        try:
            response = requests.post(
                OLLAMA_URL,
                json=payload,
                proxies={
                    "http": None,
                    "https": None,
                },
                timeout=120,
                stream=True,
            )
        except requests.RequestException as error:
            # Automatic fallback to Brain model if Fast model fails to connect
            if active_model != OLLAMA_BRAIN_MODEL:
                print(f"[ROUTER] Fast model error ({error}), falling back to Big Brain: {OLLAMA_BRAIN_MODEL}")
                active_model = OLLAMA_BRAIN_MODEL
                payload["model"] = active_model
                payload["options"] = {"num_ctx": ctx_size}
                response = requests.post(
                    OLLAMA_URL,
                    json=payload,
                    proxies={"http": None, "https": None},
                    timeout=120,
                    stream=True,
                )
            else:
                raise RuntimeError(
                    f"I can't reach Ollama right now: {error}"
                ) from error

        if response.status_code != 200:
            if active_model != OLLAMA_BRAIN_MODEL:
                print(f"[ROUTER] Fast model status {response.status_code}, falling back to Big Brain: {OLLAMA_BRAIN_MODEL}")
                active_model = OLLAMA_BRAIN_MODEL
                payload["model"] = active_model
                payload["options"] = {"num_ctx": ctx_size}
                response = requests.post(
                    OLLAMA_URL,
                    json=payload,
                    proxies={"http": None, "https": None},
                    timeout=120,
                    stream=True,
                )
            if response.status_code != 200:
                print("\nDEBUG - Ollama response:")
                print(response.status_code)
                print(response.text)
                try:
                    response.raise_for_status()
                except requests.RequestException as error:
                    raise RuntimeError(f"Ollama returned an error: {error}") from error

        # Stream reading
        accumulated_content = ""
        sentence_buffer = ""
        tool_calls: List[Dict[str, Any]] = []
        is_thinking = False
        printed_header = False
        aborted = False

        for line in response.iter_lines():
            if abort_check and abort_check():
                aborted = True
                response.close()
                break
            if not line:
                continue
            try:
                data = json.loads(line)
            except json.JSONDecodeError:
                continue

            msg = data.get("message", {})

            # Filter out internal reasoning/thinking tokens
            if msg.get("thinking"):
                if not is_thinking:
                    is_thinking = True
                    print("[Thinking...]", end="", flush=True)
                continue

            if is_thinking and not msg.get("thinking"):
                is_thinking = False
                print()  # newline after thinking

            # Tool calls check
            chunk_tool_calls = msg.get("tool_calls")
            if chunk_tool_calls:
                tool_calls.extend(chunk_tool_calls)

            # Content chunk
            content_chunk = msg.get("content", "")
            if content_chunk:
                if not printed_header:
                    print("Yum: ", end="", flush=True)
                    printed_header = True
                print(content_chunk, end="", flush=True)
                accumulated_content += content_chunk
                sentence_buffer += content_chunk

                # Stop immediately if a model tries to hallucinate a fake user reply or script
                hallucination_match = re.search(r'(?i)(?:\n|^)\s*(?:User|Human|Yum):', accumulated_content)
                if hallucination_match:
                    cutoff_index = hallucination_match.start()
                    accumulated_content = accumulated_content[:cutoff_index]
                    # Attempt to safely truncate sentence buffer if it contains the hallucination
                    buf_match = re.search(r'(?i)(?:\n|^)\s*(?:User|Human|Yum):', sentence_buffer)
                    if buf_match:
                        sentence_buffer = sentence_buffer[:buf_match.start()]
                    break

                # Check if buffer has complete sentence delimiters (not preceded by list digits)
                if on_sentence and not defer_round1_tts:
                    match = re.search(r'^(.*?(?<!\b\d)[.!?]+(?:\s+|\n+))(.*)$', sentence_buffer, flags=re.DOTALL)
                    while match:
                        completed_sentence = match.group(1).strip()
                        sentence_buffer = match.group(2)
                        cleaned_s = re.sub(r'^(?:Yum|Assistant|AI):\s*', '', completed_sentence, flags=re.IGNORECASE).strip()
                        if cleaned_s and not re.match(r'^\d+[\.\)]?$', cleaned_s) and len(cleaned_s) > 2:
                            on_sentence(cleaned_s)
                        elif cleaned_s:
                            # Re-attach isolated number or bullet prefix
                            sentence_buffer = cleaned_s + " " + sentence_buffer
                            break
                        match = re.search(r'^(.*?(?<!\b\d)[.!?]+(?:\s+|\n+))(.*)$', sentence_buffer, flags=re.DOTALL)

        if printed_header:
            print()  # newline after full streaming content

        # Do not flush or append partial aborted streams to history
        if aborted or (abort_check and abort_check()):
            return ""

        # Flush any remaining sentence in buffer when streaming immediately
        if on_sentence and not defer_round1_tts and sentence_buffer.strip():
            cleaned_remaining = re.sub(r'^(?:Yum|Assistant|AI):\s*', '', sentence_buffer.strip(), flags=re.IGNORECASE)
            if cleaned_remaining:
                on_sentence(cleaned_remaining)

        # Clean accumulated content
        clean_final = re.sub(r'^(?:Yum|Assistant|AI):\s*', '', accumulated_content.strip(), flags=re.IGNORECASE)

        # If no tool calls occurred, check for unacted Round-1 promise or return final text
        if not tool_calls:
            if (
                defer_round1_tts
                and clean_final
                and not (abort_check and abort_check())
                and _ACTION_PROMISE_RE.search(clean_final)
            ):
                corrective_retry_used = True
                print("[LLM] Detected promised action without tool_call; running silent corrective retry.")
                ephemeral_messages.append({
                    "role": "system",
                    "content": (
                        "[SYSTEM CORRECTION: You promised an action in text instead of calling a tool. "
                        "Emit the matching tool_call JSON right now, with no conversational filler.]"
                    ),
                })
                continue

            if defer_round1_tts and on_sentence and clean_final:
                for sentence in _split_into_sentences(clean_final):
                    if abort_check and abort_check():
                        return ""
                    on_sentence(sentence)

            if abort_check and abort_check():
                return ""

            final_message = {
                "role": "assistant",
                "content": clean_final,
            }
            history.append(final_message)
            return clean_final

        # Tool calls present: record assistant tool-call message
        assistant_tool_msg = {
            "role": "assistant",
            "content": accumulated_content,
            "tool_calls": tool_calls,
        }
        history.append(assistant_tool_msg)
        ephemeral_messages.append(assistant_tool_msg)

        for call in tool_calls:
            print()
            print("========== DEBUG TOOL CALL ==========")
            print(
                json.dumps(
                    call,
                    indent=2,
                    ensure_ascii=False,
                )
            )
            print("======================================")

            function = call.get("function") or {}
            tool_name = function.get("name")
            arguments = function.get("arguments") or {}

            # Parse stringified arguments if returned by model
            if isinstance(arguments, str):
                try:
                    arguments = json.loads(arguments)
                except json.JSONDecodeError:
                    arguments = {}

            print()
            print(f"[TOOL CALL] {tool_name}")
            print(f"[ARGUMENTS] {arguments}")

            handler = TOOL_HANDLERS.get(tool_name)

            if handler is None:
                supported_tools = ", ".join(sorted(TOOL_HANDLERS.keys()))
                result = json.dumps({
                    "success": False,
                    "error": "Unsupported browser action" if "browser" in tool_name or tool_name not in TOOL_HANDLERS else "Unknown tool",
                    "action": tool_name,
                    "message": f"This action is not available. Supported tools are: {supported_tools}"
                })
            else:
                try:
                    print(f"[EXECUTING] {tool_name}")
                    result = handler(**arguments)
                    print(f"[TOOL RESULT] {result}")
                except (
                    TypeError,
                    KeyError,
                    ValueError,
                ) as error:
                    result = json.dumps({
                        "success": False,
                        "error": "Invalid arguments",
                        "action": tool_name,
                        "message": str(error)
                    })
                except Exception as error:
                    result = json.dumps({
                        "success": False,
                        "error": "Tool execution failed",
                        "action": tool_name,
                        "message": str(error)
                    })

            # Truncate large tool results for BOTH history and ephemeral_messages so Ollama's 4096 ctx does not overflow
            history_result = truncate_tool_content(result, MAX_TOOL_RESULT_CHARS)

            history.append({
                "role": "tool",
                "content": history_result,
            })
            ephemeral_messages.append({
                "role": "tool",
                "content": history_result,
            })
            audit_tool_event(tool_name, arguments, result)

            # Track consecutive failures
            res_str = str(result).strip().lower()
            is_failure = False
            if '{"success": false' in str(result) or '{"success":false' in str(result):
                is_failure = True
            elif res_str.startswith(("error:", "execution error", "tool execution failed", "failed:")):
                is_failure = True

            if is_failure:
                consecutive_failures += 1
                if consecutive_failures >= 3:
                    msg = "I encountered too many errors trying to execute that action. Let's try something else."
                    if on_sentence:
                        on_sentence(msg)
                    return msg
            else:
                consecutive_failures = 0

    raise RuntimeError(
        "Yum reached the tool-call limit without producing an answer."
    )
