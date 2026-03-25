# -*- coding: utf-8 -*-
"""
DeerFlow-inspired Engine: Skills, Middleware, Context Summarization
Optimized for local 7B-32B models with limited context
"""
import os, re, json, time, yaml
from datetime import datetime

# =====================================================
# SKILL SYSTEM - Progressive loading (DeerFlow pattern)
# =====================================================

SKILLS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'skills')

def load_skill(skill_name):
    """Load a single skill from .md file"""
    path = os.path.join(SKILLS_DIR, f'{skill_name}.md')
    if not os.path.exists(path):
        return None
    with open(path, 'r', encoding='utf-8') as f:
        content = f.read()
    # Parse YAML frontmatter
    m = re.match(r'^---\n(.*?)\n---\n(.*)', content, re.DOTALL)
    if m:
        try:
            meta = yaml.safe_load(m.group(1))
        except:
            meta = {}
        body = m.group(2).strip()
    else:
        meta = {}
        body = content.strip()
    return {'name': meta.get('name', skill_name), 'trigger': meta.get('trigger', ''),
            'tools': meta.get('tools', ''), 'prompt': body, 'meta': meta}

def load_all_skills():
    """Load all skill metadata (not full prompts) for matching"""
    skills = {}
    if not os.path.exists(SKILLS_DIR):
        return skills
    for f in os.listdir(SKILLS_DIR):
        if f.endswith('.md'):
            name = f[:-3]
            skill = load_skill(name)
            if skill:
                skills[name] = skill
    return skills

def match_skill(user_input, all_skills):
    """Find the best matching skill for user input"""
    import unicodedata
    text = user_input.lower()
    # Remove Vietnamese accents
    text = text.replace('\u0111', 'd').replace('\u0110', 'D')
    nfkd = unicodedata.normalize('NFKD', text)
    text_clean = ''.join(c for c in nfkd if not unicodedata.combining(c))

    best_skill = None
    best_score = 0

    for name, skill in all_skills.items():
        triggers = skill.get('trigger', '').split('|')
        score = 0
        for trigger in triggers:
            trigger = trigger.strip().lower()
            if trigger and trigger in text_clean:
                # Longer trigger = more specific = higher score
                score = max(score, len(trigger))
        if score > best_score:
            best_score = score
            best_skill = skill

    return best_skill if best_score > 0 else None


# =====================================================
# CONTEXT SUMMARIZATION - Keep conversations infinite
# =====================================================

def count_tokens_approx(text):
    """Approximate token count (1 token ~ 4 chars for English, ~2 for CJK/Vietnamese)"""
    # Simple heuristic: split by spaces + punctuation
    return len(text) // 3

def summarize_messages(messages, llm=None, keep_last=4):
    """
    Compress old messages while keeping recent ones intact.
    Uses LLM if available, else simple truncation.
    """
    if len(messages) <= keep_last + 1:  # +1 for system prompt
        return messages  # Nothing to summarize

    system = messages[0] if messages[0]['role'] == 'system' else None
    recent = messages[-keep_last:]
    old = messages[1:-keep_last] if system else messages[:-keep_last]

    if not old:
        return messages

    # Build summary of old messages
    old_text = ""
    for msg in old:
        role = msg['role']
        content = msg['content'][:300]  # Truncate long messages
        old_text += f"{role}: {content}\n"

    if llm:
        # Use LLM to summarize (expensive but better)
        try:
            summary_prompt = [
                {"role": "system", "content": "Summarize this conversation in 3-5 bullet points. Focus on: decisions made, files created/edited, errors encountered, key information. Be concise."},
                {"role": "user", "content": old_text[:2000]}
            ]
            result = llm.create_chat_completion(messages=summary_prompt, max_tokens=200, temperature=0.1)
            summary = result['choices'][0]['message']['content']
        except:
            summary = _simple_summary(old)
    else:
        summary = _simple_summary(old)

    # Build new message list
    summary_msg = {"role": "system", "content": f"[Previous conversation summary]\n{summary}"}
    result = []
    if system:
        result.append(system)
    result.append(summary_msg)
    result.extend(recent)
    return result

def _simple_summary(messages):
    """Simple extraction without LLM"""
    points = []
    for msg in messages:
        content = msg.get('content', '')
        # Extract key actions
        if '[CREATE_FILE:' in content:
            files = re.findall(r'\[CREATE_FILE:([^\]]+)\]', content)
            points.append(f"Created files: {', '.join(files)}")
        if '[RUN_FILE:' in content:
            files = re.findall(r'\[RUN_FILE:([^\]]+)\]', content)
            points.append(f"Ran files: {', '.join(files)}")
        if 'error' in content.lower() or 'loi' in content.lower():
            points.append("Encountered errors")
        # Keep first 100 chars of user messages as context
        if msg['role'] == 'user':
            points.append(f"User asked: {content[:100]}")
    # Deduplicate and limit
    seen = set()
    unique = []
    for p in points:
        if p not in seen:
            seen.add(p)
            unique.append(f"- {p}")
    return '\n'.join(unique[:10])

def should_summarize(messages, max_tokens=3000):
    """Check if context needs summarization"""
    total = sum(count_tokens_approx(m.get('content', '')) for m in messages)
    return total > max_tokens or len(messages) > 15


# =====================================================
# MIDDLEWARE CHAIN - Composable processing (DeerFlow pattern)
# =====================================================

class Middleware:
    """Base middleware class"""
    def process_input(self, user_input, state):
        """Process before sending to LLM. Return modified (user_input, state)"""
        return user_input, state

    def process_output(self, response, state):
        """Process after LLM response. Return modified (response, state)"""
        return response, state


class SkillInjectionMiddleware(Middleware):
    """Load relevant skill into system prompt based on user input"""
    def __init__(self, skills_dict):
        self.skills = skills_dict
        self.current_skill = None

    def process_input(self, user_input, state):
        skill = match_skill(user_input, self.skills)
        if skill and skill != self.current_skill:
            self.current_skill = skill
            # Inject skill prompt into the message
            state['skill_prompt'] = skill['prompt']
            state['skill_name'] = skill['name']
        return user_input, state


class SummarizationMiddleware(Middleware):
    """Auto-summarize old context when approaching limits"""
    def __init__(self, max_tokens=3000, keep_last=4):
        self.max_tokens = max_tokens
        self.keep_last = keep_last

    def process_input(self, user_input, state):
        history = state.get('history', [])
        if should_summarize(history, self.max_tokens):
            llm = state.get('llm')
            state['history'] = summarize_messages(history, llm=None, keep_last=self.keep_last)
            state['summarized'] = True
        return user_input, state


class MemoryInjectionMiddleware(Middleware):
    """Inject relevant memory facts into context"""
    def __init__(self, memory_file, max_tokens=500):
        self.memory_file = memory_file
        self.max_tokens = max_tokens

    def process_input(self, user_input, state):
        if os.path.exists(self.memory_file):
            with open(self.memory_file, 'r', encoding='utf-8', errors='replace') as f:
                memory = f.read().strip()
            if memory:
                # Truncate to max_tokens
                if count_tokens_approx(memory) > self.max_tokens:
                    memory = memory[-(self.max_tokens * 3):]  # ~3 chars per token
                state['memory_context'] = memory
        return user_input, state


class AutoMemoryMiddleware(Middleware):
    """Auto-extract and save memory from conversations"""
    def __init__(self, memory_file):
        self.memory_file = memory_file
        self.triggers = ['luon luon', 'tu nay', 'nho rang', 'always', 'never',
                         'prefer', 'style', 'convention', 'khong duoc', 'phai']

    def process_output(self, response, state):
        user_input = state.get('last_user_input', '')
        import unicodedata
        text = user_input.lower().replace('\u0111','d')
        text = ''.join(c for c in unicodedata.normalize('NFKD', text) if not unicodedata.combining(c))

        if any(t in text for t in self.triggers):
            timestamp = datetime.now().strftime('%Y-%m-%d %H:%M')
            entry = f"\n### [{timestamp}] User Preference\n{user_input}\n"
            with open(self.memory_file, 'a', encoding='utf-8') as f:
                if os.path.getsize(self.memory_file) == 0 if os.path.exists(self.memory_file) else True:
                    f.write("# MEMORY - Qwen Agent\n\n")
                f.write(entry)
        return response, state


class MiddlewareChain:
    """Execute middlewares in order"""
    def __init__(self, middlewares=None):
        self.middlewares = middlewares or []

    def add(self, middleware):
        self.middlewares.append(middleware)
        return self

    def process_input(self, user_input, state):
        for mw in self.middlewares:
            user_input, state = mw.process_input(user_input, state)
        return user_input, state

    def process_output(self, response, state):
        for mw in reversed(self.middlewares):
            response, state = mw.process_output(response, state)
        return response, state
