# Implementation Plan — CortexAI v2.0 (Full Refactor & Upgrade)
# Updated with Claude Opus 4.6 Review Feedback

[Overview]
Tái cấu trúc toàn bộ project Qwen Agent thành kiến trúc module rõ ràng, thêm Brain v2.0 (GBNF Grammar với fallback, ReAct pattern, structured output), Web UI v2.0 (Agent Mode panel, code execution, file manager), Computer Control (Browser automation nâng cao), và Performance optimization (speculative decoding optional, KV cache quantization, smart context compression).

## Phân tích hiện trạng

### Vấn đề kiến trúc hiện tại:
1. **Monolithic files**: qwen_agent.py (~700 lines), web_ui.py (~1000+ lines HTML embedded), assistant_tools.py (~600 lines) - tất cả logic dồn vào file đơn
2. **Duplicate code**: MODEL_CONFIGS, model loading, system prompt - duplicate giữa qwen_agent.py và web_ui.py
3. **No module structure**: Tất cả file nằm ở root, không có package structure
4. **HTML embedded as string**: web_ui.py chứa ~800 lines HTML/CSS/JS trong biến string Python
5. **No typing**: Thiếu type hints, không có data models rõ ràng
6. **Weak error handling**: Nhiều bare except, không có proper error propagation
7. **Brain module basic**: Chỉ regex-based intent detection, retry đơn giản, không có GBNF/structured output
8. **No ReAct loop**: Agent không có proper reasoning-action-observation loop
9. **Context management primitive**: Simple truncation, không có smart compression
10. **Web UI thiếu Agent Mode**: Chỉ có chat, không có terminal/file manager/code execution panel
11. **Browser automation risky**: Kills ALL Chrome processes, no graceful handling
12. **No parallel tool execution**: Tools chạy tuần tự
13. **No config file**: Hardcode paths everywhere
14. **No logging system**: Chỉ print(), không structured logging
15. **No graceful shutdown**: Ctrl+C không cleanup properly
16. **No error recovery**: Model crash giữa chừng = mất hết progress

### Hardware constraints:
- GTX 1660 SUPER 6GB VRAM
- 32GB RAM
- Python 3.11.7
- Models: 7B (full GPU), 14B (hybrid GPU+CPU), 32B (mostly CPU)
- Draft model 0.5B available for speculative decoding

---

[Types]
Định nghĩa hệ thống types/models mới dùng Pydantic cho toàn bộ project.

### Core Data Models (cortex/models.py):

```python
from pydantic import BaseModel, Field
from enum import Enum
from typing import Optional, Any
from datetime import datetime

# === Enums ===
class ModelSize(str, Enum):
    SMALL = "7b"
    MEDIUM_CODER = "14b"
    MEDIUM_CHAT = "14b-chat"
    LARGE = "32b"
    DRAFT = "0.5b"

class ToolName(str, Enum):
    CREATE_FILE = "create_file"
    READ_FILE = "read_file"
    RUN_FILE = "run_file"
    RUN_COMMAND = "run_command"
    DELETE_FILE = "delete_file"
    LIST_DIR = "list_dir"
    OPEN_FILE = "open_file"
    WEB_SEARCH = "web_search"
    FETCH_URL = "fetch_url"
    CALCULATE = "calculate"
    CALL_API = "call_api"
    DB_QUERY = "db_query"
    RAG_SEARCH = "rag_search"
    RAG_ADD = "rag_add"
    PIP_INSTALL = "pip_install"
    SCREENSHOT = "screenshot"
    CLIPBOARD_READ = "clipboard_read"
    CLIPBOARD_WRITE = "clipboard_write"
    SYSTEM_INFO = "system_info"
    MEMORY_SAVE = "memory_save"
    BROWSE_NEWS = "browse_news"
    BROWSE_YOUTUBE = "browse_youtube"
    BROWSE_TRENDS = "browse_trends"

class Intent(str, Enum):
    CREATE_CODE = "create_code"
    DEBUG = "debug"
    RESEARCH = "research"
    EXPLAIN = "explain"
    FILE_OP = "file_op"
    SYSTEM = "system"
    CREATIVE = "creative"
    PLANNING = "planning"
    MULTI_STEP = "multi_step"
    CHAT = "chat"
    ASSISTANT = "assistant"

class Complexity(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"

class AgentState(str, Enum):
    IDLE = "idle"
    THINKING = "thinking"
    PLANNING = "planning"
    EXECUTING = "executing"
    OBSERVING = "observing"
    ERROR = "error"
    DONE = "done"

# === Tool Models ===
class ToolCall(BaseModel):
    """A single tool invocation"""
    tool: ToolName
    args: dict[str, Any] = {}
    
class ToolResult(BaseModel):
    """Result from executing a tool"""
    tool: ToolName
    success: bool
    output: str
    error: Optional[str] = None
    execution_time_ms: int = 0

# === ReAct Models ===
class ThoughtStep(BaseModel):
    """A single thought in the ReAct loop"""
    thought: str
    action: Optional[ToolCall] = None
    observation: Optional[str] = None

class ReActTrace(BaseModel):
    """Full trace of a ReAct reasoning chain"""
    steps: list[ThoughtStep] = []
    final_answer: str = ""
    total_steps: int = 0
    
# === Intent Analysis ===
class IntentAnalysis(BaseModel):
    intent: Intent
    complexity: Complexity
    strategy: str
    confidence: float = 0.0
    detected_tools: list[ToolName] = []
    detected_entities: dict[str, str] = {}

# === Model Config ===
class ModelConfig(BaseModel):
    key: ModelSize
    file: str
    gpu_layers: int
    n_ctx: int
    n_threads: int
    n_batch: int = 512
    desc: str
    size_gb: float = 0.0
    is_draft: bool = False

# === Message Models ===
class ChatMessage(BaseModel):
    role: str  # system, user, assistant
    content: str
    timestamp: Optional[datetime] = None
    metadata: Optional[dict] = None

class Conversation(BaseModel):
    id: str
    title: str = ""
    messages: list[ChatMessage] = []
    created_at: datetime = Field(default_factory=datetime.now)
    updated_at: datetime = Field(default_factory=datetime.now)
    model_used: Optional[ModelSize] = None

# === Agent Event (for WebSocket streaming) ===
class AgentEvent(BaseModel):
    """Event sent from agent to UI via WebSocket"""
    type: str  # token, thought, action, observation, done, error, state_change
    content: str = ""
    data: Optional[dict] = None
    state: Optional[AgentState] = None
    timestamp: datetime = Field(default_factory=datetime.now)

# === Config ===
class AppConfig(BaseModel):
    models_dir: str = r"C:\Users\PC Gaming\qwen-coder\models"
    workspace_dir: str = r"C:\Users\PC Gaming\qwen-coder\workspace"
    agent_dir: str = r"C:\Users\PC Gaming\qwen-coder"
    memory_file: str = "MEMORY.md"
    claude_file: str = "CLAUDE.md"
    db_path: str = "workspace/agent_memory.db"
    rag_dir: str = "workspace/rag_docs"
    max_context_tokens: int = 3000
    max_retries: int = 3
    default_model: ModelSize = ModelSize.SMALL
    web_port: int = 8080
    speculative_decoding: bool = False  # Opt-in, experimental
    draft_model: Optional[ModelSize] = ModelSize.DRAFT
    use_grammar: bool = True  # GBNF grammar, fallback to regex if fails
    log_level: str = "INFO"
    log_file: str = "cortex.log"
    log_max_size_mb: int = 10
    auto_save_interval_sec: int = 300  # Auto-save conversation every 5 min
    chrome_profile: str = "Profile 1"  # Chrome profile to copy cookies from
    language: str = "auto"  # auto, vi, en
```

---

[Files]
Tái cấu trúc từ flat files thành proper Python package.

### Cấu trúc mới:

```
c:\Users\PC Gaming\qwen-coder\
├── cortex/                          # Main package
│   ├── __init__.py                  # Package init, version, logging setup
│   ├── models.py                    # Pydantic models (types above)
│   ├── config.py                    # AppConfig, MODEL_CONFIGS, paths, config.yaml loader
│   ├── logger.py                    # NEW: Structured logging (file + console, rotation)
│   │
│   ├── llm/                         # LLM management
│   │   ├── __init__.py
│   │   ├── loader.py                # Model loading, GPU auto-detect, graceful unload
│   │   ├── grammar.py               # GBNF Grammar (simplified for 7B, with fallback)
│   │   └── speculative.py           # Speculative decoding (experimental, opt-in)
│   │
│   ├── brain/                       # Brain v2.0 - Intelligence layer
│   │   ├── __init__.py
│   │   ├── intent.py                # Intent analysis (upgraded + entity extraction)
│   │   ├── react.py                 # ReAct loop (Reasoning + Acting) — KEY MODULE
│   │   ├── planner.py               # Task decomposition & planning
│   │   ├── validator.py             # Output validation & self-correction
│   │   └── context.py              # Smart context management & compression — KEY MODULE
│   │
│   ├── tools/                       # Tool system
│   │   ├── __init__.py
│   │   ├── registry.py              # Tool registry & dispatcher (with parallel execution)
│   │   ├── file_tools.py            # File CRUD operations
│   │   ├── code_tools.py            # Code execution, debug
│   │   ├── web_tools.py             # Web search, fetch URL, API calls
│   │   ├── db_tools.py              # Database operations
│   │   ├── rag_tools.py             # RAG: add docs, search
│   │   ├── system_tools.py          # System info, clipboard, screenshot, pip
│   │   └── browser_tools.py         # Browser automation (safe, no kill Chrome)
│   │
│   ├── engine/                      # DeerFlow engine (upgraded)
│   │   ├── __init__.py
│   │   ├── skills.py                # Skill loading & matching
│   │   ├── middleware.py            # Middleware chain + ReActMiddleware + GrammarMiddleware
│   │   └── memory.py                # Memory management (MEMORY.md, auto-extract)
│   │
│   ├── ui/                          # Web UI v2.0
│   │   ├── __init__.py
│   │   ├── app.py                   # FastAPI app, routes, WebSocket (chat + agent)
│   │   └── static/                  # Static assets (extracted from embedded string)
│   │       ├── index.html           # Main HTML (rewritten with Agent Mode)
│   │       ├── styles.css           # All CSS (dark/light theme)
│   │       ├── app.js               # Main JS logic (chat, WebSocket, state)
│   │       ├── agent-panel.js       # Agent Mode panel (terminal, files, thought viewer)
│   │       └── markdown-renderer.js # Markdown + code highlighting
│   │
│   └── cli/                         # CLI interface
│       ├── __init__.py
│       ├── agent.py                 # Agent CLI (replaces qwen_agent.py)
│       └── chat.py                  # Simple chat CLI (replaces qwen_chat.py)
│
├── skills/                          # Skill definitions (keep as-is, improved)
│   └── *.md                         # 14 skill files
│
├── models/                          # GGUF model files (gitignored)
├── workspace/                       # Agent workspace (gitignored)
├── logs/                            # NEW: Log directory (gitignored)
│
├── config.yaml                      # NEW: User-editable config file
├── requirements.txt                 # NEW: proper dependencies
├── setup.py                         # NEW: package setup
│
├── run_agent.bat                    # Updated → python -m cortex.cli.agent
├── run_chat.bat                     # Updated → python -m cortex.cli.chat
├── run_web.bat                      # Updated → python -m cortex.ui.app
│
├── CLAUDE.md                        # User rules (keep)
├── MEMORY.md                        # Persistent memory (keep)
├── APP_DESIGN.md                    # Design doc (update)
├── implementation_plan.md           # This file
├── .gitignore                       # Update (add logs/, cortex.log)
│
├── tests/                           # NEW: test suite
│   ├── test_intent.py
│   ├── test_tools.py
│   ├── test_react.py
│   ├── test_context.py
│   └── test_grammar.py
│
└── # OLD files to REMOVE after migration verified:
    # qwen_agent.py → cortex/cli/agent.py
    # qwen_chat.py → cortex/cli/chat.py
    # web_ui.py → cortex/ui/app.py + cortex/ui/static/*
    # brain.py → cortex/brain/*
    # engine.py → cortex/engine/*
    # assistant_tools.py → cortex/tools/browser_tools.py
    # benchmark.py → tests/benchmark.py
    # test_model.py → tests/test_model.py
    # test_youtube.py → tests/test_youtube.py
```

### NEW Files:
| File | Purpose |
|------|---------|
| config.yaml | User-editable config (paths, preferences, chrome profile) |
| cortex/logger.py | Structured logging with rotation |
| cortex/llm/grammar.py | GBNF grammar with simplified version for 7B |
| cortex/llm/speculative.py | Experimental speculative decoding |
| cortex/brain/react.py | ReAct agent loop |
| cortex/brain/context.py | Smart context manager |
| cortex/tools/registry.py | Central tool registry with parallel exec |
| cortex/ui/static/* | Extracted HTML/CSS/JS |
| cortex/ui/static/agent-panel.js | Agent Mode UI panel |

### File mapping (old → new):
| Old File | New Location | Changes |
|----------|-------------|---------|
| qwen_agent.py | cortex/cli/agent.py | Split into modules, keep CLI logic only |
| qwen_chat.py | cortex/cli/chat.py | Simplified, uses cortex.llm.loader |
| web_ui.py | cortex/ui/app.py + static/* | Extract HTML/CSS/JS to separate files |
| brain.py | cortex/brain/* | Split into intent, react, planner, validator, context |
| engine.py | cortex/engine/* | Split into skills, middleware, memory |
| assistant_tools.py | cortex/tools/browser_tools.py | Refactor browser helpers |
| benchmark.py | tests/benchmark.py | Move to tests |
| test_model.py | tests/test_model.py | Move to tests |
| test_youtube.py | tests/test_youtube.py | Move to tests |

---

[Functions]
Chi tiết các function mới và function cần sửa đổi.

### NEW Core Functions:

#### cortex/logger.py (NEW)
```
setup_logging(config: AppConfig) -> logging.Logger  # Setup file+console logging with rotation
get_logger(name: str) -> logging.Logger              # Get named logger
```

#### cortex/config.py
```
load_config(config_path: str = "config.yaml") -> AppConfig  # Load from YAML, fallback defaults
save_config(config: AppConfig, path: str)                    # Save config
get_model_configs() -> dict[str, ModelConfig]                # All MODEL_CONFIGS in one place
resolve_path(filename: str, config: AppConfig) -> str        # Safe path resolution
is_safe_path(path: str, config: AppConfig) -> bool|str       # Security check
```

#### cortex/llm/loader.py
```
auto_gpu_layers(model_size_gb: float, vram_gb: float = None) -> int  # Auto GPU layers
load_model(model_key: ModelSize, config: AppConfig) -> Llama          # Unified model loader
unload_model(llm) -> None                                             # Clean unload with gc
get_available_models(config: AppConfig) -> list[ModelConfig]          # List available models
```

#### cortex/llm/grammar.py
```
get_react_grammar_simple() -> str       # Simplified GBNF for 7B models
get_react_grammar_full() -> str         # Full GBNF for 14B+ models
get_tool_call_grammar() -> str          # GBNF for structured tool calls
create_grammar(grammar_str: str) -> LlamaGrammar | None  # Create grammar, None on failure
try_grammar_or_fallback(llm, messages, grammar, max_tokens) -> str  # Try grammar, fallback to free generation
```

**GBNF Grammar — Simplified version for 7B:**
```gbnf
# Simple version: just ensure output has THINK and ACTION/ANSWER tags
root ::= thought (action | answer)
thought ::= "<THINK>" text "</THINK>" ws
action ::= "<ACTION>" text "</ACTION>" ws  
answer ::= "<ANSWER>" text "</ANSWER>" ws
text ::= [^<]+
ws ::= [ \t\n]*
```

**Fallback strategy:**
1. Try with GBNF grammar
2. If grammar produces garbage → retry without grammar
3. Parse output with regex (backward compatible with [TAG:args] format)
4. If regex fails too → treat as plain chat response

#### cortex/llm/speculative.py (EXPERIMENTAL)
```
load_draft_model(config: AppConfig) -> Llama | None    # Load 0.5B draft, None on fail
speculative_generate(                                   # Generate with draft+main
    main_llm, draft_llm, messages, 
    max_tokens, draft_ahead=8
) -> Generator[str, None, None]
# NOTE: llama-cpp-python 0.3.4 support is limited
# This is opt-in via config.speculative_decoding = True
```

#### cortex/brain/intent.py
```
analyze_intent(user_input: str) -> IntentAnalysis    # Enhanced intent analysis
extract_entities(user_input: str) -> dict            # Extract filenames, URLs, numbers, etc.
detect_language(text: str) -> str                     # "vi" or "en" detection
remove_accents(text: str) -> str                     # Vietnamese accent removal
```

#### cortex/brain/react.py — **KEY MODULE**
```
class ReActAgent:
    """ReAct (Reasoning + Acting) agent loop"""
    
    def __init__(self, llm, tool_registry, config, context_manager):
        self.llm = llm
        self.tools = tool_registry  # Only outputs ToolCall, registry executes
        self.config = config
        self.context = context_manager
        self.grammar = None  # Loaded lazily, optional
    
    def run(self, user_input, history, callbacks=None) -> ReActTrace:
        """
        Main ReAct loop:
        1. THINK: Reason about what to do
        2. ACT: Output a ToolCall (registry executes it)
        3. OBSERVE: See the result
        4. Repeat until done or max_steps reached
        5. ANSWER: Final response
        
        callbacks: dict with on_thought, on_action, on_observation, on_token, on_done
        For simple queries (chat), skips loop → direct answer
        """
    
    def run_streaming(self, user_input, history) -> Generator[AgentEvent, None, None]:
        """Streaming version for WebSocket — yields AgentEvent objects"""
    
    def _build_react_prompt(self, history, trace, tool_descriptions) -> list[dict]:
        """Build prompt with ReAct examples and current trace"""
    
    def _parse_react_output(self, text) -> ThoughtStep:
        """Parse LLM output into structured ThoughtStep
        Strategy: Try regex for <THINK>/<ACTION>/<ANSWER> tags
        Fallback: Try old [TAG:args] format
        Fallback: Treat as plain answer
        """
    
    def _should_continue(self, trace, max_steps=5) -> bool:
        """Check if loop should continue"""
    
    def _build_react_examples(self) -> str:
        """Few-shot examples for ReAct format"""
```

**ReAct Prompt Format:**
```
You are an AI agent. For each request, follow this loop:

<THINK>reason about what to do</THINK>
<ACTION>tool_name(arg1="value1", arg2="value2")</ACTION>

After seeing the observation, think again:
<THINK>evaluate result, decide next step</THINK>
<ACTION>next_tool(...)</ACTION>

When done:
<THINK>task complete, summarize</THINK>
<ANSWER>final response to user</ANSWER>

Example:
User: tao file hello.py

<THINK>User wants a Python file that prints hello. I'll create it and run it.</THINK>
<ACTION>create_file(filename="hello.py", content="print('Hello World!')")</ACTION>

[Observation: File created: hello.py]

<THINK>File created. Now run it to verify.</THINK>
<ACTION>run_file(filename="hello.py")</ACTION>

[Observation: Output: Hello World! Exit: 0]

<THINK>File works correctly. Task complete.</THINK>
<ANSWER>Đã tạo và chạy thành công file hello.py!</ANSWER>
```

#### cortex/brain/planner.py
```
decompose_task(user_input: str, intent: IntentAnalysis, llm) -> list[str]  # Break into steps
create_execution_plan(steps: list[str], available_tools: list[str]) -> list[dict]  # Map steps to tools
```

#### cortex/brain/validator.py
```
validate_output(response: str, intent: IntentAnalysis) -> tuple[bool, list[str]]
build_correction_prompt(issues: list[str], original_response: str, user_input: str) -> str
check_code_syntax(code: str, lang: str) -> tuple[bool, str]  # Syntax check before file create
```

#### cortex/brain/context.py — **KEY MODULE**
```
class ContextManager:
    """Smart context window management"""
    
    def __init__(self, max_tokens: int = 3000, llm=None):
        self.max_tokens = max_tokens
        self.llm = llm
    
    def count_tokens(self, text: str) -> int:
        """Accurate token counting using llm.tokenize() if available, else heuristic"""
    
    def compress(self, messages: list[dict], keep_last: int = 4) -> list[dict]:
        """
        Smart compression (triggered at 70% capacity):
        1. Keep system prompt intact
        2. Keep last N messages intact
        3. Extract key facts from old messages (files created, errors, decisions)
        4. Summarize middle messages using LLM (or simple extraction)
        5. Return compressed message list
        """
    
    def inject_context(self, messages: list[dict], skill_prompt: str = "",
                       memory: str = "", rules: str = "") -> list[dict]:
        """Build final message list with all context injected efficiently
        Budget allocation:
        - System prompt: ~200 tokens
        - Rules (CLAUDE.md): ~100 tokens  
        - Memory (MEMORY.md): ~150 tokens
        - Skill prompt: ~100 tokens
        - History: remaining tokens
        """
    
    def estimate_remaining(self, messages: list[dict]) -> int:
        """How many tokens left for generation"""
    
    def get_important_facts(self, messages: list[dict]) -> list[str]:
        """Extract: files created/edited, errors encountered, user preferences, key decisions"""
```

#### cortex/tools/registry.py — **KEY MODULE**
```
class ToolRegistry:
    """Central tool registry and dispatcher"""
    
    def __init__(self):
        self._tools: dict[ToolName, ToolEntry] = {}
    
    def register(self, name: ToolName, fn: Callable, description: str, schema: dict = None):
        """Register a tool with name, function, description"""
    
    def execute(self, tool_call: ToolCall) -> ToolResult:
        """Execute a single tool by name with args, return ToolResult"""
    
    def execute_parallel(self, calls: list[ToolCall]) -> list[ToolResult]:
        """Execute multiple independent tools in parallel using ThreadPoolExecutor"""
    
    def get_tool_descriptions(self) -> str:
        """Get formatted tool descriptions for LLM prompt injection"""
    
    def parse_actions_legacy(self, response_text: str) -> list[ToolCall]:
        """Parse old [TAG:args] format from LLM response (backward compatible)"""
    
    def parse_actions_react(self, response_text: str) -> list[ToolCall]:
        """Parse new <ACTION>tool(args)</ACTION> format"""

def create_default_registry(config: AppConfig) -> ToolRegistry:
    """Create registry with all built-in tools registered"""
```

#### cortex/tools/file_tools.py
```
# Refactored from qwen_agent.py — same logic, proper types, logging
create_file(filename: str, content: str, config: AppConfig) -> ToolResult
read_file(filename: str, config: AppConfig) -> ToolResult
run_code(filename: str, config: AppConfig, input_data: str = None) -> ToolResult
run_command(cmd: str, config: AppConfig) -> ToolResult
delete_file(filename: str, config: AppConfig) -> ToolResult
open_file(filename: str, config: AppConfig) -> ToolResult
list_dir(path: str = None, config: AppConfig = None) -> ToolResult
```

#### cortex/tools/browser_tools.py
```
class BrowserManager:
    """Safe browser lifecycle — NEVER kills user's Chrome"""
    
    def __init__(self, config: AppConfig):
        self._pw = None
        self._browser = None
        self._context = None
        self._debug_port = 9333  # Different port, don't conflict
        self._temp_dir = None    # Unique temp dir per session
    
    def launch(self, reuse_profile: bool = True) -> Page:
        """Launch browser with copied profile on unique port
        1. Copy cookies from Chrome profile to NEW temp dir (not shared)
        2. Launch Chrome on port 9333 (NOT 9222 to avoid conflicts)
        3. Connect via CDP
        4. NEVER call taskkill on chrome.exe
        Fallback: If CDP fails → use Playwright default browser
        """
    
    def close(self):
        """Close only managed browser, cleanup temp dir"""
    
    def get_page(self) -> Page:
        """Get or create page"""
    
    def dismiss_consent(self, page) -> bool:
        """Dismiss cookie consent dialog"""
    
    def natural_scroll(self, page, duration_s: float = 10):
        """Human-like scrolling behavior"""

# Tool functions using BrowserManager:
browse_youtube(query: str, duration_minutes: int, workspace_dir: str) -> ToolResult
browse_news(source: str, max_articles: int, workspace_dir: str, keywords: list = None) -> ToolResult
browse_trends(country: str, workspace_dir: str) -> ToolResult
```

#### cortex/ui/app.py
```
class WebApp:
    """FastAPI Web UI with Chat Mode + Agent Mode"""
    
    def __init__(self, config: AppConfig):
        self.app = FastAPI()
        self.config = config
        self.llm = None
        self.react_agent = None
        self.tool_registry = None
        self.context_manager = None
    
    # Existing API Routes (from current web_ui.py):
    GET  /                          # Serve static HTML
    GET  /api/models                # List models
    POST /api/model/{key}           # Switch model
    POST /api/clear                 # Clear history
    POST /api/cancel                # Cancel generation
    POST /api/execute               # Execute code
    GET  /api/files                 # List workspace files
    GET  /api/system                # System info
    
    # NEW API Routes:
    GET  /api/files/{name}          # Read file content
    POST /api/files/upload          # Upload file to workspace
    GET  /api/files/download/{name} # Download file from workspace
    DELETE /api/files/{name}        # Delete file
    GET  /api/conversations         # List saved conversations (from localStorage via API)
    POST /api/config                # Update runtime config
    GET  /api/config                # Get current config
    
    # WebSocket (upgraded):
    WS /ws/chat                     # Chat mode streaming (existing, improved)
    WS /ws/agent                    # Agent mode — ReAct streaming (NEW)
    
    # Agent WebSocket event types:
    # {type: "state", state: "thinking"}     - Agent state change
    # {type: "thought", content: "..."}      - THINK step
    # {type: "action", content: "tool_name", data: {args}}  - Tool call
    # {type: "observation", content: "..."}  - Tool result
    # {type: "token", content: "..."}        - Response token
    # {type: "done", full: "..."}            - Generation complete
    # {type: "error", content: "..."}        - Error
    # {type: "file_created", data: {name, size}}  - File notification
    # {type: "code_output", data: {stdout, stderr, returncode}}  - Code execution result
```

### Functions to REMOVE (replaced by new modules):
| Old Function | Old File | Replacement |
|-------------|----------|-------------|
| detect_direct() | qwen_agent.py | cortex/brain/intent.py + cortex/tools/registry.py |
| smart_fallback() | qwen_agent.py | cortex/brain/validator.py |
| inject_intent_hint() | qwen_agent.py | cortex/brain/react.py |
| build_system_prompt() | qwen_agent.py | cortex/brain/context.py |
| execute_actions() | qwen_agent.py | cortex/tools/registry.py |
| smart_process() | brain.py | cortex/brain/react.py |
| _get_browser() | assistant_tools.py | cortex/tools/browser_tools.py BrowserManager |
| agentic_loop() | qwen_agent.py | cortex/brain/react.py ReActAgent.run() |

---

[Classes]
Các class mới và class cần sửa đổi.

### NEW Classes:

#### cortex/brain/react.py
```python
class ReActAgent:
    """Core intelligence: ReAct (Reasoning + Acting) loop
    
    Replaces: smart_process() + agentic_loop() + detect_direct() + smart_fallback()
    
    Architecture:
    User input → Intent Analysis → Decide: Simple or Complex?
      Simple (chat/explain): Direct LLM answer, no tool loop
      Complex (code/debug/research): ReAct loop
    
    ReAct Loop:
    1. THINK (LLM reasons about what to do)
    2. ACT (output ToolCall object)
    3. Registry executes tool → returns ToolResult
    4. OBSERVE (feed result back to LLM)
    5. Repeat or ANSWER
    
    Brain only outputs ToolCall objects.
    ToolRegistry is responsible for execution.
    No circular dependency.
    """
    Methods:
    - __init__(llm, tool_registry, config, context_manager)
    - run(user_input, history, callbacks) -> ReActTrace
    - run_streaming(user_input, history) -> Generator[AgentEvent]
    - _build_react_prompt(history, trace, tool_descriptions) -> list
    - _parse_react_output(text) -> ThoughtStep
    - _should_continue(trace, max_steps) -> bool
    - _build_react_examples() -> str
```

#### cortex/tools/registry.py
```python
class ToolRegistry:
    """Central registry for all tools"""
    Methods:
    - register(name, fn, description, schema)
    - execute(tool_call) -> ToolResult
    - execute_parallel(calls) -> list[ToolResult]
    - parse_actions_legacy(response_text) -> list[ToolCall]  # [TAG:args]
    - parse_actions_react(response_text) -> list[ToolCall]   # <ACTION>...</ACTION>
    - get_tool_descriptions() -> str
    - get_tool_names() -> list[str]
```

#### cortex/brain/context.py
```python
class ContextManager:
    """Smart context window management"""
    Methods:
    - count_tokens(text) -> int
    - compress(messages, keep_last=4) -> list[dict]
    - inject_context(messages, skill, memory, rules) -> list[dict]
    - estimate_remaining(messages) -> int
    - get_important_facts(messages) -> list[str]
    - should_compress(messages) -> bool  # True at 70% capacity
```

#### cortex/tools/browser_tools.py
```python
class BrowserManager:
    """Safe browser lifecycle management — NEVER kills user Chrome"""
    Methods:
    - launch(reuse_profile=True) -> Page
    - close()
    - get_page() -> Page
    - dismiss_consent(page) -> bool
    - natural_scroll(page, duration_s)
```

#### cortex/engine/middleware.py (upgraded from engine.py)
```python
# Keep existing classes, add new ones:

class ReActMiddleware(Middleware):
    """Inject ReAct context: tool descriptions, few-shot examples"""
    - process_input(user_input, state) -> (user_input, state)

class GrammarMiddleware(Middleware):
    """Select grammar based on intent complexity
    LOW → no grammar (free chat)
    MEDIUM → simple grammar (optional)
    HIGH → full grammar (if model supports)
    """
    - process_input(user_input, state) -> (user_input, state)
```

### Classes to MODIFY:
| Class | File | Changes |
|-------|------|---------|
| Middleware | engine.py → cortex/engine/middleware.py | Add type hints, logging |
| MiddlewareChain | engine.py → cortex/engine/middleware.py | Add error handling per middleware |
| SkillInjectionMiddleware | engine.py → cortex/engine/middleware.py | Better skill matching with confidence |
| SummarizationMiddleware | engine.py → cortex/engine/middleware.py | Use ContextManager instead of raw code |
| MemoryInjectionMiddleware | engine.py → cortex/engine/middleware.py | Token budget awareness |
| AutoMemoryMiddleware | engine.py → cortex/engine/middleware.py | Better trigger detection |

---

[Dependencies]
Tất cả dependencies đã được cài đặt. Chỉ cần tạo requirements.txt.

### requirements.txt (NEW):
```
# Core LLM
llama-cpp-python>=0.3.0

# Web Framework
fastapi>=0.100.0
uvicorn>=0.30.0
python-multipart>=0.0.6
jinja2>=3.1.0

# Browser Automation
playwright>=1.40.0

# Search & Web
duckduckgo-search>=5.0.0
requests>=2.31.0
beautifulsoup4>=4.12.0
feedparser>=6.0.0

# Data & ML
sentence-transformers>=2.2.0
faiss-cpu>=1.7.0
numpy>=1.24.0

# System
psutil>=5.9.0
mss>=9.0.0
pyyaml>=6.0.0
pydantic>=2.0.0

# Utils
python-dotenv>=1.0.0
```

### All packages already installed — NO new pip install needed!

### Optional future additions (NOT for this refactor, install when requested):
| Package | Purpose | Install when |
|---------|---------|-------------|
| pyautogui | Desktop mouse/keyboard control | User requests desktop automation |
| faster-whisper | Voice input | User requests voice control |
| pytesseract + Tesseract | OCR from screenshots | User requests screen reading |

---

[Testing]
Test suite cho các module core.

### Test Files:

#### tests/test_intent.py
```
test_intent_create_code()      - "tao file hello.py" → Intent.CREATE_CODE
test_intent_debug()            - "fix loi file test.py" → Intent.DEBUG
test_intent_chat()             - "xin chao" → Intent.CHAT
test_intent_assistant()        - "doc bao vnexpress" → Intent.ASSISTANT
test_intent_vietnamese()       - Vietnamese accent handling
test_entity_extraction()       - "tao file btc.py" → {"filename": "btc.py"}
test_complexity_detection()    - Simple vs complex tasks
test_language_detection()      - "vi" vs "en"
```

#### tests/test_tools.py
```
test_create_file()             - Create and verify file in workspace
test_read_file()               - Read existing file
test_run_code()                - Run Python file
test_run_command()             - Run safe command
test_blocked_command()         - Verify dangerous commands blocked
test_safe_path()               - Path security checks
test_tool_registry_register()  - Register tools
test_tool_registry_execute()   - Execute via registry
test_tool_registry_parse_legacy() - Parse [TAG:args] format
test_tool_registry_parse_react()  - Parse <ACTION>...</ACTION> format
test_parallel_execution()      - Execute 3 tools in parallel
```

#### tests/test_react.py
```
test_parse_think_tag()         - Parse <THINK>...</THINK>
test_parse_action_tag()        - Parse <ACTION>...</ACTION>
test_parse_answer_tag()        - Parse <ANSWER>...</ANSWER>
test_parse_mixed_format()      - Parse both old and new formats
test_parse_fallback()          - Graceful handling of malformed output
test_react_examples()          - Verify few-shot examples are valid
```

#### tests/test_context.py
```
test_token_count_heuristic()   - Approximate token counting
test_compression_trigger()     - Compression at 70% capacity
test_compression_preserves_recent() - Last N messages kept intact
test_important_facts_extraction()   - Extract files, errors, decisions
test_context_injection()       - Full context build with skill+memory+rules
test_token_budget()            - Each section stays within budget
```

#### tests/test_grammar.py
```
test_simple_grammar_syntax()   - Grammar string is valid GBNF
test_grammar_fallback()        - Fallback to regex when grammar fails
test_grammar_with_mock_llm()   - Grammar produces parseable output
```

### Validation Strategy:
1. Run unit tests: `python -m pytest tests/ -v`
2. Integration tests with real 7B model (manual)
3. Web UI manual testing checklist:
   - [ ] Chat mode streaming works
   - [ ] Agent mode shows thought/action/observation events
   - [ ] Code execution in web panel works
   - [ ] File manager lists/creates/deletes files
   - [ ] Model switching works
   - [ ] Export conversation works
   - [ ] Theme toggle (dark/light)
   - [ ] Mobile responsive
   - [ ] Graceful error handling (model crash, disconnect)
4. CLI testing:
   - [ ] `python -m cortex.cli.chat` works
   - [ ] `python -m cortex.cli.agent` works
   - [ ] Both handle Ctrl+C gracefully

---

[Implementation Order]
Thứ tự triển khai tối ưu (updated per Claude Opus 4.6 review).

### Phase 1: Foundation — Package Structure + Config + Types + Logging (30 min)
**Goal:** Create package skeleton, unified config, proper logging

1. Create `cortex/__init__.py` — package init with version
2. Create `cortex/models.py` — all Pydantic models
3. Create `cortex/config.py` — unified AppConfig, MODEL_CONFIGS, path utilities
4. Create `cortex/logger.py` — structured logging (file + console, rotation)
5. Create `config.yaml` — user-editable config file
6. Create `requirements.txt`
7. **Verify:** `python -c "from cortex.models import *; from cortex.config import *; print('OK')"`

### Phase 2: Tool System — Registry + All Tools (1.5 hr)
**Goal:** Central tool registry with parallel execution, all tools migrated
**Why before Brain:** Brain outputs ToolCall objects, Registry executes them. No circular dependency.

8. Create `cortex/tools/__init__.py`
9. Create `cortex/tools/registry.py` — ToolRegistry + parallel execution
10. Create `cortex/tools/file_tools.py` — extract from qwen_agent.py
11. Create `cortex/tools/code_tools.py` — run_code, debug_and_fix
12. Create `cortex/tools/web_tools.py` — web_search, fetch_url, call_api
13. Create `cortex/tools/db_tools.py` — db_query
14. Create `cortex/tools/rag_tools.py` — rag_add, rag_search
15. Create `cortex/tools/system_tools.py` — clipboard, screenshot, pip, sysinfo
16. **Verify:** All tools execute correctly via registry

### Phase 3: Brain v2.0 — Intent + ReAct + Context + Validator (2-3 hr) ⭐ MOST IMPORTANT
**Goal:** Intelligent agent core with ReAct loop

17. Create `cortex/brain/__init__.py`
18. Create `cortex/brain/intent.py` — enhanced intent analysis + entity extraction
19. Create `cortex/brain/context.py` — ContextManager (compression at 70%, token budgets)
20. Create `cortex/brain/validator.py` — output validation + code syntax check
21. Create `cortex/brain/planner.py` — task decomposition
22. Create `cortex/brain/react.py` — **ReAct agent loop** with streaming support
23. **Verify:** ReAct agent handles simple chat and multi-step tool tasks

### Phase 4: LLM Module — Loader + Grammar + Speculative (1 hr)
**Goal:** Unified model management, GBNF grammar with fallback

24. Create `cortex/llm/__init__.py`
25. Create `cortex/llm/loader.py` — model loading, GPU auto-detect, clean unload
26. Create `cortex/llm/grammar.py` — GBNF grammars (simplified for 7B + full for 14B+, with fallback)
27. Create `cortex/llm/speculative.py` — experimental speculative decoding (opt-in)
28. **Verify:** Load model, generate with grammar, fallback works

### Phase 5: Engine — Skills + Middleware + Memory (45 min)
**Goal:** Upgraded DeerFlow engine with new middlewares

29. Create `cortex/engine/__init__.py`
30. Create `cortex/engine/skills.py` — extract from engine.py
31. Create `cortex/engine/middleware.py` — all middlewares + ReActMiddleware + GrammarMiddleware
32. Create `cortex/engine/memory.py` — memory management
33. **Verify:** Skills load, middleware chain works with ReAct

### Phase 6: CLI — Agent + Chat (1 hr)
**Goal:** New CLI entry points using cortex package

34. Create `cortex/cli/__init__.py`
35. Create `cortex/cli/chat.py` — simple chat using cortex.llm.loader
36. Create `cortex/cli/agent.py` — full agent CLI using ReActAgent
37. Update `run_agent.bat` → `python -m cortex.cli.agent`
38. Update `run_chat.bat` → `python -m cortex.cli.chat`
39. **Verify:** Both CLIs work, Ctrl+C cleanup works

### Phase 7: Web UI v2.0 — Chat + Agent Mode (3-4 hr) ⭐ MOST VISIBLE
**Goal:** Full-featured web interface with Agent Mode panel

40. Create `cortex/ui/__init__.py`
41. Create `cortex/ui/static/index.html` — rewritten HTML with Agent Mode layout
42. Create `cortex/ui/static/styles.css` — all CSS (dark/light, agent panel)
43. Create `cortex/ui/static/app.js` — chat logic, WebSocket, UI state
44. Create `cortex/ui/static/agent-panel.js` — terminal, file manager, thought viewer
45. Create `cortex/ui/static/markdown-renderer.js` — markdown + highlight.js
46. Create `cortex/ui/app.py` — FastAPI with /ws/agent, file upload/download
47. Update `run_web.bat` → `python -m cortex.ui.app`
48. **Verify:** Web UI chat mode + agent mode both work

### Phase 8: Browser Tools — Safe CDP + YouTube + News (1.5 hr)
**Goal:** Browser automation that doesn't kill user's Chrome

49. Create `cortex/tools/browser_tools.py` — BrowserManager + YouTube + News + Trends
50. **Verify:** Browser launches on port 9333, doesn't affect existing Chrome

### Phase 9: Performance — Speculative + KV + Parallel (1 hr)
**Goal:** Speed improvements (all optional/experimental)

51. Integrate speculative decoding into LLM loader (opt-in)
52. Add KV cache Q8 quantization config to loader
53. Optimize context compression for speed
54. **Verify:** Benchmark speed improvements vs current

### Phase 10: Testing + Cleanup (1 hr)
**Goal:** Tests pass, old files cleaned up

55. Create all test files in tests/
56. Run tests: `python -m pytest tests/ -v`
57. Remove old root-level files (keep backups first)
58. Update .gitignore (add logs/, cortex.log)
59. Update APP_DESIGN.md with new architecture
60. Final integration test: all 3 interfaces work

---

## Risk Assessment & Mitigation

| Risk | Impact | Probability | Mitigation |
|------|--------|-------------|------------|
| GBNF grammar breaks 7B output | High | Medium | Fallback to regex parsing, grammar is optional |
| CDP Chrome connection fail | High | Medium | Fallback to Playwright default browser |
| Context overflow crash | Medium | Low | Aggressive compression at 70% capacity |
| Model OOM on 14B/32B | Medium | Low | Auto reduce gpu_layers based on free VRAM |
| Web UI WebSocket disconnect | Low | Medium | Auto-reconnect with retry queue |
| File permission errors | Low | Low | Check permissions before write |
| Model crash mid-generation | High | Low | Checkpoint/resume for multi-step, auto-save every 5 min |
| Speculative decoding bugs | Medium | High | Marked experimental, opt-in only, has fallback |

## Error Recovery Strategy
1. **Auto-save:** Conversation saved every 5 minutes to localStorage (web) or file (CLI)
2. **Checkpoint:** Multi-step tasks save progress after each step
3. **Graceful shutdown:** Ctrl+C → close browser, save memory, save conversation, release GPU
4. **Model crash recovery:** Catch OOM → auto reduce context → retry
5. **WebSocket reconnect:** Auto-reconnect with exponential backoff

---

## Ước tính thời gian (updated):
| Phase | Thời gian | Độ phức tạp | Priority |
|-------|-----------|-------------|----------|
| 1. Foundation | 30 phút | ⭐⭐ | P0 |
| 2. Tool System | 1.5 giờ | ⭐⭐⭐ | P0 |
| 3. Brain v2.0 | 2-3 giờ | ⭐⭐⭐⭐⭐ | P0 ⭐ |
| 4. LLM Module | 1 giờ | ⭐⭐⭐ | P0 |
| 5. Engine | 45 phút | ⭐⭐ | P1 |
| 6. CLI | 1 giờ | ⭐⭐⭐ | P1 |
| 7. Web UI v2.0 | 3-4 giờ | ⭐⭐⭐⭐⭐ | P1 ⭐ |
| 8. Browser | 1.5 giờ | ⭐⭐⭐ | P2 |
| 9. Performance | 1 giờ | ⭐⭐⭐⭐ | P2 |
| 10. Testing | 1 giờ | ⭐⭐⭐ | P1 |
| **Tổng** | **~13-17 giờ** | | **3-4 sessions** |

---
*Plan created: 2026-03-25*
*Updated with Claude Opus 4.6 review feedback*
*All risks assessed, fallback strategies defined*
