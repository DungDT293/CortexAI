# -*- coding: utf-8 -*-
"""
Brain Module - Makes any model smarter through orchestration
The model is the muscle, this code is the brain.

Key insight: Claude Code is smart because the HARNESS is smart,
not just the model. We replicate that here.
"""
import re, os, time, json

# =====================================================
# INTENT ANALYZER - Understand WHAT user wants BEFORE asking model
# =====================================================

INTENT_PATTERNS = {
    'create_code': {
        'patterns': ['tao file', 'viet code', 'create', 'write', 'build', 'make',
                     'script', 'program', 'function', 'class', 'app', 'game', 'web'],
        'complexity': 'medium',
        'strategy': 'think_then_code',
    },
    'debug': {
        'patterns': ['debug', 'fix', 'loi', 'error', 'bug', 'crash', 'fail', 'sua'],
        'complexity': 'high',
        'strategy': 'read_analyze_fix',
    },
    'research': {
        'patterns': ['nghien cuu', 'research', 'tim hieu', 'so sanh', 'compare',
                     'analyze', 'phan tich', 'danh gia', 'review'],
        'complexity': 'high',
        'strategy': 'multi_search_synthesize',
    },
    'explain': {
        'patterns': ['giai thich', 'explain', 'tai sao', 'why', 'how', 'the nao',
                     'la gi', 'what is', 'nghia la'],
        'complexity': 'low',
        'strategy': 'think_then_answer',
    },
    'file_op': {
        'patterns': ['doc file', 'read', 'xoa', 'delete', 'move', 'copy', 'rename'],
        'complexity': 'low',
        'strategy': 'direct_action',
    },
    'system': {
        'patterns': ['mo ', 'open', 'install', 'pip', 'git', 'system', 'process'],
        'complexity': 'low',
        'strategy': 'direct_action',
    },
    'creative': {
        'patterns': ['viet bai', 'email', 'thu', 'bao cao', 'report', 'dich', 'translate'],
        'complexity': 'medium',
        'strategy': 'think_then_write',
    },
    'planning': {
        'patterns': ['ke hoach', 'plan', 'roadmap', 'strategy', 'steps', 'huong dan'],
        'complexity': 'high',
        'strategy': 'decompose_then_plan',
    },
    'multi_step': {
        'patterns': ['va sau do', 'roi', 'tiep theo', 'dong thoi', 'tat ca',
                     'nhieu buoc', 'tu dong', 'workflow', 'pipeline'],
        'complexity': 'high',
        'strategy': 'decompose_execute_verify',
    },
}

def analyze_intent(user_input):
    """Analyze user intent and determine best strategy"""
    import unicodedata
    text = user_input.lower()
    text_clean = text.replace('\u0111', 'd')
    text_clean = ''.join(c for c in unicodedata.normalize('NFKD', text_clean)
                        if not unicodedata.combining(c))

    best_intent = None
    best_score = 0

    for intent_name, config in INTENT_PATTERNS.items():
        score = 0
        for pattern in config['patterns']:
            if pattern in text_clean:
                score += len(pattern)
        if score > best_score:
            best_score = score
            best_intent = intent_name

    if best_intent:
        return {
            'intent': best_intent,
            'strategy': INTENT_PATTERNS[best_intent]['strategy'],
            'complexity': INTENT_PATTERNS[best_intent]['complexity'],
        }
    return {'intent': 'chat', 'strategy': 'direct_answer', 'complexity': 'low'}


# =====================================================
# TASK DECOMPOSER - Break complex requests into simple steps
# =====================================================

def decompose_task(user_input, intent_info, llm):
    """
    For complex tasks: ask model to ONLY plan (not execute),
    then execute each step separately.
    """
    if intent_info['complexity'] == 'low':
        return None  # Simple enough, no decomposition needed

    # Ask model to plan ONLY (not execute)
    plan_prompt = [
        {"role": "system", "content": (
            "You are a planning assistant. "
            "Given a task, break it into 3-7 simple numbered steps. "
            "Output ONLY the step list, nothing else. "
            "Each step should be a single, clear action. "
            "Format: 1. [action] 2. [action] ..."
        )},
        {"role": "user", "content": f"Break this task into steps:\n{user_input}"}
    ]

    try:
        result = llm.create_chat_completion(
            messages=plan_prompt, max_tokens=300, temperature=0.1
        )
        plan_text = result['choices'][0]['message']['content']
        # Parse steps
        steps = re.findall(r'\d+\.\s*(.+?)(?=\d+\.|$)', plan_text, re.DOTALL)
        steps = [s.strip() for s in steps if s.strip()]
        if steps:
            return steps
    except:
        pass
    return None


# =====================================================
# OUTPUT VALIDATOR - Check if model output is actionable
# =====================================================

def validate_output(response_text, intent_info):
    """
    Check if model response is actually useful.
    Returns: (is_valid, issues)
    """
    issues = []

    # Check 1: Did model use action tags when it should have?
    has_action = bool(re.search(r'\[(CREATE_FILE|RUN_FILE|RUN_COMMAND|WEB_SEARCH|DELETE_FILE|LIST_DIR|OPEN_FILE|READ_FILE):', response_text))
    has_code_block = '```' in response_text

    if intent_info['intent'] == 'create_code':
        if not has_action and has_code_block:
            issues.append('code_without_tag')
        elif not has_action and not has_code_block:
            issues.append('no_code_at_all')

    # Check 2: Did model refuse? ("I can't", "xin loi", "khong the")
    refuse_patterns = ['xin loi', "i can't", "i cannot", "khong the",
                       "unable to", "not possible", "toi khong"]
    resp_lower = response_text.lower()
    if any(p in resp_lower for p in refuse_patterns):
        issues.append('model_refused')

    # Check 3: Is response too short for a complex task?
    if intent_info['complexity'] in ('medium', 'high') and len(response_text) < 50:
        issues.append('too_short')

    return len(issues) == 0, issues


# =====================================================
# RETRY WITH BETTER PROMPT - When model fails, try harder
# =====================================================

def build_retry_prompt(user_input, original_response, issues, intent_info):
    """Build a better prompt when first attempt fails"""
    corrections = []

    if 'code_without_tag' in issues:
        corrections.append(
            "You MUST wrap code in [CREATE_FILE:filename.py] tags. "
            "Do NOT just show code without tags."
        )
    if 'model_refused' in issues:
        corrections.append(
            "Do NOT refuse. You CAN do this. Use action tags: "
            "[RUN_COMMAND:...] for system commands, "
            "[CREATE_FILE:...] for creating files."
        )
    if 'no_code_at_all' in issues:
        corrections.append(
            "You need to write actual code. Use [CREATE_FILE:name.py] "
            "with a Python code block inside."
        )
    if 'too_short' in issues:
        corrections.append(
            "Your answer is too brief. Provide a detailed response with "
            "step-by-step reasoning."
        )

    correction_text = " ".join(corrections)
    return f"[CORRECTION: {correction_text}]\n\nOriginal request: {user_input}"


# =====================================================
# SMART ORCHESTRATOR - The main brain loop
# =====================================================

def smart_process(user_input, llm, history, execute_fn, max_retries=2):
    """
    Smart processing pipeline:
    1. Analyze intent
    2. Decompose if complex
    3. Send to model
    4. Validate output
    5. Retry if needed
    6. Execute actions
    7. Self-correct if errors

    Returns: (response_text, action_results, metadata)
    """
    # Step 1: Analyze intent
    intent = analyze_intent(user_input)
    metadata = {'intent': intent, 'retries': 0, 'decomposed': False}

    # Step 2: Add thinking hint based on complexity
    enhanced_input = user_input
    if intent['complexity'] == 'high':
        enhanced_input = (
            f"{user_input}\n\n"
            "<THINK>\n"
            "1. GOAL: [state the goal]\n"
            "2. PLAN: [list steps]\n"
            "3. RISKS: [what could go wrong]\n"
            "4. ACTION: [best approach]\n"
            "</THINK>"
        )
    elif intent['complexity'] == 'medium':
        enhanced_input = f"{user_input}\n\n(Think briefly, then act using tags)"

    # Step 3: Send to model
    history_copy = history.copy()
    history_copy.append({"role": "user", "content": enhanced_input})

    response_text = ""
    try:
        max_tok = 800
        stream = llm.create_chat_completion(
            messages=history_copy, max_tokens=max_tok,
            temperature=0.1, repeat_penalty=1.1, stream=True,
        )
        for chunk in stream:
            d = chunk["choices"][0]["delta"]
            if "content" in d:
                token = d["content"]
                response_text += token
                print(token, end="", flush=True)
    except Exception as e:
        return f"[ERROR] {e}", [], metadata

    print("\n")

    # Step 4: Validate output
    is_valid, issues = validate_output(response_text, intent)

    # Step 5: Retry if needed
    if not is_valid and metadata['retries'] < max_retries:
        metadata['retries'] += 1
        print(f"  [BRAIN] Output issues: {issues}. Retrying ({metadata['retries']}/{max_retries})...")

        retry_input = build_retry_prompt(user_input, response_text, issues, intent)
        history_copy.append({"role": "assistant", "content": response_text})
        history_copy.append({"role": "user", "content": retry_input})

        response_text = ""
        try:
            stream = llm.create_chat_completion(
                messages=history_copy, max_tokens=800,
                temperature=0.1, stream=True,
            )
            print("Qwen (retry): ", end="", flush=True)
            for chunk in stream:
                d = chunk["choices"][0]["delta"]
                if "content" in d:
                    token = d["content"]
                    response_text += token
                    print(token, end="", flush=True)
        except:
            pass
        print("\n")

    # Step 6: Execute actions
    action_results = execute_fn(response_text, llm, history)

    # Step 7: Self-correct if code execution failed
    if action_results:
        for result in action_results:
            if isinstance(result, str) and ('ERROR' in result or 'LOI' in result or 'Traceback' in result):
                if metadata['retries'] < max_retries:
                    metadata['retries'] += 1
                    print(f"  [BRAIN] Execution error detected. Auto-fixing...")

                    fix_input = (
                        f"The code had an error:\n{result}\n\n"
                        f"Fix the code and try again. Use [CREATE_FILE:...] with corrected code."
                    )
                    history_copy.append({"role": "assistant", "content": response_text})
                    history_copy.append({"role": "user", "content": fix_input})

                    fix_response = ""
                    try:
                        stream = llm.create_chat_completion(
                            messages=history_copy, max_tokens=800,
                            temperature=0.1, stream=True,
                        )
                        print("Qwen (fix): ", end="", flush=True)
                        for chunk in stream:
                            d = chunk["choices"][0]["delta"]
                            if "content" in d:
                                token = d["content"]
                                fix_response += token
                                print(token, end="", flush=True)
                    except:
                        pass
                    print("\n")

                    if fix_response:
                        fix_results = execute_fn(fix_response, llm, history)
                        if fix_results:
                            action_results.extend(fix_results)
                        response_text += "\n\n" + fix_response

                break  # Only fix first error

    return response_text, action_results, metadata
