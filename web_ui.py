# -*- coding: utf-8 -*-
"""
Qwen Agent Web UI - FastAPI + WebSocket
Premium chat interface with sidebar, conversation history, system info
Single file backend serving embedded HTML
"""
import sys, io, os, json, asyncio, threading, webbrowser, time, gc
import subprocess, platform, tempfile

# Fix encoding
if sys.platform == 'win32':
    try:
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
        sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8')
    except Exception:
        pass

# CUDA DLL fix
_nvidia_base = os.path.join(os.path.dirname(sys.executable), 'Lib', 'site-packages', 'nvidia')
for _subdir in ('cuda_runtime/bin', 'cublas/bin'):
    _p = os.path.join(_nvidia_base, _subdir.replace('/', os.sep))
    if os.path.isdir(_p):
        os.add_dll_directory(_p)

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import uvicorn

# === CONFIG ===
MODELS_DIR = r"C:\Users\PC Gaming\qwen-coder\models"
WORK_DIR = r"C:\Users\PC Gaming\qwen-coder\workspace"
os.makedirs(WORK_DIR, exist_ok=True)

MODEL_CONFIGS = {
    '7b': {'file': 'qwen2.5-coder-7b-instruct-q4_k_m.gguf',
           'gpu': 99, 'ctx': 4096, 'threads': 6, 'desc': '7B Coder Fast'},
    '14b': {'file': 'qwen2.5-coder-14b-instruct-q4_k_m.gguf',
            'gpu': 22, 'ctx': 4096, 'threads': 6, 'desc': '14B Coder Smart'},
    '14b-chat': {'file': 'Qwen2.5-14B-Instruct-Q4_K_M.gguf',
                 'gpu': 22, 'ctx': 4096, 'threads': 6, 'desc': '14B Chat Natural'},
    '32b': {'file': 'qwen2.5-coder-32b-instruct-q4_k_m.gguf',
            'gpu': 12, 'ctx': 2048, 'threads': 8, 'desc': '32B Coder Smartest'},
}

# === GLOBALS ===
llm = None
current_model = None
history = []
cancel_flag = False
start_time = time.time()
system_prompt = """You are Qwen, a coding agent. You help with coding, analysis, and tasks.
Reply in Vietnamese when user writes Vietnamese. Be concise and helpful.
When writing code, use markdown code blocks with language tags."""


# === LLM ===
def load_llm(model_key='14b'):
    global llm, current_model, history
    from llama_cpp import Llama
    if llm:
        del llm
        gc.collect()
    cfg = MODEL_CONFIGS.get(model_key, MODEL_CONFIGS['7b'])
    path = os.path.join(MODELS_DIR, cfg['file'])
    if not os.path.exists(path):
        return False
    print(f"  Loading {cfg['desc']}...")
    llm = Llama(model_path=path, n_gpu_layers=cfg['gpu'], n_ctx=cfg['ctx'],
                n_batch=512, n_threads=cfg['threads'], verbose=False)
    current_model = model_key
    history = [{"role": "system", "content": system_prompt}]
    print(f"  [OK] {model_key.upper()} ready!")
    return True


def get_gpu_info():
    """Get GPU info via nvidia-smi if available."""
    try:
        result = subprocess.run(
            ['nvidia-smi', '--query-gpu=name,memory.total,memory.used,memory.free',
             '--format=csv,noheader,nounits'],
            capture_output=True, text=True, timeout=5
        )
        if result.returncode == 0:
            parts = result.stdout.strip().split(', ')
            if len(parts) >= 4:
                return {
                    'name': parts[0].strip(),
                    'vram_total_mb': int(parts[1].strip()),
                    'vram_used_mb': int(parts[2].strip()),
                    'vram_free_mb': int(parts[3].strip()),
                }
    except Exception:
        pass
    return {'name': 'N/A', 'vram_total_mb': 0, 'vram_used_mb': 0, 'vram_free_mb': 0}


def get_ram_info():
    """Get system RAM info."""
    try:
        import psutil
        mem = psutil.virtual_memory()
        return {
            'total_gb': round(mem.total / (1024 ** 3), 1),
            'used_gb': round(mem.used / (1024 ** 3), 1),
            'percent': mem.percent,
        }
    except Exception:
        return {'total_gb': 0, 'used_gb': 0, 'percent': 0}


# === FASTAPI ===
app = FastAPI()
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


@app.get("/")
async def index():
    return HTMLResponse(HTML_CONTENT)


@app.get("/api/models")
async def list_models():
    models = []
    for key, cfg in MODEL_CONFIGS.items():
        path = os.path.join(MODELS_DIR, cfg['file'])
        models.append({
            'key': key, 'desc': cfg['desc'],
            'available': os.path.exists(path),
            'active': key == current_model,
            'gpu_layers': cfg['gpu'],
            'ctx': cfg['ctx'],
        })
    return {"models": models, "current": current_model}


@app.post("/api/model/{model_key}")
async def switch_model(model_key: str):
    if model_key not in MODEL_CONFIGS:
        return {"error": "Invalid model"}
    ok = load_llm(model_key)
    return {"ok": ok, "model": model_key}


@app.post("/api/clear")
async def clear_history():
    global history
    history = [{"role": "system", "content": system_prompt}]
    return {"ok": True}


@app.post("/api/cancel")
async def cancel_generation():
    global cancel_flag
    cancel_flag = True
    return {"ok": True}


class ExecuteRequest(BaseModel):
    code: str
    language: str = 'python'


@app.post("/api/execute")
async def execute_code(req: ExecuteRequest):
    """Execute a code block and return stdout/stderr."""
    try:
        if req.language.lower() in ('python', 'py'):
            tmp = os.path.join(tempfile.gettempdir(), '_qwen_exec.py')
            with open(tmp, 'w', encoding='utf-8') as f:
                f.write(req.code)
            result = subprocess.run(
                [sys.executable, tmp],
                capture_output=True, text=True, timeout=30, cwd=WORK_DIR
            )
            return {
                'stdout': result.stdout,
                'stderr': result.stderr,
                'returncode': result.returncode,
            }
        elif req.language.lower() in ('javascript', 'js', 'node'):
            tmp = os.path.join(tempfile.gettempdir(), '_qwen_exec.js')
            with open(tmp, 'w', encoding='utf-8') as f:
                f.write(req.code)
            result = subprocess.run(
                ['node', tmp],
                capture_output=True, text=True, timeout=30, cwd=WORK_DIR
            )
            return {
                'stdout': result.stdout,
                'stderr': result.stderr,
                'returncode': result.returncode,
            }
        else:
            return {'error': 'Unsupported language. Use python or javascript.'}
    except subprocess.TimeoutExpired:
        return {'error': 'Execution timed out (30s limit)'}
    except Exception as e:
        return {'error': str(e)}


@app.get("/api/files")
async def list_files():
    """List files in workspace directory."""
    files = []
    try:
        for item in os.listdir(WORK_DIR):
            full = os.path.join(WORK_DIR, item)
            stat = os.stat(full)
            files.append({
                'name': item,
                'is_dir': os.path.isdir(full),
                'size': stat.st_size,
                'modified': stat.st_mtime,
            })
        files.sort(key=lambda x: (not x['is_dir'], x['name'].lower()))
    except Exception as e:
        return {'error': str(e)}
    return {'files': files, 'path': WORK_DIR}


class FileCreateRequest(BaseModel):
    name: str
    content: str = ''


@app.post("/api/files/create")
async def create_file(req: FileCreateRequest):
    """Create a file in workspace."""
    try:
        safe_name = os.path.basename(req.name)
        if not safe_name:
            return {'error': 'Invalid filename'}
        path = os.path.join(WORK_DIR, safe_name)
        with open(path, 'w', encoding='utf-8') as f:
            f.write(req.content)
        return {'ok': True, 'path': path}
    except Exception as e:
        return {'error': str(e)}


@app.get("/api/system")
async def system_info():
    """Return system info: GPU, RAM, current model, uptime."""
    gpu = get_gpu_info()
    ram = get_ram_info()
    uptime_secs = int(time.time() - start_time)
    hours = uptime_secs // 3600
    minutes = (uptime_secs % 3600) // 60
    return {
        'gpu': gpu,
        'ram': ram,
        'current_model': current_model,
        'model_desc': MODEL_CONFIGS.get(current_model, {}).get('desc', 'N/A'),
        'uptime': f'{hours}h {minutes}m',
        'platform': platform.platform(),
        'python': platform.python_version(),
    }


@app.websocket("/ws/chat")
async def chat_ws(ws: WebSocket):
    global history, cancel_flag
    await ws.accept()
    try:
        while True:
            data = json.loads(await ws.receive_text())

            # Handle cancel signal
            if data.get("type") == "cancel":
                cancel_flag = True
                continue

            user_msg = data.get("message", "").strip()
            if not user_msg:
                continue

            history.append({"role": "user", "content": user_msg})

            # Keep history manageable
            if len(history) > 20:
                history = [history[0]] + history[-18:]

            # Stream response
            response_text = ""
            cancel_flag = False
            try:
                max_tok = 512 if current_model == '32b' else 800
                stream = llm.create_chat_completion(
                    messages=history, max_tokens=max_tok,
                    temperature=0.1, repeat_penalty=1.1, stream=True,
                )
                for chunk in stream:
                    if cancel_flag:
                        cancel_flag = False
                        await ws.send_json({"type": "cancelled", "full": response_text})
                        break
                    d = chunk["choices"][0]["delta"]
                    if "content" in d:
                        token = d["content"]
                        response_text += token
                        await ws.send_json({"type": "token", "content": token})
                        await asyncio.sleep(0)
                else:
                    await ws.send_json({"type": "done", "full": response_text})

                if response_text:
                    history.append({"role": "assistant", "content": response_text})
            except Exception as e:
                await ws.send_json({"type": "error", "content": str(e)})
                if history and history[-1]["role"] == "user":
                    history.pop()

    except WebSocketDisconnect:
        pass


# === HTML UI ===
HTML_CONTENT = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Qwen Agent</title>
<link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/highlight.js/11.9.0/styles/github-dark.min.css">
<script src="https://cdnjs.cloudflare.com/ajax/libs/highlight.js/11.9.0/highlight.min.js"></script>
<script src="https://cdnjs.cloudflare.com/ajax/libs/marked/12.0.0/marked.min.js"></script>
<style>
/* ===== CSS VARIABLES ===== */
:root {
  --bg-primary: #0f0f0f;
  --bg-secondary: #1a1a1a;
  --bg-tertiary: #242424;
  --bg-hover: #2a2a2a;
  --bg-input: #1e1e1e;
  --bg-code: #161616;
  --text-primary: #e8e8e8;
  --text-secondary: #a0a0a0;
  --text-tertiary: #666666;
  --accent: #3b82f6;
  --accent-hover: #2563eb;
  --accent-soft: rgba(59, 130, 246, 0.12);
  --green: #22c55e;
  --green-soft: rgba(34, 197, 94, 0.12);
  --red: #ef4444;
  --red-soft: rgba(239, 68, 68, 0.12);
  --orange: #f59e0b;
  --border: #2a2a2a;
  --border-hover: #3a3a3a;
  --shadow: 0 2px 8px rgba(0,0,0,0.3);
  --shadow-lg: 0 8px 32px rgba(0,0,0,0.4);
  --radius-sm: 8px;
  --radius-md: 12px;
  --radius-lg: 16px;
  --radius-xl: 20px;
  --sidebar-width: 280px;
  --topbar-height: 56px;
  --transition: 0.2s ease;
  --font-body: system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif;
  --font-code: 'JetBrains Mono', 'Fira Code', 'Cascadia Code', 'Consolas', monospace;
}

/* Light theme */
:root[data-theme="light"] {
  --bg-primary: #ffffff;
  --bg-secondary: #f7f7f8;
  --bg-tertiary: #ececec;
  --bg-hover: #e5e5e5;
  --bg-input: #ffffff;
  --bg-code: #f4f4f5;
  --text-primary: #18181b;
  --text-secondary: #52525b;
  --text-tertiary: #a1a1aa;
  --accent: #3b82f6;
  --accent-hover: #2563eb;
  --accent-soft: rgba(59, 130, 246, 0.08);
  --green: #16a34a;
  --green-soft: rgba(22, 163, 74, 0.08);
  --red: #dc2626;
  --red-soft: rgba(220, 38, 38, 0.08);
  --border: #e4e4e7;
  --border-hover: #d4d4d8;
  --shadow: 0 2px 8px rgba(0,0,0,0.08);
  --shadow-lg: 0 8px 32px rgba(0,0,0,0.12);
}

/* ===== RESET & BASE ===== */
*, *::before, *::after { margin: 0; padding: 0; box-sizing: border-box; }
html, body { height: 100%; overflow: hidden; }
body {
  font-family: var(--font-body);
  background: var(--bg-primary);
  color: var(--text-primary);
  display: flex;
  -webkit-font-smoothing: antialiased;
  -moz-osx-font-smoothing: grayscale;
}

/* ===== SCROLLBAR ===== */
::-webkit-scrollbar { width: 6px; }
::-webkit-scrollbar-track { background: transparent; }
::-webkit-scrollbar-thumb { background: var(--border); border-radius: 3px; }
::-webkit-scrollbar-thumb:hover { background: var(--text-tertiary); }

/* ===== SIDEBAR ===== */
.sidebar {
  width: var(--sidebar-width);
  height: 100vh;
  background: var(--bg-secondary);
  border-right: 1px solid var(--border);
  display: flex;
  flex-direction: column;
  transition: transform 0.3s ease, width 0.3s ease;
  position: relative;
  z-index: 100;
  flex-shrink: 0;
}
.sidebar.collapsed {
  transform: translateX(calc(-1 * var(--sidebar-width)));
  width: 0;
  overflow: hidden;
  border: none;
}
.sidebar-header {
  padding: 16px;
  border-bottom: 1px solid var(--border);
  display: flex;
  align-items: center;
  justify-content: space-between;
  min-height: 56px;
}
.app-logo {
  display: flex;
  align-items: center;
  gap: 10px;
  text-decoration: none;
}
.logo-icon {
  width: 32px;
  height: 32px;
  background: linear-gradient(135deg, var(--accent), #8b5cf6);
  border-radius: var(--radius-sm);
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 16px;
  font-weight: 700;
  color: white;
}
.app-logo span {
  font-size: 16px;
  font-weight: 700;
  color: var(--text-primary);
}
.app-logo small {
  font-size: 10px;
  font-weight: 500;
  color: var(--text-tertiary);
  letter-spacing: 0.5px;
  text-transform: uppercase;
}
.sidebar-toggle-btn {
  background: none;
  border: none;
  color: var(--text-secondary);
  cursor: pointer;
  padding: 6px;
  border-radius: 6px;
  transition: var(--transition);
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 18px;
}
.sidebar-toggle-btn:hover {
  background: var(--bg-hover);
  color: var(--text-primary);
}

/* New Chat Button */
.new-chat-btn {
  margin: 12px 16px;
  padding: 10px 16px;
  background: var(--bg-tertiary);
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  color: var(--text-primary);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  transition: var(--transition);
  display: flex;
  align-items: center;
  gap: 8px;
}
.new-chat-btn:hover {
  background: var(--bg-hover);
  border-color: var(--border-hover);
}
.new-chat-btn .icon { font-size: 16px; }

/* Conversation List */
.conv-list {
  flex: 1;
  overflow-y: auto;
  padding: 4px 8px;
}
.conv-list-label {
  font-size: 11px;
  font-weight: 600;
  color: var(--text-tertiary);
  text-transform: uppercase;
  letter-spacing: 0.5px;
  padding: 8px 8px 4px;
}
.conv-item {
  padding: 10px 12px;
  border-radius: var(--radius-sm);
  cursor: pointer;
  transition: var(--transition);
  font-size: 13px;
  color: var(--text-secondary);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 2px;
  white-space: nowrap;
  overflow: hidden;
}
.conv-item:hover {
  background: var(--bg-hover);
  color: var(--text-primary);
}
.conv-item.active {
  background: var(--accent-soft);
  color: var(--accent);
}
.conv-item .conv-title {
  overflow: hidden;
  text-overflow: ellipsis;
  flex: 1;
}
.conv-item .conv-delete {
  opacity: 0;
  background: none;
  border: none;
  color: var(--text-tertiary);
  cursor: pointer;
  font-size: 14px;
  padding: 2px 4px;
  border-radius: 4px;
  transition: var(--transition);
  flex-shrink: 0;
}
.conv-item:hover .conv-delete { opacity: 1; }
.conv-item .conv-delete:hover { color: var(--red); background: var(--red-soft); }

/* Model Selector */
.model-section {
  padding: 12px 16px;
  border-top: 1px solid var(--border);
}
.model-section-title {
  font-size: 11px;
  font-weight: 600;
  color: var(--text-tertiary);
  text-transform: uppercase;
  letter-spacing: 0.5px;
  margin-bottom: 8px;
}
.model-option {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 10px;
  border-radius: var(--radius-sm);
  cursor: pointer;
  transition: var(--transition);
  margin-bottom: 2px;
}
.model-option:hover { background: var(--bg-hover); }
.model-option.active { background: var(--accent-soft); }
.model-option input[type="radio"] {
  accent-color: var(--accent);
  margin: 0;
}
.model-option .model-label {
  font-size: 13px;
  font-weight: 500;
  color: var(--text-primary);
}
.model-option .model-desc {
  font-size: 11px;
  color: var(--text-tertiary);
}
.model-option.unavailable {
  opacity: 0.4;
  pointer-events: none;
}

/* System Info Panel */
.system-panel {
  padding: 12px 16px;
  border-top: 1px solid var(--border);
  font-size: 11px;
  color: var(--text-tertiary);
}
.system-panel-title {
  font-size: 11px;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.5px;
  margin-bottom: 8px;
  color: var(--text-tertiary);
}
.sys-row {
  display: flex;
  justify-content: space-between;
  padding: 3px 0;
}
.sys-row .sys-label { color: var(--text-tertiary); }
.sys-row .sys-value { color: var(--text-secondary); font-family: var(--font-code); font-size: 11px; }

/* ===== MAIN AREA ===== */
.main {
  flex: 1;
  display: flex;
  flex-direction: column;
  height: 100vh;
  min-width: 0;
}

/* Top Bar */
.topbar {
  height: var(--topbar-height);
  background: var(--bg-secondary);
  border-bottom: 1px solid var(--border);
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 20px;
  flex-shrink: 0;
}
.topbar-left {
  display: flex;
  align-items: center;
  gap: 12px;
}
.topbar-burger {
  display: none;
  background: none;
  border: none;
  color: var(--text-secondary);
  cursor: pointer;
  font-size: 20px;
  padding: 4px;
  border-radius: 6px;
  transition: var(--transition);
}
.topbar-burger:hover { background: var(--bg-hover); color: var(--text-primary); }
.topbar-model {
  font-size: 14px;
  font-weight: 600;
  color: var(--text-primary);
}
.topbar-speed {
  font-size: 12px;
  color: var(--text-tertiary);
  font-family: var(--font-code);
  background: var(--bg-tertiary);
  padding: 3px 8px;
  border-radius: 4px;
  display: none;
}
.topbar-speed.visible { display: inline-block; }
.topbar-right {
  display: flex;
  align-items: center;
  gap: 12px;
}
.connection-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--green);
  transition: var(--transition);
}
.connection-dot.disconnected { background: var(--red); }
.connection-dot.connecting { background: var(--orange); animation: pulse 1.5s infinite; }
@keyframes pulse { 0%, 100% { opacity: 1; } 50% { opacity: 0.4; } }
.connection-label {
  font-size: 12px;
  color: var(--text-secondary);
}
.topbar-btn {
  background: none;
  border: 1px solid var(--border);
  color: var(--text-secondary);
  cursor: pointer;
  padding: 6px 10px;
  border-radius: 6px;
  font-size: 13px;
  transition: var(--transition);
  display: flex;
  align-items: center;
  gap: 4px;
}
.topbar-btn:hover { border-color: var(--border-hover); color: var(--text-primary); background: var(--bg-hover); }

/* ===== MESSAGES AREA ===== */
.messages-wrapper {
  flex: 1;
  overflow-y: auto;
  scroll-behavior: smooth;
}
.messages {
  max-width: 800px;
  margin: 0 auto;
  padding: 24px 20px 100px;
}

/* Welcome Screen */
.welcome-screen {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  min-height: 60vh;
  text-align: center;
  animation: fadeIn 0.5s ease;
}
.welcome-logo {
  width: 64px;
  height: 64px;
  background: linear-gradient(135deg, var(--accent), #8b5cf6);
  border-radius: 18px;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 28px;
  margin-bottom: 20px;
  box-shadow: 0 4px 24px rgba(59,130,246,0.25);
}
.welcome-screen h2 {
  font-size: 28px;
  font-weight: 700;
  margin-bottom: 8px;
}
.welcome-screen h2 .accent { color: var(--accent); }
.welcome-screen p {
  color: var(--text-secondary);
  font-size: 14px;
  margin-bottom: 4px;
}
.welcome-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  justify-content: center;
  margin-top: 24px;
  max-width: 520px;
}
.welcome-chip {
  background: var(--bg-secondary);
  border: 1px solid var(--border);
  border-radius: var(--radius-xl);
  padding: 9px 18px;
  font-size: 13px;
  color: var(--text-secondary);
  cursor: pointer;
  transition: var(--transition);
  white-space: nowrap;
}
.welcome-chip:hover {
  border-color: var(--accent);
  color: var(--accent);
  background: var(--accent-soft);
  transform: translateY(-1px);
}

/* Message Bubbles */
@keyframes fadeInUp {
  from { opacity: 0; transform: translateY(12px); }
  to { opacity: 1; transform: translateY(0); }
}
.message {
  display: flex;
  gap: 12px;
  margin-bottom: 20px;
  animation: fadeInUp 0.3s ease;
}
.message.user { flex-direction: row-reverse; }
.msg-avatar {
  width: 32px;
  height: 32px;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 16px;
  flex-shrink: 0;
  margin-top: 4px;
}
.message.user .msg-avatar {
  background: var(--accent-soft);
}
.message.assistant .msg-avatar {
  background: var(--green-soft);
}
.msg-content {
  max-width: 85%;
  min-width: 60px;
}
.msg-bubble {
  padding: 12px 16px;
  border-radius: var(--radius-md);
  font-size: 14px;
  line-height: 1.7;
  word-wrap: break-word;
  overflow-wrap: break-word;
}
.message.user .msg-bubble {
  background: var(--accent);
  color: white;
  border-radius: var(--radius-md) var(--radius-md) 4px var(--radius-md);
}
.message.assistant .msg-bubble {
  background: var(--bg-secondary);
  border: 1px solid var(--border);
  border-radius: var(--radius-md) var(--radius-md) var(--radius-md) 4px;
}
.msg-meta {
  font-size: 11px;
  color: var(--text-tertiary);
  margin-top: 4px;
  padding: 0 4px;
}
.message.user .msg-meta { text-align: right; }

/* Markdown inside messages */
.msg-bubble p { margin: 6px 0; }
.msg-bubble p:first-child { margin-top: 0; }
.msg-bubble p:last-child { margin-bottom: 0; }
.msg-bubble ul, .msg-bubble ol { margin: 6px 0 6px 20px; }
.msg-bubble li { margin: 2px 0; }
.msg-bubble h1, .msg-bubble h2, .msg-bubble h3, .msg-bubble h4 {
  margin: 14px 0 6px;
  color: var(--accent);
}
.msg-bubble h1:first-child, .msg-bubble h2:first-child, .msg-bubble h3:first-child { margin-top: 0; }
.msg-bubble a { color: var(--accent); text-decoration: underline; }
.msg-bubble blockquote {
  border-left: 3px solid var(--accent);
  padding-left: 12px;
  color: var(--text-secondary);
  margin: 8px 0;
}
.msg-bubble strong { font-weight: 600; }
.msg-bubble em { font-style: italic; }
.msg-bubble hr { border: none; border-top: 1px solid var(--border); margin: 12px 0; }
.msg-bubble table { border-collapse: collapse; margin: 8px 0; width: 100%; }
.msg-bubble th, .msg-bubble td { border: 1px solid var(--border); padding: 6px 10px; font-size: 13px; }
.msg-bubble th { background: var(--bg-tertiary); }

/* Code blocks */
.msg-bubble code {
  font-family: var(--font-code);
  font-size: 13px;
}
.msg-bubble :not(pre) > code {
  background: var(--bg-code);
  padding: 2px 6px;
  border-radius: 4px;
  font-size: 12px;
}
.msg-bubble pre {
  position: relative;
  margin: 10px 0;
  border-radius: var(--radius-sm);
  overflow: hidden;
  border: 1px solid var(--border);
}
.msg-bubble pre code {
  display: block;
  padding: 14px 16px;
  overflow-x: auto;
  background: var(--bg-code) !important;
  font-size: 13px;
  line-height: 1.5;
}
.code-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  background: var(--bg-tertiary);
  padding: 6px 12px;
  font-size: 11px;
  color: var(--text-tertiary);
  font-family: var(--font-code);
}
.copy-btn {
  background: none;
  border: none;
  color: var(--text-tertiary);
  cursor: pointer;
  font-size: 12px;
  padding: 2px 8px;
  border-radius: 4px;
  transition: var(--transition);
  font-family: var(--font-body);
}
.copy-btn:hover { background: var(--bg-hover); color: var(--text-primary); }

/* Typing Indicator */
.typing-indicator {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 4px 0;
}
.typing-indicator .dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--text-tertiary);
  animation: typingBounce 1.4s infinite ease-in-out;
}
.typing-indicator .dot:nth-child(2) { animation-delay: 0.2s; }
.typing-indicator .dot:nth-child(3) { animation-delay: 0.4s; }
@keyframes typingBounce {
  0%, 80%, 100% { transform: translateY(0); opacity: 0.4; }
  40% { transform: translateY(-6px); opacity: 1; }
}

/* ===== INPUT AREA ===== */
.input-area {
  padding: 16px 20px 20px;
  background: var(--bg-primary);
  border-top: 1px solid var(--border);
  flex-shrink: 0;
}
.input-container {
  max-width: 800px;
  margin: 0 auto;
  position: relative;
}
.input-box {
  display: flex;
  align-items: flex-end;
  background: var(--bg-input);
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  padding: 8px 8px 8px 16px;
  transition: var(--transition);
  box-shadow: var(--shadow);
}
.input-box:focus-within {
  border-color: var(--accent);
  box-shadow: 0 0 0 3px var(--accent-soft);
}
.input-box textarea {
  flex: 1;
  background: transparent;
  color: var(--text-primary);
  border: none;
  outline: none;
  font-size: 14px;
  font-family: var(--font-body);
  resize: none;
  min-height: 24px;
  max-height: 120px;
  line-height: 1.5;
  padding: 4px 0;
}
.input-box textarea::placeholder { color: var(--text-tertiary); }
.input-actions {
  display: flex;
  align-items: center;
  gap: 4px;
  margin-left: 8px;
}
.btn-send {
  width: 36px;
  height: 36px;
  background: var(--accent);
  color: white;
  border: none;
  border-radius: var(--radius-sm);
  cursor: pointer;
  transition: var(--transition);
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 16px;
  flex-shrink: 0;
}
.btn-send:hover { background: var(--accent-hover); transform: scale(1.05); }
.btn-send:disabled { background: var(--bg-tertiary); color: var(--text-tertiary); cursor: not-allowed; transform: none; }
.btn-stop {
  width: 36px;
  height: 36px;
  background: var(--red);
  color: white;
  border: none;
  border-radius: var(--radius-sm);
  cursor: pointer;
  transition: var(--transition);
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 14px;
  flex-shrink: 0;
}
.btn-stop:hover { background: #dc2626; }
.input-hint {
  font-size: 11px;
  color: var(--text-tertiary);
  text-align: center;
  margin-top: 6px;
}

/* ===== MOBILE OVERLAY ===== */
.sidebar-overlay {
  display: none;
  position: fixed;
  inset: 0;
  background: rgba(0,0,0,0.5);
  z-index: 90;
}
.sidebar-overlay.active { display: block; }

/* ===== ANIMATIONS ===== */
@keyframes fadeIn {
  from { opacity: 0; }
  to { opacity: 1; }
}

/* ===== RESPONSIVE ===== */
@media (max-width: 768px) {
  .sidebar {
    position: fixed;
    left: 0;
    top: 0;
    height: 100vh;
    z-index: 100;
  }
  .sidebar.collapsed { transform: translateX(-100%); }
  .topbar-burger { display: flex; }
  .messages { padding: 16px 12px 80px; }
  .input-area { padding: 10px 12px 14px; }
  .message { gap: 8px; }
  .msg-content { max-width: 90%; }
}
</style>
</head>
<body>

<!-- Sidebar Overlay (mobile) -->
<div class="sidebar-overlay" id="sidebarOverlay"></div>

<!-- Sidebar -->
<aside class="sidebar" id="sidebar">
  <div class="sidebar-header">
    <div class="app-logo">
      <div class="logo-icon">Q</div>
      <div>
        <span>Qwen Agent</span><br>
        <small>Local AI</small>
      </div>
    </div>
    <button class="sidebar-toggle-btn" id="sidebarCloseBtn" title="Close sidebar">&#x2715;</button>
  </div>

  <button class="new-chat-btn" id="newChatBtn">
    <span class="icon">&#x2795;</span> New Chat
  </button>

  <div class="conv-list" id="convList">
    <div class="conv-list-label">Conversations</div>
  </div>

  <!-- Model Selector -->
  <div class="model-section" id="modelSection">
    <div class="model-section-title">Model</div>
  </div>

  <!-- System Info -->
  <div class="system-panel" id="systemPanel">
    <div class="system-panel-title">System</div>
    <div class="sys-row"><span class="sys-label">GPU</span><span class="sys-value" id="sysGpu">--</span></div>
    <div class="sys-row"><span class="sys-label">VRAM</span><span class="sys-value" id="sysVram">--</span></div>
    <div class="sys-row"><span class="sys-label">RAM</span><span class="sys-value" id="sysRam">--</span></div>
    <div class="sys-row"><span class="sys-label">Model</span><span class="sys-value" id="sysModel">--</span></div>
    <div class="sys-row"><span class="sys-label">Uptime</span><span class="sys-value" id="sysUptime">--</span></div>
  </div>
</aside>

<!-- Main Area -->
<div class="main">
  <!-- Top Bar -->
  <div class="topbar">
    <div class="topbar-left">
      <button class="topbar-burger" id="burgerBtn" title="Open sidebar">&#x2630;</button>
      <span class="topbar-model" id="topbarModel">Qwen Agent</span>
      <span class="topbar-speed" id="topbarSpeed">0 tok/s</span>
    </div>
    <div class="topbar-right">
      <div class="connection-dot connecting" id="connDot"></div>
      <span class="connection-label" id="connLabel">Connecting</span>
      <button class="topbar-btn" id="exportBtn" title="Export conversation">&#x1F4BE; Export</button>
      <button class="topbar-btn" id="themeBtn" title="Toggle theme">&#x1F313;</button>
    </div>
  </div>

  <!-- Messages -->
  <div class="messages-wrapper" id="messagesWrapper">
    <div class="messages" id="messagesArea">
      <!-- Welcome screen injected by JS -->
    </div>
  </div>

  <!-- Input Area -->
  <div class="input-area">
    <div class="input-container">
      <div class="input-box" id="inputBox">
        <textarea id="chatInput" placeholder="Message Qwen Agent..." rows="1"></textarea>
        <div class="input-actions">
          <button class="btn-send" id="sendBtn" title="Send message">&#x27A4;</button>
        </div>
      </div>
      <div class="input-hint">Enter to send &middot; Shift+Enter for new line</div>
    </div>
  </div>
</div>

<script>
(function() {
  'use strict';

  // ===== MARKED CONFIG =====
  marked.setOptions({
    highlight: function(code, lang) {
      try {
        if (lang && hljs.getLanguage(lang)) {
          return hljs.highlight(code, { language: lang }).value;
        }
        return hljs.highlightAuto(code).value;
      } catch(e) { return code; }
    },
    breaks: true,
    gfm: true
  });

  // ===== DOM REFS =====
  var sidebar = document.getElementById('sidebar');
  var sidebarOverlay = document.getElementById('sidebarOverlay');
  var sidebarCloseBtn = document.getElementById('sidebarCloseBtn');
  var burgerBtn = document.getElementById('burgerBtn');
  var newChatBtn = document.getElementById('newChatBtn');
  var convListEl = document.getElementById('convList');
  var modelSection = document.getElementById('modelSection');
  var messagesWrapper = document.getElementById('messagesWrapper');
  var messagesArea = document.getElementById('messagesArea');
  var chatInput = document.getElementById('chatInput');
  var sendBtn = document.getElementById('sendBtn');
  var topbarModel = document.getElementById('topbarModel');
  var topbarSpeed = document.getElementById('topbarSpeed');
  var connDot = document.getElementById('connDot');
  var connLabel = document.getElementById('connLabel');
  var exportBtn = document.getElementById('exportBtn');
  var themeBtn = document.getElementById('themeBtn');

  // ===== STATE =====
  var ws = null;
  var isStreaming = false;
  var streamBuffer = '';
  var streamTokenCount = 0;
  var streamStartTime = 0;
  var speedInterval = null;
  var currentConvId = null;
  var conversations = {};
  var reconnectTimer = null;
  var sysInfoTimer = null;

  // ===== THEME =====
  function initTheme() {
    var saved = localStorage.getItem('qwen_theme') || 'dark';
    document.documentElement.setAttribute('data-theme', saved);
  }
  function toggleTheme() {
    var current = document.documentElement.getAttribute('data-theme') || 'dark';
    var next = current === 'dark' ? 'light' : 'dark';
    document.documentElement.setAttribute('data-theme', next);
    localStorage.setItem('qwen_theme', next);
  }
  themeBtn.addEventListener('click', toggleTheme);
  initTheme();

  // ===== SIDEBAR TOGGLE =====
  function openSidebar() {
    sidebar.classList.remove('collapsed');
    sidebarOverlay.classList.add('active');
  }
  function closeSidebar() {
    if (window.innerWidth <= 768) {
      sidebar.classList.add('collapsed');
      sidebarOverlay.classList.remove('active');
    }
  }
  burgerBtn.addEventListener('click', openSidebar);
  sidebarCloseBtn.addEventListener('click', function() {
    sidebar.classList.add('collapsed');
    sidebarOverlay.classList.remove('active');
  });
  sidebarOverlay.addEventListener('click', closeSidebar);
  // On mobile, start collapsed
  if (window.innerWidth <= 768) {
    sidebar.classList.add('collapsed');
  }

  // ===== CONVERSATIONS (localStorage) =====
  function loadConversations() {
    try {
      var raw = localStorage.getItem('qwen_conversations');
      if (raw) conversations = JSON.parse(raw);
    } catch(e) { conversations = {}; }
  }
  function saveConversations() {
    try {
      localStorage.setItem('qwen_conversations', JSON.stringify(conversations));
    } catch(e) {}
  }
  function generateId() {
    return 'conv_' + Date.now() + '_' + Math.random().toString(36).substr(2, 6);
  }
  function getConvTitle(conv) {
    if (conv.title) return conv.title;
    if (conv.messages && conv.messages.length > 0) {
      var first = conv.messages[0];
      if (first.role === 'user') return first.content.substring(0, 40) + (first.content.length > 40 ? '...' : '');
    }
    return 'New Chat';
  }

  function renderConvList() {
    var label = convListEl.querySelector('.conv-list-label');
    convListEl.innerHTML = '';
    if (label) convListEl.appendChild(label);
    else {
      label = document.createElement('div');
      label.className = 'conv-list-label';
      label.textContent = 'Conversations';
      convListEl.appendChild(label);
    }
    // Sort by last updated desc
    var ids = Object.keys(conversations).sort(function(a, b) {
      return (conversations[b].updated || 0) - (conversations[a].updated || 0);
    });
    ids.forEach(function(id) {
      var conv = conversations[id];
      var item = document.createElement('div');
      item.className = 'conv-item' + (id === currentConvId ? ' active' : '');
      var titleSpan = document.createElement('span');
      titleSpan.className = 'conv-title';
      titleSpan.textContent = getConvTitle(conv);
      item.appendChild(titleSpan);
      var delBtn = document.createElement('button');
      delBtn.className = 'conv-delete';
      delBtn.innerHTML = '&#x2715;';
      delBtn.title = 'Delete';
      delBtn.addEventListener('click', function(e) {
        e.stopPropagation();
        deleteConversation(id);
      });
      item.appendChild(delBtn);
      item.addEventListener('click', function() { switchConversation(id); });
      convListEl.appendChild(item);
    });
  }

  function newConversation() {
    var id = generateId();
    conversations[id] = { messages: [], updated: Date.now(), title: '' };
    currentConvId = id;
    saveConversations();
    renderConvList();
    renderMessages();
    // Clear server history
    fetch('/api/clear', { method: 'POST' });
    closeSidebar();
  }

  function switchConversation(id) {
    if (!conversations[id]) return;
    currentConvId = id;
    saveConversations();
    renderConvList();
    renderMessages();
    // Clear server history so it does not mix
    fetch('/api/clear', { method: 'POST' });
    closeSidebar();
  }

  function deleteConversation(id) {
    delete conversations[id];
    if (currentConvId === id) {
      var keys = Object.keys(conversations);
      if (keys.length > 0) {
        currentConvId = keys[0];
      } else {
        newConversation();
        return;
      }
    }
    saveConversations();
    renderConvList();
    renderMessages();
  }

  newChatBtn.addEventListener('click', function() { newConversation(); });

  // ===== RENDER MESSAGES =====
  function formatTime(ts) {
    if (!ts) return '';
    var d = new Date(ts);
    var h = d.getHours().toString().padStart(2, '0');
    var m = d.getMinutes().toString().padStart(2, '0');
    return h + ':' + m;
  }

  function renderMarkdown(text) {
    var html = marked.parse(text || '');
    // Wrap code blocks with header + copy button
    html = html.replace(/<pre><code class="language-(\w+)">/g, function(match, lang) {
      return '<div class="code-block-wrap"><div class="code-header"><span>' + lang + '</span><button class="copy-btn" onclick="window._copyCode(this)">Copy</button></div><pre><code class="language-' + lang + '">';
    });
    html = html.replace(/<pre><code>/g, function() {
      return '<div class="code-block-wrap"><div class="code-header"><span>code</span><button class="copy-btn" onclick="window._copyCode(this)">Copy</button></div><pre><code>';
    });
    // Close the wrapping div after </pre>
    html = html.replace(/<\/code><\/pre>/g, '</code></pre></div>');
    return html;
  }

  // Global copy function
  window._copyCode = function(btn) {
    var wrap = btn.closest('.code-block-wrap');
    if (!wrap) return;
    var codeEl = wrap.querySelector('code');
    if (!codeEl) return;
    var text = codeEl.textContent;
    navigator.clipboard.writeText(text).then(function() {
      btn.textContent = 'Copied!';
      setTimeout(function() { btn.textContent = 'Copy'; }, 2000);
    });
  };

  function renderMessages() {
    messagesArea.innerHTML = '';
    var conv = conversations[currentConvId];
    if (!conv || !conv.messages || conv.messages.length === 0) {
      showWelcomeScreen();
      return;
    }
    conv.messages.forEach(function(msg) {
      appendMessageBubble(msg.role, msg.content, msg.time, false);
    });
    scrollToBottom();
  }

  function showWelcomeScreen() {
    var chips = [
      'Write a Python hello world',
      'Create a responsive HTML page',
      'Explain Docker containers',
      'Write quicksort algorithm',
      'Build a REST API with FastAPI',
      'CSS flexbox cheat sheet'
    ];
    var html = '<div class="welcome-screen">';
    html += '<div class="welcome-logo">Q</div>';
    html += '<h2>Qwen <span class="accent">Agent</span></h2>';
    html += '<p>Local AI coding assistant</p>';
    html += '<p style="color:var(--text-tertiary);font-size:12px;margin-top:4px">Powered by GGUF models on your hardware</p>';
    html += '<div class="welcome-chips">';
    chips.forEach(function(chip) {
      html += '<div class="welcome-chip" data-chip="' + chip + '">' + chip + '</div>';
    });
    html += '</div></div>';
    messagesArea.innerHTML = html;
    // Bind chip clicks
    messagesArea.querySelectorAll('.welcome-chip').forEach(function(el) {
      el.addEventListener('click', function() {
        chatInput.value = el.getAttribute('data-chip');
        sendMessage();
      });
    });
  }

  function appendMessageBubble(role, content, timestamp, animate) {
    var msg = document.createElement('div');
    msg.className = 'message ' + role;
    if (animate !== false) msg.style.animation = 'fadeInUp 0.3s ease';

    var avatar = document.createElement('div');
    avatar.className = 'msg-avatar';
    avatar.textContent = role === 'user' ? '\uD83E\uDDD1' : '\uD83E\uDD16';

    var contentDiv = document.createElement('div');
    contentDiv.className = 'msg-content';

    var bubble = document.createElement('div');
    bubble.className = 'msg-bubble';
    if (role === 'user') {
      bubble.textContent = content;
    } else {
      bubble.innerHTML = renderMarkdown(content);
      bubble.querySelectorAll('pre code').forEach(function(block) {
        hljs.highlightElement(block);
      });
    }

    var meta = document.createElement('div');
    meta.className = 'msg-meta';
    meta.textContent = formatTime(timestamp || Date.now());

    contentDiv.appendChild(bubble);
    contentDiv.appendChild(meta);
    msg.appendChild(avatar);
    msg.appendChild(contentDiv);
    messagesArea.appendChild(msg);
    return bubble;
  }

  function scrollToBottom() {
    requestAnimationFrame(function() {
      messagesWrapper.scrollTop = messagesWrapper.scrollHeight;
    });
  }

  // ===== WEBSOCKET =====
  function connect() {
    var protocol = location.protocol === 'https:' ? 'wss:' : 'ws:';
    ws = new WebSocket(protocol + '//' + location.host + '/ws/chat');

    ws.onopen = function() {
      setConnectionStatus('connected');
      loadModels();
      loadSystemInfo();
    };
    ws.onclose = function() {
      setConnectionStatus('disconnected');
      if (reconnectTimer) clearTimeout(reconnectTimer);
      reconnectTimer = setTimeout(connect, 3000);
    };
    ws.onerror = function() {
      setConnectionStatus('disconnected');
    };
    ws.onmessage = function(e) {
      var data = JSON.parse(e.data);
      if (data.type === 'token') {
        onToken(data.content);
      } else if (data.type === 'done') {
        onDone(data.full);
      } else if (data.type === 'cancelled') {
        onDone(data.full);
      } else if (data.type === 'error') {
        onError(data.content);
      }
    };
  }

  function setConnectionStatus(status) {
    connDot.className = 'connection-dot';
    if (status === 'connected') {
      connDot.classList.add(''); // default green
      connLabel.textContent = 'Connected';
    } else if (status === 'disconnected') {
      connDot.classList.add('disconnected');
      connLabel.textContent = 'Disconnected';
    } else {
      connDot.classList.add('connecting');
      connLabel.textContent = 'Connecting';
    }
  }

  // ===== SEND MESSAGE =====
  function sendMessage() {
    var text = chatInput.value.trim();
    if (!text || isStreaming || !ws || ws.readyState !== WebSocket.OPEN) return;

    // Remove welcome screen
    var welcome = messagesArea.querySelector('.welcome-screen');
    if (welcome) welcome.remove();

    // Save user msg
    var conv = conversations[currentConvId];
    if (!conv) return;
    var userMsg = { role: 'user', content: text, time: Date.now() };
    conv.messages.push(userMsg);
    conv.updated = Date.now();
    if (!conv.title && text.length > 0) {
      conv.title = text.substring(0, 40) + (text.length > 40 ? '...' : '');
    }
    saveConversations();
    renderConvList();

    // Render user bubble
    appendMessageBubble('user', text, userMsg.time, true);

    // Create assistant placeholder
    var assistantMsg = document.createElement('div');
    assistantMsg.className = 'message assistant';
    assistantMsg.id = 'streamingMsg';

    var avatar = document.createElement('div');
    avatar.className = 'msg-avatar';
    avatar.textContent = '\uD83E\uDD16';

    var contentDiv = document.createElement('div');
    contentDiv.className = 'msg-content';

    var bubble = document.createElement('div');
    bubble.className = 'msg-bubble';
    bubble.id = 'streamingBubble';
    bubble.innerHTML = '<div class="typing-indicator"><div class="dot"></div><div class="dot"></div><div class="dot"></div></div>';

    contentDiv.appendChild(bubble);
    assistantMsg.appendChild(avatar);
    assistantMsg.appendChild(contentDiv);
    messagesArea.appendChild(assistantMsg);
    scrollToBottom();

    // Send via WS
    ws.send(JSON.stringify({ message: text }));
    chatInput.value = '';
    chatInput.style.height = '24px';
    autoResize();

    // Start streaming state
    isStreaming = true;
    streamBuffer = '';
    streamTokenCount = 0;
    streamStartTime = performance.now();
    updateSendButton();
    startSpeedIndicator();
  }

  function updateSendButton() {
    var actions = document.querySelector('.input-actions');
    if (isStreaming) {
      actions.innerHTML = '<button class="btn-stop" id="stopBtn" title="Stop generating">&#x25A0;</button>';
      document.getElementById('stopBtn').addEventListener('click', stopGeneration);
    } else {
      actions.innerHTML = '<button class="btn-send" id="sendBtn" title="Send message">&#x27A4;</button>';
      document.getElementById('sendBtn').addEventListener('click', sendMessage);
    }
  }

  function stopGeneration() {
    fetch('/api/cancel', { method: 'POST' });
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ type: 'cancel' }));
    }
  }

  // ===== TOKEN SPEED =====
  function startSpeedIndicator() {
    topbarSpeed.classList.add('visible');
    if (speedInterval) clearInterval(speedInterval);
    speedInterval = setInterval(function() {
      if (!isStreaming) {
        clearInterval(speedInterval);
        speedInterval = null;
        setTimeout(function() { topbarSpeed.classList.remove('visible'); }, 3000);
        return;
      }
      var elapsed = (performance.now() - streamStartTime) / 1000;
      var tps = elapsed > 0 ? (streamTokenCount / elapsed).toFixed(1) : '0';
      topbarSpeed.textContent = tps + ' tok/s';
    }, 200);
  }

  // ===== STREAM HANDLERS =====
  function onToken(token) {
    streamBuffer += token;
    streamTokenCount++;
    var bubble = document.getElementById('streamingBubble');
    if (bubble) {
      bubble.innerHTML = renderMarkdown(streamBuffer);
      bubble.querySelectorAll('pre code').forEach(function(block) {
        hljs.highlightElement(block);
      });
      scrollToBottom();
    }
  }

  function onDone(fullText) {
    var bubble = document.getElementById('streamingBubble');
    var msgEl = document.getElementById('streamingMsg');
    if (bubble) {
      bubble.removeAttribute('id');
      bubble.innerHTML = renderMarkdown(streamBuffer || fullText || '');
      bubble.querySelectorAll('pre code').forEach(function(block) {
        hljs.highlightElement(block);
      });
      // Add meta time
      var meta = document.createElement('div');
      meta.className = 'msg-meta';
      meta.textContent = formatTime(Date.now());
      if (bubble.parentElement) bubble.parentElement.appendChild(meta);
    }
    if (msgEl) msgEl.removeAttribute('id');

    // Save assistant msg
    var conv = conversations[currentConvId];
    if (conv) {
      conv.messages.push({ role: 'assistant', content: streamBuffer || fullText || '', time: Date.now() });
      conv.updated = Date.now();
      saveConversations();
    }

    // Final speed
    var elapsed = (performance.now() - streamStartTime) / 1000;
    var tps = elapsed > 0 ? (streamTokenCount / elapsed).toFixed(1) : '0';
    topbarSpeed.textContent = tps + ' tok/s (done)';

    streamBuffer = '';
    streamTokenCount = 0;
    isStreaming = false;
    updateSendButton();
    scrollToBottom();
    chatInput.focus();
  }

  function onError(errMsg) {
    var bubble = document.getElementById('streamingBubble');
    var msgEl = document.getElementById('streamingMsg');
    if (bubble) {
      bubble.removeAttribute('id');
      bubble.innerHTML = '<span style="color:var(--red)">Error: ' + errMsg + '</span>';
    }
    if (msgEl) msgEl.removeAttribute('id');
    streamBuffer = '';
    streamTokenCount = 0;
    isStreaming = false;
    updateSendButton();
    topbarSpeed.classList.remove('visible');
  }

  // ===== INPUT HANDLING =====
  chatInput.addEventListener('keydown', function(e) {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      sendMessage();
    }
  });

  function autoResize() {
    chatInput.style.height = '24px';
    var newH = Math.min(chatInput.scrollHeight, 120);
    chatInput.style.height = newH + 'px';
  }
  chatInput.addEventListener('input', autoResize);
  sendBtn.addEventListener('click', sendMessage);

  // ===== MODELS =====
  function loadModels() {
    fetch('/api/models').then(function(r) { return r.json(); }).then(function(data) {
      var html = '<div class="model-section-title">Model</div>';
      data.models.forEach(function(m) {
        var cls = 'model-option';
        if (m.active) cls += ' active';
        if (!m.available) cls += ' unavailable';
        var checked = m.active ? ' checked' : '';
        var disabled = !m.available ? ' disabled' : '';
        html += '<label class="' + cls + '">';
        html += '<input type="radio" name="model" value="' + m.key + '"' + checked + disabled + '>';
        html += '<div><div class="model-label">' + m.desc + '</div>';
        html += '<div class="model-desc">' + m.key.toUpperCase() + ' - GPU:' + (m.gpu_layers || '?') + ' CTX:' + (m.ctx || '?') + '</div>';
        html += '</div></label>';
      });
      modelSection.innerHTML = html;
      // Bind
      modelSection.querySelectorAll('input[name="model"]').forEach(function(radio) {
        radio.addEventListener('change', function() {
          switchModel(radio.value);
        });
      });
      // Update topbar
      if (data.current) {
        var cfg = data.models.find(function(m) { return m.key === data.current; });
        topbarModel.textContent = cfg ? cfg.desc : data.current.toUpperCase();
      }
    }).catch(function() {
      setTimeout(loadModels, 2000);
    });
  }

  function switchModel(key) {
    setConnectionStatus('connecting');
    topbarModel.textContent = 'Switching model...';
    fetch('/api/model/' + key, { method: 'POST' }).then(function(r) { return r.json(); }).then(function(data) {
      if (data.ok) {
        setConnectionStatus('connected');
        loadModels();
        loadSystemInfo();
      } else {
        setConnectionStatus('disconnected');
        topbarModel.textContent = 'Switch failed';
      }
    }).catch(function() {
      setConnectionStatus('disconnected');
    });
  }

  // ===== SYSTEM INFO =====
  function loadSystemInfo() {
    fetch('/api/system').then(function(r) { return r.json(); }).then(function(data) {
      document.getElementById('sysGpu').textContent = data.gpu ? data.gpu.name : 'N/A';
      document.getElementById('sysVram').textContent = data.gpu ? (data.gpu.vram_used_mb + '/' + data.gpu.vram_total_mb + ' MB') : 'N/A';
      document.getElementById('sysRam').textContent = data.ram ? (data.ram.used_gb + '/' + data.ram.total_gb + ' GB (' + data.ram.percent + '%)') : 'N/A';
      document.getElementById('sysModel').textContent = data.model_desc || data.current_model || 'N/A';
      document.getElementById('sysUptime').textContent = data.uptime || 'N/A';
    }).catch(function() {});
  }
  // Refresh system info periodically
  sysInfoTimer = setInterval(loadSystemInfo, 30000);

  // ===== EXPORT =====
  exportBtn.addEventListener('click', function() {
    var conv = conversations[currentConvId];
    if (!conv || !conv.messages || conv.messages.length === 0) return;
    var md = '# Qwen Agent Conversation\n\n';
    md += 'Exported: ' + new Date().toLocaleString() + '\n\n---\n\n';
    conv.messages.forEach(function(msg) {
      if (msg.role === 'user') {
        md += '## User\n\n' + msg.content + '\n\n';
      } else if (msg.role === 'assistant') {
        md += '## Assistant\n\n' + msg.content + '\n\n';
      }
      md += '---\n\n';
    });
    var blob = new Blob([md], { type: 'text/markdown' });
    var url = URL.createObjectURL(blob);
    var a = document.createElement('a');
    a.href = url;
    a.download = 'qwen-chat-' + new Date().toISOString().slice(0, 10) + '.md';
    a.click();
    URL.revokeObjectURL(url);
  });

  // ===== INIT =====
  loadConversations();
  if (Object.keys(conversations).length === 0) {
    newConversation();
  } else {
    // Load most recent
    var ids = Object.keys(conversations).sort(function(a, b) {
      return (conversations[b].updated || 0) - (conversations[a].updated || 0);
    });
    currentConvId = ids[0];
    renderConvList();
    renderMessages();
  }
  connect();
  // Load models and system info immediately (don't wait for WebSocket)
  loadModels();
  loadSystemInfo();
  chatInput.focus();

})();
</script>
</body>
</html>"""

# === STARTUP ===
if __name__ == "__main__":
    print("=" * 50)
    print("  Qwen Agent Web UI")
    print("=" * 50)

    # Find best available model
    for key in ['14b', '7b', '32b']:
        path = os.path.join(MODELS_DIR, MODEL_CONFIGS[key]['file'])
        if os.path.exists(path):
            load_llm(key)
            break

    if llm is None:
        print("  ERROR: No model found!")
        sys.exit(1)

    # Auto-open browser after 2 seconds
    threading.Timer(2.0, lambda: webbrowser.open("http://localhost:8080")).start()

    print("")
    print("  Open http://localhost:8080 in browser")
    print("  Press Ctrl+C to stop")
    print("")

    uvicorn.run(app, host="127.0.0.1", port=8080, log_level="warning")
