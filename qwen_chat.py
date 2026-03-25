# -*- coding: utf-8 -*-
"""
Qwen2.5-Coder-7B Chat Script
Toi uu cho GTX 1660 SUPER (6GB VRAM)
"""
import sys
import io
import os
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8')

# Them CUDA DLL paths de GPU hoat dong
_nvidia_base = os.path.join(os.path.dirname(sys.executable), 'Lib', 'site-packages', 'nvidia')
for _subdir in ('cuda_runtime/bin', 'cublas/bin', 'cuda_nvrtc/bin'):
    _p = os.path.join(_nvidia_base, _subdir.replace('/', os.sep))
    if os.path.isdir(_p):
        os.add_dll_directory(_p)

from llama_cpp import Llama

MODEL_PATH = r"C:\Users\PC Gaming\qwen-coder\models\qwen2.5-coder-7b-instruct-q4_k_m.gguf"

print("=" * 55)
print("  Qwen2.5-Coder-7B - GTX 1660 SUPER Edition")
print("=" * 55)
print("  Dang load model len GPU... vui long cho...")
print()

llm = Llama(
    model_path=MODEL_PATH,
    n_gpu_layers=32,      # GTX 1660 SUPER: toi da 32 layers
    n_ctx=2048,           # Context 2048 de an toan VRAM
    n_batch=256,
    n_threads=4,
    verbose=False,
)

print("  Model da san sang! (CTRL+C de thoat)")
print("  Go 'exit' hoac 'quit' de thoat")
print("=" * 55)
print()

history = [
    {
        "role": "system",
        "content": "You are Qwen, a helpful coding assistant. Answer concisely and accurately."
    }
]

while True:
    try:
        user_input = input("Ban: ").strip()
    except (KeyboardInterrupt, EOFError):
        print("\nTam biet!")
        break

    if not user_input:
        continue

    if user_input.lower() in ("exit", "quit", "thoat"):
        print("Tam biet!")
        break

    history.append({"role": "user", "content": user_input})

    print("Qwen: ", end="", flush=True)

    response_text = ""
    try:
        stream = llm.create_chat_completion(
            messages=history,
            max_tokens=256,         # Giu thap de tranh OOM
            temperature=0.1,
            stream=True,
        )
        for chunk in stream:
            delta = chunk["choices"][0]["delta"]
            if "content" in delta:
                token = delta["content"]
                print(token, end="", flush=True)
                response_text += token
    except Exception as e:
        print(f"\n[LOI] {e}")
        history.pop()
        continue

    print("\n")
    history.append({"role": "assistant", "content": response_text})

    # Giu history ngan gon (max 10 luot hoi-dap) de tranh tran context
    if len(history) > 21:  # 1 system + 10 user + 10 assistant
        history = [history[0]] + history[-20:]
