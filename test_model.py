# -*- coding: utf-8 -*-
"""
Test nhanh: kiem tra model load duoc va GPU hoat dong
"""
import sys, io, os
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

# Them CUDA DLL paths
_nvidia_base = os.path.join(os.path.dirname(sys.executable), 'Lib', 'site-packages', 'nvidia')
for _subdir in ('cuda_runtime/bin', 'cublas/bin'):
    _p = os.path.join(_nvidia_base, _subdir.replace('/', os.sep))
    if os.path.isdir(_p):
        os.add_dll_directory(_p)

print("Dang test model...")

from llama_cpp import Llama

llm = Llama(
    model_path=r"C:\Users\PC Gaming\qwen-coder\models\qwen2.5-coder-7b-instruct-q4_k_m.gguf",
    n_gpu_layers=32,
    n_ctx=512,
    n_batch=256,
    verbose=True,   # In ra thong tin GPU usage
)

print("\n--- Dang generate test ---")
output = llm.create_chat_completion(
    messages=[
        {"role": "system", "content": "You are a coding assistant."},
        {"role": "user", "content": "Write a Python hello world function. Short answer only."},
    ],
    max_tokens=64,
    temperature=0.1,
)

print("\n=== KET QUA TEST ===")
print(output["choices"][0]["message"]["content"])
print("\n=== THONG KE ===")
usage = output.get("usage", {})
print(f"Prompt tokens : {usage.get('prompt_tokens', 'N/A')}")
print(f"Output tokens : {usage.get('completion_tokens', 'N/A')}")
print("\nTest THANH CONG! Model hoat dong binh thuong.")
