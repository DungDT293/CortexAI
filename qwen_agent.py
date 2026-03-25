# -*- coding: utf-8 -*-
"""
Qwen2.5-Coder AGENT v6.0 - MULTI-MODEL
GTX 1660 SUPER + 32GB RAM | Personal Assistant
Skills: RAG | Web Search | Tools | DB | Memory | Agentic Loop | Scheduler | Browser
"""
import sys, io, os, re, subprocess, shutil, json, time
import math, sqlite3, traceback, unicodedata
from datetime import datetime

# Import assistant tools
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    from assistant_tools import (
        youtube_random_video, youtube_search_and_report,
        read_news, google_trends, browse_and_read, morning_report,
        browse_news_live, browse_youtube_live, browse_google_trends_live,
        schedule_task, cancel_task, list_scheduled, start_scheduler, stop_scheduler,
    )
    ASSISTANT_TOOLS = True
except Exception as e:
    ASSISTANT_TOOLS = False
    print(f"  [WARNING] assistant_tools failed: {e}")

# Import DeerFlow-inspired engine
try:
    from engine import (
        load_all_skills, match_skill,
        should_summarize, summarize_messages,
        MiddlewareChain, SkillInjectionMiddleware,
        SummarizationMiddleware, MemoryInjectionMiddleware, AutoMemoryMiddleware,
    )
    ENGINE_AVAILABLE = True
except Exception as e:
    ENGINE_AVAILABLE = False
    print(f"  [WARNING] engine failed: {e}")

# Import Brain module
try:
    from brain import smart_process, analyze_intent
    BRAIN_AVAILABLE = True
except Exception as e:
    BRAIN_AVAILABLE = False
    print(f"  [WARNING] brain failed: {e}")
    ENGINE_AVAILABLE = False

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8')

# === CUDA DLL FIX ===
_nvidia_base = os.path.join(os.path.dirname(sys.executable), 'Lib', 'site-packages', 'nvidia')
for _subdir in ('cuda_runtime/bin', 'cublas/bin'):
    _p = os.path.join(_nvidia_base, _subdir.replace('/', os.sep))
    if os.path.isdir(_p):
        os.add_dll_directory(_p)

# === CONFIG ===
MODELS_DIR  = r"C:\Users\PC Gaming\qwen-coder\models"
WORK_DIR    = r"C:\Users\PC Gaming\qwen-coder\workspace"
AGENT_DIR   = r"C:\Users\PC Gaming\qwen-coder"
DB_PATH     = os.path.join(WORK_DIR, "agent_memory.db")
RAG_DIR     = os.path.join(WORK_DIR, "rag_docs")
MEMORY_FILE = os.path.join(AGENT_DIR, "MEMORY.md")
CLAUDE_FILE = os.path.join(AGENT_DIR, "CLAUDE.md")
os.makedirs(WORK_DIR, exist_ok=True)
os.makedirs(RAG_DIR, exist_ok=True)

# Model configs: safe GPU layers for GTX 1660 SUPER 6GB + 32GB RAM
MODEL_CONFIGS = {
    '7b': {
        'file': 'qwen2.5-coder-7b-instruct-q4_k_m.gguf',
        'gpu_layers': 99, 'n_ctx': 4096, 'n_threads': 6,
        'desc': '7B Coder (fast, full GPU, ~33 tok/s)',
    },
    '14b': {
        'file': 'qwen2.5-coder-14b-instruct-q4_k_m.gguf',
        'gpu_layers': 22, 'n_ctx': 4096, 'n_threads': 6,
        'desc': '14B Coder (smart, GPU+RAM hybrid, ~15 tok/s)',
    },
    '14b-chat': {
        'file': 'Qwen2.5-14B-Instruct-Q4_K_M.gguf',
        'gpu_layers': 22, 'n_ctx': 4096, 'n_threads': 6,
        'desc': '14B Chat (noi chuyen tot, hieu context, ~15 tok/s)',
    },
    '32b': {
        'file': 'qwen2.5-coder-32b-instruct-q4_k_m.gguf',
        'gpu_layers': 12, 'n_ctx': 2048, 'n_threads': 8,
        'desc': '32B Coder (smartest, mostly RAM, ~3-5 tok/s)',
    },
}

# === LAZY IMPORTS ===
_embedder = None
_faiss_index = None
_rag_chunks = []

def get_embedder():
    global _embedder
    if _embedder is None:
        print("  [RAG] Loading embedding model...")
        from sentence_transformers import SentenceTransformer
        _embedder = SentenceTransformer('all-MiniLM-L6-v2')
        print("  [RAG] OK!")
    return _embedder

# =====================================================
# UNICODE / VIETNAMESE FIX
# =====================================================

def remove_accents(text):
    """Remove Vietnamese diacritics: doc bao -> doc bao, etc."""
    text = text.replace('\u0111', 'd').replace('\u0110', 'D')
    nfkd = unicodedata.normalize('NFKD', text)
    return ''.join(c for c in nfkd if not unicodedata.combining(c))

# =====================================================
# MEMORY.md - Persistent memory across sessions
# =====================================================

def load_memory():
    """Read MEMORY.md to inject into system prompt"""
    if os.path.exists(MEMORY_FILE):
        with open(MEMORY_FILE, 'r', encoding='utf-8', errors='replace') as f:
            return f.read().strip()
    return ""

def save_memory_entry(category, content):
    """Add an entry to MEMORY.md"""
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    entry = f"\n### [{timestamp}] {category}\n{content}\n"
    with open(MEMORY_FILE, 'a', encoding='utf-8') as f:
        if os.path.getsize(MEMORY_FILE) == 0 if os.path.exists(MEMORY_FILE) else True:
            f.write("# MEMORY - Qwen Agent\n")
            f.write("# Auto-saved lessons, preferences, architecture\n\n")
        f.write(entry)
    return f"[MEMORY] Saved: {category}"

def auto_extract_memory(user_input, response_text, llm):
    """Auto-extract lessons from conversation"""
    triggers = [
        'luon luon', 'tu nay', 'nho rang', 'quy tac', 'always', 'never',
        'dung bao gio', 'uu tien', 'prefer', 'style', 'convention',
        'khong duoc', 'phai', 'su dung', 'thu vien',
    ]
    low = remove_accents(user_input.lower())
    if any(t in low for t in triggers):
        save_memory_entry("User Preference", user_input)
        return True
    if 'tao file' in low or 'project' in low or 'kien truc' in low:
        save_memory_entry("Architecture", f"User request: {user_input[:200]}")
        return True
    return False

# =====================================================
# CLAUDE.md - User-defined rules
# =====================================================

def load_claude_md():
    """Read CLAUDE.md to inject into system prompt"""
    if os.path.exists(CLAUDE_FILE):
        with open(CLAUDE_FILE, 'r', encoding='utf-8', errors='replace') as f:
            return f.read().strip()
    return ""

def create_default_claude_md():
    """Create default CLAUDE.md if not exists"""
    if os.path.exists(CLAUDE_FILE):
        return
    default = """# CLAUDE.md - Rules for Qwen Agent
# Edit this file to adjust Agent behavior

## Language
- Reply Vietnamese when user writes Vietnamese
- Code comments in English

## Code Style
- Python: f-strings, type hints when needed
- Indent: 4 spaces
- Naming: snake_case for Python, camelCase for JS

## Preferred Libraries
- HTTP: requests
- JSON: json (built-in)
- Database: sqlite3

## Safety Rules
- NEVER create/edit/delete files outside workspace
- NEVER run dangerous commands (rm -rf, format, shutdown...)
- Always backup before editing important files

## Build & Test
- Always run file after creating to verify
- If error, auto debug (max 3 times)
"""
    with open(CLAUDE_FILE, 'w', encoding='utf-8') as f:
        f.write(default)

# =====================================================
# AGENTIC LOOP - Self-planning & multi-step execution
# =====================================================

def agentic_loop(task, llm, history, max_steps=5):
    """
    Autonomous loop: Gather -> Act -> Verify
    Model decides what to do, does it, checks result, repeats
    """
    print(f"\n  [AGENT] Starting complex task ({max_steps} max steps)")
    print(f"  [AGENT] Task: {task[:100]}...")
    print()

    loop_history = history.copy()
    loop_prompt = (
        f"Task: {task}\n\n"
        "You are in AGENTIC MODE. Break the task into steps and execute them one at a time.\n"
        "After each step, evaluate the result. If successful, move to the next step.\n"
        "If failed, try to fix. Output [AGENT_DONE] when the full task is complete.\n"
        "Output [AGENT_FAIL:reason] if you cannot complete.\n"
        "Start with step 1 now."
    )
    loop_history.append({"role": "user", "content": loop_prompt})

    all_results = []

    for step in range(1, max_steps + 1):
        print(f"  +-- Step {step}/{max_steps} -------------------------")
        print(f"  | Qwen: ", end="", flush=True)

        response = ""
        try:
            stream = llm.create_chat_completion(
                messages=loop_history,
                max_tokens=600,
                temperature=0.1,
                repeat_penalty=1.1,
                stream=True,
            )
            for chunk in stream:
                d = chunk["choices"][0]["delta"]
                if "content" in d:
                    t = d["content"]
                    if '\n' in t:
                        t_display = t.replace('\n', '\n  | ')
                    else:
                        t_display = t
                    print(t_display, end="", flush=True)
                    response += t
        except Exception as e:
            print(f"\n  | [ERROR] {e}")
            break

        print()

        # Execute actions
        action_results = execute_actions(response, llm, loop_history)
        if action_results:
            for r in action_results:
                for line in r.split('\n'):
                    print(f"  | {line}")
                all_results.append(r)

        print(f"  +--------------------------------------------")

        # Check if done
        if "[AGENT_DONE]" in response:
            print(f"\n  [AGENT] Complete! ({step} steps)")
            break
        if "[AGENT_FAIL" in response:
            print(f"\n  [AGENT] Cannot complete.")
            break

        # Add action results to history so model knows
        feedback = response
        if action_results:
            feedback += "\n\n[Action Results]:\n" + "\n".join(action_results)
        loop_history.append({"role": "assistant", "content": feedback})
        loop_history.append({"role": "user", "content":
            f"Step {step} done. Review the results above. "
            f"If task complete, output [AGENT_DONE]. Otherwise continue with next step."
        })

        # Keep history compact
        if len(loop_history) > 20:
            loop_history = [loop_history[0]] + loop_history[-18:]

    return all_results

# =====================================================
# SKILL 1: CALCULATOR + MATH
# =====================================================

def tool_calculate(expression):
    safe_globals = {
        "__builtins__": {},
        "abs": abs, "round": round, "min": min, "max": max,
        "sum": sum, "pow": pow, "int": int, "float": float,
        "sqrt": math.sqrt, "log": math.log, "log2": math.log2,
        "log10": math.log10, "sin": math.sin, "cos": math.cos,
        "tan": math.tan, "pi": math.pi, "e": math.e,
        "ceil": math.ceil, "floor": math.floor,
    }
    try:
        result = eval(expression, safe_globals)
        return f"[CALC] {expression}\n[RESULT] {result}"
    except Exception as ex:
        return f"[CALC ERROR] {ex}"

# =====================================================
# SKILL 2: WEB SEARCH
# =====================================================

def tool_web_search(query, max_results=5):
    try:
        try:
            from ddgs import DDGS
        except ImportError:
            from duckduckgo_search import DDGS
        with DDGS() as ddgs:
            results = list(ddgs.text(query, max_results=max_results))
        if not results:
            return f"[SEARCH] '{query}'\n[RESULT] No results found."
        lines = [f"[SEARCH] '{query}' - {len(results)} results:\n"]
        for i, r in enumerate(results, 1):
            lines.append(f"  {i}. {r.get('title','')}")
            lines.append(f"     {r.get('href','')}")
            body = r.get('body','')[:200].replace('\n',' ')
            lines.append(f"     {body}...")
            lines.append("")
        return '\n'.join(lines)
    except Exception as e:
        return f"[SEARCH ERROR] {e}"

def tool_fetch_url(url):
    try:
        import requests
        from html.parser import HTMLParser
        class TextExtractor(HTMLParser):
            def __init__(self):
                super().__init__(); self.text = []; self._skip = False
            def handle_starttag(self, tag, attrs):
                if tag in ('script','style','nav','footer'): self._skip = True
            def handle_endtag(self, tag):
                if tag in ('script','style','nav','footer'): self._skip = False
            def handle_data(self, data):
                if not self._skip and data.strip(): self.text.append(data.strip())
        headers = {'User-Agent': 'Mozilla/5.0'}
        r = requests.get(url, headers=headers, timeout=10)
        r.encoding = r.apparent_encoding
        p = TextExtractor(); p.feed(r.text)
        text = ' '.join(p.text)[:3000]
        return f"[FETCH] {url}\n{text}"
    except Exception as e:
        return f"[FETCH ERROR] {e}"

# =====================================================
# SKILL 3: REST API
# =====================================================

def tool_call_api(method, url, headers=None, body=None):
    try:
        import requests
        kwargs = {"headers": headers or {}, "timeout": 15}
        if body:
            kwargs["json"] = body if isinstance(body, dict) else None
            if not isinstance(body, dict): kwargs["data"] = body
        resp = getattr(requests, method.lower())(url, **kwargs)
        try:
            content = json.dumps(resp.json(), ensure_ascii=False, indent=2)[:2000]
        except:
            content = resp.text[:2000]
        return f"[API] {method.upper()} {url}\n[STATUS] {resp.status_code}\n{content}"
    except Exception as e:
        return f"[API ERROR] {e}"

# =====================================================
# SKILL 4: DATABASE
# =====================================================

def tool_db_query(sql, db_path=None):
    path = db_path or DB_PATH
    try:
        conn = sqlite3.connect(path)
        cur = conn.cursor(); cur.execute(sql)
        if sql.strip().upper().startswith('SELECT'):
            rows = cur.fetchall()
            cols = [d[0] for d in cur.description] if cur.description else []
            conn.close()
            if not rows: return f"[DB] No results\nSQL: {sql}"
            header = " | ".join(f"{c:15}" for c in cols)
            lines = [f"[DB] {path}", header, "-"*len(header)]
            for row in rows[:50]:
                lines.append(" | ".join(f"{str(v):15}" for v in row))
            return '\n'.join(lines)
        else:
            conn.commit(); affected = cur.rowcount; conn.close()
            return f"[DB] {affected} rows | SQL: {sql}"
    except Exception as e:
        return f"[DB ERROR] {e}"

# =====================================================
# SKILL 5: RAG
# =====================================================

def rag_add_document(filepath_or_text, doc_name=None):
    global _faiss_index, _rag_chunks
    if os.path.exists(filepath_or_text):
        with open(filepath_or_text, 'r', encoding='utf-8', errors='replace') as f:
            text = f.read()
        name = doc_name or os.path.basename(filepath_or_text)
    else:
        text = filepath_or_text
        name = doc_name or f"doc_{len(_rag_chunks)}"
    chunk_size, overlap = 500, 50
    chunks = []
    for i in range(0, len(text), chunk_size - overlap):
        chunk = text[i:i+chunk_size]
        if chunk.strip():
            chunks.append({"text": chunk, "source": name, "pos": i})
    if not chunks: return f"[RAG] Empty document: {name}"
    embedder = get_embedder()
    import numpy as np
    embeddings = embedder.encode([c["text"] for c in chunks], show_progress_bar=False)
    try:
        import faiss
        dim = embeddings.shape[1]
        if _faiss_index is None: _faiss_index = faiss.IndexFlatL2(dim)
        _faiss_index.add(embeddings.astype('float32'))
        _rag_chunks.extend(chunks)
    except ImportError:
        return "[ERROR] faiss not installed"
    _save_rag_index()
    return f"[RAG] '{name}': {len(chunks)} chunks, total {len(_rag_chunks)}"

def rag_search(query, top_k=3):
    global _faiss_index, _rag_chunks
    _load_rag_index()
    if _faiss_index is None or not _rag_chunks:
        return "[RAG] No documents loaded."
    embedder = get_embedder()
    import numpy as np
    q = embedder.encode([query], show_progress_bar=False).astype('float32')
    D, I = _faiss_index.search(q, min(top_k, len(_rag_chunks)))
    results, seen = [], set()
    for dist, idx in zip(D[0], I[0]):
        if idx < 0 or idx >= len(_rag_chunks): continue
        c = _rag_chunks[idx]; key = c["text"][:50]
        if key in seen: continue
        seen.add(key)
        results.append(f"[{c['source']}]\n{c['text']}")
    return '\n\n---\n\n'.join(results) if results else "[RAG] No results found."

def _save_rag_index():
    try:
        import faiss
        if _faiss_index: faiss.write_index(_faiss_index, os.path.join(RAG_DIR, "index.faiss"))
        with open(os.path.join(RAG_DIR, "chunks.json"), 'w', encoding='utf-8') as f:
            json.dump(_rag_chunks, f, ensure_ascii=False)
    except: pass

def _load_rag_index():
    global _faiss_index, _rag_chunks
    if _faiss_index is not None: return
    try:
        import faiss
        ip, cp = os.path.join(RAG_DIR, "index.faiss"), os.path.join(RAG_DIR, "chunks.json")
        if os.path.exists(ip) and os.path.exists(cp):
            _faiss_index = faiss.read_index(ip)
            with open(cp, 'r', encoding='utf-8') as f: _rag_chunks = json.load(f)
    except: pass

# =====================================================
# FILE TOOLS
# =====================================================

FORBIDDEN_ROOTS = [
    os.environ.get('WINDIR', 'C:\\Windows'),
    'C:\\Program Files', 'C:\\Program Files (x86)',
    os.path.join(os.environ.get('USERPROFILE',''), 'AppData'),
]

def is_safe_path(path):
    try:
        real = os.path.realpath(os.path.abspath(path))
        if real.startswith(os.path.realpath(os.path.abspath(WORK_DIR))): return True
        for f in FORBIDDEN_ROOTS:
            if f and real.startswith(os.path.realpath(f)): return False
        return "readonly"
    except: return False

def resolve_path(filename):
    return filename if os.path.isabs(filename) else os.path.join(WORK_DIR, filename)

def tool_create_file(filename, content):
    path = resolve_path(filename)
    if is_safe_path(path) is not True: return "[SECURITY] Can only create files in workspace!"
    d = os.path.dirname(path)
    if d and d != path: os.makedirs(d, exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f: f.write(content)
    return f"[CREATE FILE] {path}\n[OK] {content.count(chr(10))+1} lines"

def tool_read_file(filename):
    path = resolve_path(filename)
    if not os.path.exists(path):
        for root, dirs, files in os.walk(WORK_DIR):
            for fn in files:
                if filename.lower() in fn.lower():
                    path = os.path.join(root, fn); break
    if not os.path.exists(path): return f"[ERROR] Not found: {filename}"
    with open(path, 'r', encoding='utf-8', errors='replace') as f: content = f.read()
    lines = content.split('\n')
    numbered = '\n'.join(f"{i+1:4d} | {l}" for i, l in enumerate(lines))
    return f"[READ FILE] {path}\n{numbered}"

def tool_run_code(filename, input_data=None):
    path = resolve_path(filename)
    if not os.path.exists(path): return f"[ERROR] Not found: {filename}"
    ext = os.path.splitext(filename)[1].lower()
    runners = {'.py': [sys.executable], '.js': ['node']}
    runner = runners.get(ext)
    if not runner: return f"[ERROR] Unsupported: {ext}"
    try:
        result = subprocess.run(runner + [path], capture_output=True, text=True,
            timeout=30, cwd=WORK_DIR, encoding='utf-8', errors='replace', input=input_data)
        msg = f"[RUN] {path}\n"
        if result.stdout.strip(): msg += f"[OUTPUT]\n{result.stdout.strip()}\n"
        if result.stderr.strip(): msg += f"[STDERR]\n{result.stderr.strip()}\n"
        msg += f"[EXIT] {result.returncode} {'OK' if result.returncode == 0 else 'ERROR'}"
        return msg
    except subprocess.TimeoutExpired: return "[ERROR] Timeout 30s"
    except FileNotFoundError: return f"[ERROR] No runner for {ext}"

def tool_run_command(cmd):
    BLOCKED = ['rm -rf /', 'del /f /s /q c:\\', 'format c:', 'rd /s /q c:\\windows',
               'reg delete hklm', 'shutdown', ':(){:|:&};:']
    for b in BLOCKED:
        if b.lower() in cmd.lower(): return f"[SECURITY] Command blocked!"
    try:
        result = subprocess.run(cmd, shell=True, capture_output=True, text=True,
            timeout=60, cwd=WORK_DIR, encoding='utf-8', errors='replace')
        msg = f"[CMD] {cmd}\n"
        if result.stdout.strip(): msg += f"{result.stdout.strip()}\n"
        if result.stderr.strip(): msg += f"[STDERR] {result.stderr.strip()}\n"
        msg += f"[EXIT] {result.returncode}"
        return msg
    except subprocess.TimeoutExpired: return "[ERROR] Timeout 60s"

def tool_list_dir(path=None):
    target = resolve_path(path) if path else WORK_DIR
    if not os.path.exists(target): return f"[ERROR] Not found: {target}"
    items = os.listdir(target)
    lines = [f"[DIR] {target}"]
    for item in sorted(items):
        full = os.path.join(target, item)
        if os.path.isdir(full):
            lines.append(f"  [DIR ] {item}/")
        else:
            sz = os.path.getsize(full)
            mt = time.strftime('%m-%d %H:%M', time.localtime(os.path.getmtime(full)))
            lines.append(f"  [FILE] {item:<35} {sz:>8,}B  {mt}")
    return '\n'.join(lines)

def tool_delete_file(filename):
    path = resolve_path(filename)
    if is_safe_path(path) is not True: return "[SECURITY] Can only delete in workspace!"
    if not os.path.exists(path): return f"[ERROR] Not found: {filename}"
    if os.path.isdir(path): shutil.rmtree(path)
    else: os.remove(path)
    return f"[DELETE] '{filename}' deleted."

def tool_open_file(filename):
    """Open file with default Windows program"""
    path = resolve_path(filename)
    if not os.path.exists(path):
        return f"[ERROR] Not found: {filename}"
    try:
        os.startfile(path)
        return f"[OPEN FILE] Opened: {path}"
    except Exception as e:
        return f"[ERROR] Cannot open file: {e}"

# =====================================================
# NEW TOOLS: Clipboard, Screenshot, System
# =====================================================

def tool_clipboard_read():
    """Read clipboard content"""
    try:
        import tkinter as tk
        root = tk.Tk(); root.withdraw()
        content = root.clipboard_get()
        root.destroy()
        return f"[CLIPBOARD]\n{content[:2000]}"
    except Exception as e:
        return f"[CLIPBOARD] Empty or error: {e}"

def tool_clipboard_write(text):
    """Write text to clipboard"""
    try:
        import tkinter as tk
        root = tk.Tk(); root.withdraw()
        root.clipboard_clear()
        root.clipboard_append(text)
        root.update()
        root.destroy()
        return f"[CLIPBOARD] Copied {len(text)} chars"
    except Exception as e:
        return f"[ERROR] {e}"

def tool_screenshot(filename="screenshot.png"):
    """Take screenshot and save to workspace"""
    try:
        import mss
        path = resolve_path(filename)
        with mss.mss() as sct:
            sct.shot(output=path)
        return f"[SCREENSHOT] Saved: {path}"
    except ImportError:
        return "[ERROR] pip install mss"
    except Exception as e:
        return f"[ERROR] {e}"

def tool_system_info():
    """Get system information"""
    try:
        import psutil
        cpu_pct = psutil.cpu_percent(interval=1)
        ram = psutil.virtual_memory()
        disk = psutil.disk_usage('/')
        lines = [
            "[SYSTEM INFO]",
            f"  CPU: {cpu_pct}% used",
            f"  RAM: {ram.used/(1024**3):.1f}/{ram.total/(1024**3):.1f} GB ({ram.percent}%)",
            f"  Disk: {disk.used/(1024**3):.0f}/{disk.total/(1024**3):.0f} GB ({disk.percent}%)",
        ]
        # GPU info
        try:
            r = subprocess.run(['nvidia-smi', '--query-gpu=name,memory.used,memory.total,temperature.gpu',
                               '--format=csv,noheader,nounits'], capture_output=True, text=True, timeout=5)
            parts = r.stdout.strip().split(',')
            if len(parts) >= 4:
                lines.append(f"  GPU: {parts[0].strip()} | VRAM: {parts[1].strip()}/{parts[2].strip()} MB | Temp: {parts[3].strip()}C")
        except: pass
        return '\n'.join(lines)
    except ImportError:
        return "[ERROR] pip install psutil"

def tool_pip_install(package):
    """Install Python package"""
    try:
        result = subprocess.run([sys.executable, '-m', 'pip', 'install', package],
            capture_output=True, text=True, timeout=120, encoding='utf-8', errors='replace')
        out = result.stdout.strip()[-500:]  # Last 500 chars
        err = result.stderr.strip()[-300:]
        msg = f"[PIP] pip install {package}\n"
        if 'Successfully installed' in out: msg += f"[OK] {out.split('Successfully')[-1]}"
        elif 'already satisfied' in out: msg += "[OK] Already installed"
        elif err: msg += f"[ERROR] {err}"
        else: msg += out
        return msg
    except Exception as e:
        return f"[PIP ERROR] {e}"

def tool_debug_and_fix(filename, llm, history):
    for attempt in range(1, 4):
        result = tool_run_code(filename)
        print(f"\n  [DEBUG {attempt}/3] {result.split(chr(10))[0]}")
        if "EXIT] 0 OK" in result:
            return f"[DEBUG] SUCCESS after {attempt} attempt(s)!\n{result}"
        fc = tool_read_file(filename)
        fh = history + [{"role":"user","content":
            f"File error:\n{result}\n\nContent:\n{fc}\n\nFix it: [CREATE_FILE:{filename}]"}]
        print("  [DEBUG] AI fixing...")
        resp = ""
        for chunk in llm.create_chat_completion(messages=fh, max_tokens=600, temperature=0.05, stream=True):
            d = chunk["choices"][0]["delta"]
            if "content" in d: t=d["content"]; print(t,end="",flush=True); resp+=t
        print()
        for r in execute_actions(resp): print(f"  {r}")
    return "[DEBUG] Tried 3 times."

# =====================================================
# ACTION PARSER
# =====================================================

def execute_actions(response_text, llm=None, history=None):
    results = []
    for m in re.finditer(r'\[CREATE_FILE:([^\]]+)\]\s*```(?:\w*\n)?(.*?)```(?:\s*\[/CREATE_FILE\])?', response_text, re.DOTALL):
        results.append(tool_create_file(m.group(1).strip(), m.group(2)))
    for m in re.finditer(r'\[READ_FILE:([^\]]+)\]', response_text):
        results.append(tool_read_file(m.group(1).strip()))
    for m in re.finditer(r'\[RUN_FILE:([^\]]+)\]', response_text):
        results.append(tool_run_code(m.group(1).strip()))
    for m in re.finditer(r'\[RUN_COMMAND:([^\]]+)\]', response_text):
        results.append(tool_run_command(m.group(1).strip()))
    for m in re.finditer(r'\[LIST_DIR(?::([^\]]*))?\]', response_text):
        results.append(tool_list_dir(m.group(1).strip() if m.group(1) else None))
    for m in re.finditer(r'\[DELETE_FILE:([^\]]+)\]', response_text):
        results.append(tool_delete_file(m.group(1).strip()))
    for m in re.finditer(r'\[OPEN_FILE:([^\]]+)\]', response_text):
        results.append(tool_open_file(m.group(1).strip()))
    for m in re.finditer(r'\[CALCULATE:([^\]]+)\]', response_text):
        results.append(tool_calculate(m.group(1).strip()))
    for m in re.finditer(r'\[WEB_SEARCH:([^\]]+)\]', response_text):
        results.append(tool_web_search(m.group(1).strip()))
    for m in re.finditer(r'\[FETCH_URL:([^\]]+)\]', response_text):
        results.append(tool_fetch_url(m.group(1).strip()))
    for m in re.finditer(r'\[CALL_API:(\w+)\s+([^\]]+)\]', response_text):
        results.append(tool_call_api(m.group(1), m.group(2).strip()))
    for m in re.finditer(r'\[DB_QUERY:([^\]]+)\]', response_text):
        results.append(tool_db_query(m.group(1).strip()))
    for m in re.finditer(r'\[RAG_SEARCH:([^\]]+)\]', response_text):
        results.append(rag_search(m.group(1).strip()))
    for m in re.finditer(r'\[RAG_ADD:([^\]]+)\]', response_text):
        results.append(rag_add_document(m.group(1).strip()))
    for m in re.finditer(r'\[MEMORY_SAVE:([^|]+)\|([^\]]+)\]', response_text):
        results.append(save_memory_entry(m.group(1).strip(), m.group(2).strip()))
    # New tools
    if '[CLIPBOARD_READ]' in response_text:
        results.append(tool_clipboard_read())
    for m in re.finditer(r'\[CLIPBOARD_WRITE:([^\]]+)\]', response_text):
        results.append(tool_clipboard_write(m.group(1).strip()))
    if '[SCREENSHOT]' in response_text or '[SCREENSHOT:' in response_text:
        m = re.search(r'\[SCREENSHOT:([^\]]+)\]', response_text)
        fname = m.group(1).strip() if m else 'screenshot.png'
        results.append(tool_screenshot(fname))
    if '[SYSTEM_INFO]' in response_text:
        results.append(tool_system_info())
    for m in re.finditer(r'\[PIP_INSTALL:([^\]]+)\]', response_text):
        results.append(tool_pip_install(m.group(1).strip()))
    return results

# =====================================================
# DIRECT COMMAND DETECTION
# =====================================================

def detect_direct(user_input, llm=None, history=None):
    low = user_input.lower().strip()
    low_no_accent = remove_accents(low)
    orig = user_input.strip()

    # === PERSONAL ASSISTANT COMMANDS (HIGHEST PRIORITY) ===
    # Must be BEFORE web_map/browser checks to avoid "chrome" keyword conflict
    if ASSISTANT_TOOLS:

        # YouTube - REAL BROWSER (catch ALL youtube/yt requests)
        if re.search(r'(youtube|yt)\b', low_no_accent):
            print(f"  [MATCH] YouTube detected")
            topic_m = re.search(r'(ve|about|chu de|topic)\s+(.+?)(\d|$)', low_no_accent)
            topic = topic_m.group(2).strip() if topic_m else None
            dur_m = re.search(r'(\d+)\s*(phut|minute|min|p)\b', low_no_accent)
            dur = int(dur_m.group(1)) if dur_m else 2
            yt_m = re.match(r'^(?:youtube|yt)\s+(.+?)(?:\d+\s*(?:phut|min|p))?$', low_no_accent)
            if yt_m and not topic:
                topic = yt_m.group(1).strip()
            return browse_youtube_live(topic, workspace_dir=WORK_DIR, duration_minutes=dur)

        # News
        if re.search(r'(doc bao|tin tuc|news|bao moi|doc tin|luot bao)', low_no_accent):
            source_m = re.search(r'(vnexpress|tuoitre|thanhnien|dantri|bbc|hackernews|techcrunch)', low_no_accent)
            source = source_m.group(1) if source_m else 'vnexpress'
            n_m = re.search(r'(\d+)\s*(tin|bai)', low_no_accent)
            n = int(n_m.group(1)) if n_m else 5
            dur_m = re.search(r'(\d+)\s*(phut|minute|min|p)\b', low_no_accent)
            duration = int(dur_m.group(1)) if dur_m else 5
            kw_m = re.search(r'(ve|about|tu khoa|keyword)\s+(.+?)(\d|\s*$)', low_no_accent)
            keywords = None
            if kw_m:
                kw_text = kw_m.group(2).strip().rstrip(',. ')
                keywords = [k.strip() for k in kw_text.split(',') if k.strip()]
            print(f"  [CONFIG] Source: {source} | Articles: {n} | Duration: {duration}m")
            return browse_news_live(source, max_articles=n, workspace_dir=WORK_DIR,
                                   keywords=keywords, duration_minutes=duration)

        # Google Trends
        if re.search(r'(trends?|xu huong|trending)', low_no_accent):
            country_m = re.search(r'(vietnam|vn|us|usa|japan|korea|global)', low_no_accent)
            country = country_m.group(1) if country_m else 'vietnam'
            return browse_google_trends_live(country, workspace_dir=WORK_DIR)

        # Report
        if re.search(r'(bao cao|report|morning|buoi sang)', low_no_accent):
            return morning_report(WORK_DIR)

    # === OPEN APPS / BROWSER / WEBSITES ===
    # NOTE: youtube, vnexpress removed - handled by ASSISTANT TOOLS (browse_youtube_live, browse_news_live)
    web_map = {
        'google': 'https://www.google.com', 'facebook': 'https://www.facebook.com',
        'fb': 'https://www.facebook.com', 'github': 'https://github.com',
        'chatgpt': 'https://chat.openai.com', 'claude': 'https://claude.ai',
        'tiktok': 'https://www.tiktok.com', 'zalo': 'https://chat.zalo.me',
        'gmail': 'https://mail.google.com',
        'twitter': 'https://twitter.com', 'x.com': 'https://x.com',
        'reddit': 'https://www.reddit.com', 'stackoverflow': 'https://stackoverflow.com',
        'linkedin': 'https://www.linkedin.com',
    }
    for keyword, url in web_map.items():
        if keyword in low_no_accent and any(w in low_no_accent for w in ['mo','open','bat','vao','xem']):
            try:
                os.startfile(url)
                return f"[OPEN] {url}"
            except: pass

    # Open browser
    if any(w in low_no_accent for w in ['trinh duyet','browser','chrome','edge','firefox']):
        if any(w in low_no_accent for w in ['mo','open','bat']):
            try:
                os.startfile('https://www.google.com')
                return "[OPEN] Browser"
            except: pass

    # Open apps
    app_map = {
        'notepad': 'notepad', 'paint': 'mspaint', 'calculator': 'calc',
        'may tinh': 'calc', 'task manager': 'taskmgr', 'cmd': 'cmd',
        'terminal': 'cmd', 'powershell': 'powershell', 'explorer': 'explorer',
        'file manager': 'explorer', 'word': 'winword', 'excel': 'excel',
        'powerpoint': 'powerpnt', 'vscode': 'code', 'vs code': 'code',
    }
    for keyword, app in app_map.items():
        if keyword in low_no_accent and any(w in low_no_accent for w in ['mo','open','bat']):
            try:
                os.startfile(app)
                return f"[OPEN] {keyword}"
            except:
                return tool_run_command(f'start {app}')

    # Open URL directly
    m = re.search(r'(https?://\S+)', orig)
    if m and any(w in low_no_accent for w in ['mo','open','bat','vao']):
        try:
            os.startfile(m.group(1))
            return f"[OPEN] {m.group(1)}"
        except: pass

    # === FILE OPERATIONS: tao/doc/chay/xoa/mo file ===
    # Create file (short form)
    m = re.match(r'^(tao|tao file|create)\s+(\S+\.\w+)\s*(.*)', low_no_accent)
    if m:
        fname = m.group(2).strip()
        desc = m.group(3).strip() if m.group(3) else ""
        if desc:
            # Has description, let model generate
            return None
        else:
            return None  # Let model handle

    m = re.match(r'^(doc|read|show|xem)\s+file\s+(.+)$', low_no_accent)
    if m: return tool_read_file(m.group(2).strip())

    m = re.match(r'^(mo|open)\s+(?:file\s+)?(\S+\.\w+)', low_no_accent)
    if m: return tool_open_file(m.group(2).strip())

    m = re.match(r'^(chay|run|execute)\s+(?:file\s+)?(\S+\.\w+)', low_no_accent)
    if m: return tool_run_code(m.group(2).strip())

    m = re.match(r'^(xoa|delete|rm)\s+(?:file\s+)?(\S+)$', low_no_accent)
    if m: return tool_delete_file(m.group(2).strip())

    # === CALCULATE ===
    m = re.match(r'^(tinh|calculate|calc|=)\s+(.+)$', low_no_accent)
    if m: return tool_calculate(m.group(2).strip())

    # === WEB SEARCH ===
    m = re.match(r'^(search|tim|google|tim kiem)\s+(.+)$', low_no_accent)
    if m: return tool_web_search(m.group(2).strip())

    # === RAG ===
    m = re.match(r'^(them tai lieu|index|rag add)\s+(.+)$', low_no_accent)
    if m: return rag_add_document(m.group(2).strip())

    m = re.match(r'^(hoi tai lieu|rag|tra cuu)\s+(.+)$', low_no_accent)
    if m: return rag_search(m.group(2).strip())

    # === MEMORY ===
    if low_no_accent in ('memory', 'xem memory', 'nho gi'):
        mem = load_memory()
        return f"[MEMORY]\n{mem}" if mem else "[MEMORY] Empty."

    # Edit CLAUDE.md
    if low_no_accent.startswith('sua quy tac') or low_no_accent.startswith('edit rules'):
        return f"[INFO] Edit file: {CLAUDE_FILE}"

    # === LIST DIR ===
    if re.match(r'^(xem|ls|list|dir)(\s+thu\s*muc)?\s*(\S*)$', low_no_accent) and 'file' not in low_no_accent:
        parts = low.split()
        p = parts[-1] if len(parts)>1 and parts[-1] not in ('xem','ls','list','dir','thu','muc') else None
        return tool_list_dir(p)

    # === COMMANDS ===
    m = re.match(r'^(chay lenh|lenh|cmd)\s+(.+)$', low_no_accent)
    if m: return tool_run_command(orig[orig.lower().find(m.group(2)[0]):])

    # pip / npm direct
    m = re.match(r'^(pip|npm)\s+(.+)$', low_no_accent)
    if m: return tool_run_command(orig.strip())

    # === SQL ===
    m = re.match(r'^(sql|db|database)\s+(.+)$', low_no_accent)
    if m: return tool_db_query(orig[orig.lower().find(m.group(2)[0]):])

    # === DEBUG ===
    m = re.match(r'^(debug|fix|sua loi)\s+(?:file\s+)?(\S+\.\w+)', low_no_accent)
    if m and llm and history: return tool_debug_and_fix(m.group(2).strip(), llm, history)

    # === MODEL SWITCH ===
    m = re.match(r'^model\s+(7b|14b|32b)', low_no_accent)
    if m:
        return f"__SWITCH_MODEL__{m.group(1)}"

    if low_no_accent in ('model', 'models'):
        lines = ["[MODELS] Available models:"]
        for key, cfg in MODEL_CONFIGS.items():
            path = os.path.join(MODELS_DIR, cfg['file'])
            status = "OK" if os.path.exists(path) else "NOT FOUND"
            lines.append(f"  [{key.upper()}] {cfg['desc']} [{status}]")
        lines.append("\nType 'model 14b' or 'model 32b' to switch.")
        return '\n'.join(lines)

    # === NEW TOOLS: Clipboard, Screenshot, System ===
    if low_no_accent in ('clipboard', 'dan', 'paste', 'doc clipboard'):
        return tool_clipboard_read()
    if low_no_accent in ('chup man hinh', 'screenshot', 'chup hinh'):
        return tool_screenshot()
    if low_no_accent in ('system info', 'thong tin he thong', 'system', 'sysinfo', 'htop'):
        return tool_system_info()
    m = re.match(r'^pip\s+install\s+(.+)$', low_no_accent)
    if m:
        return tool_pip_install(m.group(1).strip())

    # === SCHEDULER COMMANDS ===
    if ASSISTANT_TOOLS:
        # "hen doc bao moi 30 phut"
        m = re.search(r'(hen|schedule).*?(doc bao|tin tuc|news).*?(\d+)\s*(phut|minute|min|p)?', low_no_accent)
        if m:
            minutes = int(m.group(3))
            source_m = re.search(r'(vnexpress|tuoitre|dantri|thanhnien|hackernews|techcrunch|bbc)', low_no_accent)
            source = source_m.group(1) if source_m else 'vnexpress'
            kw_m = re.search(r'(ve|about|keyword)\s+(.+?)(\d|$)', low_no_accent)
            keywords = [k.strip() for k in kw_m.group(2).split(',')] if kw_m else None
            start_scheduler()
            return schedule_task(
                f"Doc bao {source}" + (f" [{','.join(keywords)}]" if keywords else ""),
                minutes,
                browse_news_live,
                {'source': source, 'max_articles': 3, 'workspace_dir': WORK_DIR, 'keywords': keywords}
            )

        # "hen youtube moi 60 phut"
        m = re.search(r'(hen|schedule).*?(youtube|yt|video).*?(\d+)\s*(phut|minute|min|p)?', low_no_accent)
        if m:
            minutes = int(m.group(3))
            topic_m = re.search(r'(ve|about|chu de)\s+(.+?)(\d|$)', low_no_accent)
            topic = topic_m.group(2).strip() if topic_m else None
            start_scheduler()
            return schedule_task(
                f"YouTube" + (f" [{topic}]" if topic else " random"),
                minutes,
                browse_youtube_live,
                {'query': topic, 'workspace_dir': WORK_DIR}
            )

        # "hen trends moi 120 phut"
        m = re.search(r'(hen|schedule).*?(trends?|xu huong).*?(\d+)', low_no_accent)
        if m:
            minutes = int(m.group(3))
            start_scheduler()
            return schedule_task("Google Trends", minutes, browse_google_trends_live,
                {'country': 'vietnam', 'workspace_dir': WORK_DIR})

        # "hen bao cao moi 60 phut"
        m = re.search(r'(hen|schedule).*?(bao cao|report).*?(\d+)', low_no_accent)
        if m:
            minutes = int(m.group(3))
            start_scheduler()
            return schedule_task("Report", minutes, morning_report,
                {'workspace_dir': WORK_DIR})

        # View schedule
        if re.match(r'^(lich|schedule|xem lich|tasks?)', low_no_accent):
            return list_scheduled()

        # Cancel schedule
        m = re.match(r'^(huy|cancel|stop)\s+(.+)$', low_no_accent)
        if m:
            return cancel_task(m.group(2).strip())

    return None

# =====================================================
# SYSTEM PROMPT v6 - SHORT (~150 tokens) + 3 few-shot
# =====================================================

def build_system_prompt():
    """System prompt v6: very short, few-shot examples"""
    mem = load_memory()
    claude = load_claude_md()
    extra = ""
    if mem:
        # Only inject last 500 chars of memory
        extra += f"\n[Memory]: {mem[-500:]}"
    if claude:
        extra += f"\n[Rules]: {claude[:300]}"

    return f"""You are Qwen, an intelligent AI agent. Workspace: {WORK_DIR}

BEFORE acting on any request, ALWAYS THINK first:
<THINK>
1. GOAL: What does user want?
2. PLAN: Steps to achieve it (numbered)
3. RISKS: What could go wrong?
4. ACTION: Best approach to take
</THINK>
Then use action tags to execute.

Ex1: User: tao file hello.py
<THINK>
1. GOAL: Create Python file
2. PLAN: Create file, add print, run it
3. RISKS: None
4. ACTION: CREATE_FILE then RUN_FILE
</THINK>
[CREATE_FILE:hello.py]
```python
print("Xin chao!")
```
[RUN_FILE:hello.py]

Ex2: User: mo youtube -> [RUN_COMMAND:start https://www.youtube.com]

TAGS: [CREATE_FILE:n] [RUN_FILE:n] [READ_FILE:n] [OPEN_FILE:n] [DELETE_FILE:n] [LIST_DIR]
[RUN_COMMAND:cmd] [WEB_SEARCH:q] [PIP_INSTALL:pkg] [CALCULATE:expr]

RULES:
- THINK before complex tasks
- Use tags to DO things
- Never say "I can't"
- Reply Vietnamese if user writes Vietnamese{extra}"""

# =====================================================
# INTENT DETECTION - Detect intent, inject hint for AI
# =====================================================

def inject_intent_hint(user_input):
    """Detect user intent and add hint so AI uses correct tags."""
    low = remove_accents(user_input.lower().strip())
    hint = ""

    # Create file
    if any(kw in low for kw in ['tao file', 'tao mot file', 'viet file', 'write file',
            'create file', 'make file', 'lam file', 'viet code', 'tao code',
            'viet chuong trinh', 'viet script']):
        m = re.search(r'(\S+\.\w{1,5})', user_input)
        fname = m.group(1) if m else 'output.py'
        hint = f"\n(Hint: Use [CREATE_FILE:{fname}] with code block, then [RUN_FILE:{fname}])"

    # Open file/app
    elif any(kw in low for kw in ['mo file', 'open file']):
        m = re.search(r'(\S+\.\w{1,5})', user_input)
        if m:
            hint = f"\n(Hint: Use [OPEN_FILE:{m.group(1)}])"

    # Run file
    elif any(kw in low for kw in ['chay file', 'run file', 'execute']):
        m = re.search(r'(\S+\.\w{1,5})', user_input)
        if m:
            hint = f"\n(Hint: Use [RUN_FILE:{m.group(1)}])"

    # Read file
    elif any(kw in low for kw in ['doc file', 'read file', 'xem file', 'show file']):
        m = re.search(r'(\S+\.\w{1,5})', user_input)
        if m:
            hint = f"\n(Hint: Use [READ_FILE:{m.group(1)}])"

    # Open web/app
    elif any(kw in low for kw in ['mo ', 'open ', 'bat ']):
        if any(kw in low for kw in ['youtube','google','facebook','github','chrome',
                'browser','trinh duyet','notepad','calculator','may tinh']):
            hint = "\n(Hint: Use [RUN_COMMAND:start <url or app>])"

    # Search
    elif any(kw in low for kw in ['tim', 'search', 'google']):
        hint = "\n(Hint: Use [WEB_SEARCH:query])"

    # Delete file
    elif any(kw in low for kw in ['xoa file', 'delete file', 'remove file']):
        m = re.search(r'(\S+\.\w{1,5})', user_input)
        if m:
            hint = f"\n(Hint: Use [DELETE_FILE:{m.group(1)}])"

    # General code request
    elif any(kw in low for kw in ['viet', 'code', 'script', 'function', 'ham',
            'class', 'chuong trinh', 'program', 'app', 'website', 'trang web',
            'game', 'calculator', 'api']):
        hint = "\n(Hint: Use [CREATE_FILE:name.py] with code block)"

    return user_input + hint

# =====================================================
# SMART FALLBACK - When model forgets action tags
# =====================================================

def smart_fallback(user_input, response_text):
    """
    Handle when model does NOT use action tags:
    1. Has code block but forgot tag -> auto create file
    2. Says 'cannot' but actually can -> auto do it
    """
    results = []
    low = remove_accents(user_input.lower())
    resp_low = remove_accents(response_text.lower())

    # === CASE 1: Model says "cannot" but user wants to open app/web ===
    if any(kw in resp_low for kw in ['xin loi', 'khong the', 'cannot', "i can't",
            'toi khong']):
        web_map = {
            'youtube': 'https://www.youtube.com', 'google': 'https://www.google.com',
            'facebook': 'https://www.facebook.com', 'github': 'https://github.com',
            'tiktok': 'https://www.tiktok.com',
        }
        for kw, url in web_map.items():
            if kw in low:
                try:
                    os.startfile(url)
                    results.append(f"[SMART] Model said 'cannot' but auto-opened {url}")
                except: pass
                return results

        app_map = {'notepad':'notepad','paint':'mspaint','calculator':'calc',
                    'may tinh':'calc','terminal':'cmd','explorer':'explorer'}
        for kw, app in app_map.items():
            if kw in low:
                try:
                    os.startfile(app)
                    results.append(f"[SMART] Auto-opened {kw}")
                except: pass
                return results

    # === CASE 2: Has code block but forgot [CREATE_FILE] tag ===
    code_blocks = re.findall(r'```(\w*)\n(.*?)```', response_text, re.DOTALL)
    if not code_blocks:
        return results

    want_file = any(kw in low for kw in [
        'tao', 'viet', 'lam', 'create', 'write', 'make',
        'file', 'code', 'script', 'chuong trinh', 'game',
        'web', 'html', 'app', 'program'
    ])

    if not want_file:
        return results

    # Find filename
    m = re.search(r'(\S+\.\w{1,5})', user_input)
    if m:
        filename = m.group(1)
    else:
        lang = code_blocks[0][0].lower() if code_blocks[0][0] else 'txt'
        ext_map = {
            'python':'.py','py':'.py','javascript':'.js','js':'.js',
            'html':'.html','css':'.css','json':'.json','markdown':'.md',
            'md':'.md','bash':'.sh','bat':'.bat','sql':'.sql',
            'typescript':'.ts','ts':'.ts','java':'.java','c':'.c',
            'cpp':'.cpp','txt':'.txt','':'.py',
        }
        ext = ext_map.get(lang, f'.{lang}' if lang else '.py')
        filename = f"output{ext}"

    content = max(code_blocks, key=lambda x: len(x[1]))[1]
    r = tool_create_file(filename, content)
    results.append(r)
    results.append(f"[SMART] Auto-created '{filename}' (model forgot tag)")

    ext = os.path.splitext(filename)[1].lower()
    if ext in ('.py', '.js'):
        results.append(tool_run_code(filename))
    if any(kw in low for kw in ['mo', 'open', 'hien', 'show']):
        results.append(tool_open_file(filename))

    return results

# =====================================================
# BANNER
# =====================================================

BANNER = """
+==============================================================+
|       Qwen2.5-Coder AGENT v7.0 - DEERFLOW ENGINE            |
|       GTX 1660 SUPER + 32GB RAM | Skills + Middleware        |
+==============================================================+
|  CODE:                           ASSISTANT:                  |
|  > tao file <ten>.py [mo ta]     > doc bao [5 phut]          |
|  > chay/doc/xoa file <ten>       > youtube [tu khoa] [3p]    |
|  > debug <file>                  > trends [vietnam/us]       |
|  > search <tu khoa>              > bao cao                   |
|                                                              |
|  SYSTEM:                         SCHEDULE:                   |
|  > mo youtube/google/notepad     > hen doc bao moi 30 phut   |
|  > model [7b/14b/32b]           > lich / huy <ten>           |
|  > memory / tinh <bieu thuc>    > exit/quit                  |
+==============================================================+
|  Workspace: C:\\Users\\PC Gaming\\qwen-coder\\workspace          |
+==============================================================+
"""

# =====================================================
# MAIN
# =====================================================

def auto_gpu_layers(model_size_gb, vram_gb=None):
    """Auto-calculate optimal gpu_layers based on TOTAL VRAM (not free)"""
    if vram_gb is None:
        try:
            import subprocess
            r = subprocess.run(['nvidia-smi', '--query-gpu=memory.total', '--format=csv,noheader,nounits'],
                               capture_output=True, text=True, timeout=5)
            vram_mb = int(r.stdout.strip().split('\n')[0])
            vram_gb = vram_mb / 1024
        except:
            vram_gb = 6  # Default GTX 1660 SUPER

    # Use TOTAL vram minus 1.5GB overhead (OS + KV cache)
    usable_vram = vram_gb - 1.5

    if model_size_gb <= usable_vram:
        return 99  # Full GPU
    elif usable_vram > 0:
        # Tinh ty le offload
        ratio = usable_vram / model_size_gb
        # Uoc tinh tong layers (7B=28, 14B=40, 32B=64)
        est_layers = int(model_size_gb * 4.5)  # ~4.5 layers per GB
        gpu_layers = max(1, int(est_layers * ratio))
        return gpu_layers
    else:
        return 0  # CPU only

def load_model(model_key='7b'):
    """Load model by key (7b, 14b, 14b-chat, 32b) - auto-optimize GPU layers"""
    from llama_cpp import Llama
    config = MODEL_CONFIGS.get(model_key, MODEL_CONFIGS['7b'])
    model_path = os.path.join(MODELS_DIR, config['file'])
    if not os.path.exists(model_path):
        print(f"  [ERROR] Model not found: {model_path}")
        return None, model_key

    # Auto-detect optimal gpu_layers
    model_size_gb = os.path.getsize(model_path) / (1024**3)
    auto_layers = auto_gpu_layers(model_size_gb)
    # Dung gia tri nho hon giua config va auto (an toan)
    gpu_layers = min(config['gpu_layers'], auto_layers) if auto_layers < 99 else config['gpu_layers']
    if auto_layers == 99:
        gpu_layers = 99

    print(f"  Loading {config['desc']}...")
    print(f"  [AUTO] Model: {model_size_gb:.1f}GB | GPU layers: {gpu_layers} (auto-detected)")
    llm = Llama(
        model_path=model_path,
        n_gpu_layers=gpu_layers,
        n_ctx=config['n_ctx'],
        n_batch=512,
        n_threads=config['n_threads'],
        verbose=False,
    )
    print(f"  [OK] {model_key.upper()} ready! (ctx:{config['n_ctx']}, gpu:{gpu_layers}, threads:{config['n_threads']})")
    return llm, model_key

def main():
    print(BANNER)

    # Create default CLAUDE.md if not exists
    create_default_claude_md()

    # List available models
    print("  Available models:")
    available = []
    for key, cfg in MODEL_CONFIGS.items():
        path = os.path.join(MODELS_DIR, cfg['file'])
        exists = os.path.exists(path)
        status = "OK" if exists else "NOT FOUND"
        if exists:
            size_gb = os.path.getsize(path) / (1024**3)
            print(f"    [{key.upper()}] {cfg['desc']} ({size_gb:.1f}GB) [{status}]")
            available.append(key)
        else:
            print(f"    [{key.upper()}] {cfg['desc']} [{status}]")

    if not available:
        print("  No models found! Put .gguf files in models/ folder.")
        return

    # Choose model
    if len(available) > 1:
        print(f"\n  Choose model ({', '.join(available)}) [default: {available[0]}]: ", end="", flush=True)
        choice = input().strip().lower()
        if choice not in available:
            choice = available[0]
    else:
        choice = available[0]

    print()
    llm, current_model = load_model(choice)
    if llm is None:
        print("  Cannot load model! Exiting.")
        return

    _load_rag_index()

    memory = load_memory()
    claude = load_claude_md()

    # === DeerFlow Engine: Skills + Middleware ===
    middleware_chain = None
    all_skills = {}
    if ENGINE_AVAILABLE:
        all_skills = load_all_skills()
        middleware_chain = MiddlewareChain()
        middleware_chain.add(SkillInjectionMiddleware(all_skills))
        middleware_chain.add(SummarizationMiddleware(max_tokens=3000, keep_last=4))
        middleware_chain.add(MemoryInjectionMiddleware(MEMORY_FILE, max_tokens=500))
        middleware_chain.add(AutoMemoryMiddleware(MEMORY_FILE))
        print(f"  [OK] Engine: {len(all_skills)} skills loaded ({', '.join(all_skills.keys())})")
        print(f"  [OK] Middlewares: Skill + Summarization + Memory")
    else:
        print(f"  [OK] Engine: Not available (basic mode)")

    print(f"  [OK] MEMORY.md: {len(memory)} chars" if memory else "  [OK] MEMORY.md: Empty (new)")
    print(f"  [OK] CLAUDE.md: Loaded" if claude else "  [OK] CLAUDE.md: Using defaults")
    print(f"  [OK] RAG: {len(_rag_chunks)} chunks")
    print()

    system_prompt = build_system_prompt()
    history = [{"role": "system", "content": system_prompt}]

    # Determine max_tokens based on model
    def get_max_tokens():
        if current_model == '32b':
            return 512
        return 800  # 7b, 14b

    while True:
        try:
            user_input = input("You: ").strip()
        except (KeyboardInterrupt, EOFError):
            print("\nBye!")
            if ASSISTANT_TOOLS:
                try: stop_scheduler()
                except: pass
            break

        if not user_input:
            continue
        if user_input.lower() in ("exit", "quit", "thoat", "q"):
            print("Bye!")
            if ASSISTANT_TOOLS:
                try: stop_scheduler()
                except: pass
            break

        # Agent mode (complex multi-step tasks)
        m = re.match(r'^agent\s+(.+)$', user_input.lower())
        if m:
            agentic_loop(user_input[6:].strip(), llm, history)
            continue

        # Try direct command
        direct = detect_direct(user_input, llm, history)
        if direct:
            # Model switch?
            if isinstance(direct, str) and direct.startswith('__SWITCH_MODEL__'):
                new_model_key = direct.replace('__SWITCH_MODEL__', '')
                print(f"  Switching to model {new_model_key.upper()}...")
                del llm
                import gc; gc.collect()
                llm, current_model = load_model(new_model_key)
                if llm is None:
                    print("  ERROR! Falling back to 7b.")
                    llm, current_model = load_model('7b')
                # Reset history with new system prompt
                system_prompt = build_system_prompt()
                history = [{"role": "system", "content": system_prompt}]
                print()
                continue
            print(direct)
            print()
            continue

        # Auto extract memory from user input
        auto_extract_memory(user_input, "", llm)

        # === MIDDLEWARE: Skill injection + Summarization ===
        state = {'history': history, 'llm': llm, 'last_user_input': user_input}
        skill_prompt = ''
        if middleware_chain:
            _, state = middleware_chain.process_input(user_input, state)
            skill_prompt = state.get('skill_prompt', '')
            if skill_prompt:
                print(f"  [SKILL: {state.get('skill_name', '')}]")
            if state.get('summarized'):
                history = state['history']
                print(f"  [CONTEXT] Summarized ({len(history)} msgs)")

        if skill_prompt:
            history.append({"role": "system", "content": f"[Skill]\n{skill_prompt}"})

        # === BRAIN MODULE: Think -> Plan -> Act -> Validate -> Self-correct ===
        if BRAIN_AVAILABLE:
            intent = analyze_intent(user_input)
            print(f"  [BRAIN] Intent: {intent['intent']} | Complexity: {intent['complexity']} | Strategy: {intent['strategy']}")

            print("Qwen: ", end="", flush=True)
            response_text, action_results, metadata = smart_process(
                user_input, llm, history, execute_actions
            )

            if metadata.get('retries', 0) > 0:
                print(f"  [BRAIN] Retried {metadata['retries']}x")

        else:
            # Fallback: old-style direct processing
            full_input = inject_intent_hint(user_input)
            history.append({"role": "user", "content": full_input})

            print("Qwen: ", end="", flush=True)
            response_text = ""
            try:
                stream = llm.create_chat_completion(
                    messages=history, max_tokens=get_max_tokens(),
                    temperature=0.1, repeat_penalty=1.1, stream=True,
                )
                for chunk in stream:
                    d = chunk["choices"][0]["delta"]
                    if "content" in d:
                        t = d["content"]
                        print(t, end="", flush=True)
                        response_text += t
            except Exception as e:
                print(f"\n[ERROR] {e}")
                history.pop()
                continue
            print("\n")

            action_results = execute_actions(response_text, llm, history)
            if not action_results:
                action_results = smart_fallback(user_input, response_text)

        # === MIDDLEWARE: Post-process ===
        if middleware_chain:
            response_text, state = middleware_chain.process_output(response_text, state)

        if action_results:
            print("+-- Results ------------------------------------------------")
            for r in action_results:
                for line in r.split('\n'):
                    print(f"| {line}")
            print("+-----------------------------------------------------------")
            print()

        history.append({"role": "assistant", "content": response_text})

        # Rebuild system prompt periodically (MEMORY may have updated)
        if len(history) > 20:
            system_prompt = build_system_prompt()
            history = [{"role": "system", "content": system_prompt}] + history[-18:]

if __name__ == "__main__":
    main()
