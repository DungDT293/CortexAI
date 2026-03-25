# -*- coding: utf-8 -*-
"""Benchmark v2: test tung config rieng biet"""
import sys, io, os, time, gc
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

_nvidia_base = os.path.join(os.path.dirname(sys.executable), 'Lib', 'site-packages', 'nvidia')
for _subdir in ('cuda_runtime/bin', 'cublas/bin'):
    _p = os.path.join(_nvidia_base, _subdir.replace('/', os.sep))
    if os.path.isdir(_p): os.add_dll_directory(_p)

from llama_cpp import Llama

MODEL = r"C:\Users\PC Gaming\qwen-coder\models\qwen2.5-coder-7b-instruct-q4_k_m.gguf"

PROMPT = [
    {"role": "system", "content": "You are a coding assistant."},
    {"role": "user", "content": "Write a Python function to find all prime numbers up to N using Sieve of Eratosthenes. Include docstring and type hints."},
]

# Chon config bang argument
config = sys.argv[1] if len(sys.argv) > 1 else "old"

if config == "old":
    print("=== CONFIG: TRUOC toi uu (2048, no KV quant) ===")
    llm = Llama(model_path=MODEL, n_gpu_layers=32, n_ctx=2048, n_batch=256, verbose=False)
elif config == "new":
    print("=== CONFIG: SAU toi uu (4096, batch 512) ===")
    llm = Llama(model_path=MODEL, n_gpu_layers=32, n_ctx=4096, n_batch=512, verbose=False)
else:
    print("Usage: python benchmark.py old|new")
    sys.exit(1)

# Warmup
llm.create_chat_completion(messages=[{"role":"user","content":"hi"}], max_tokens=5)

# Benchmark
start = time.time()
output = llm.create_chat_completion(messages=PROMPT, max_tokens=150, temperature=0.1)
elapsed = time.time() - start

usage = output.get("usage", {})
prompt_tok = usage.get("prompt_tokens", 0)
gen_tok = usage.get("completion_tokens", 0)
speed = gen_tok / elapsed if elapsed > 0 else 0

print(f"  Context:      {llm.n_ctx()}")
print(f"  Prompt tok:   {prompt_tok}")
print(f"  Gen tok:      {gen_tok}")
print(f"  Time:         {elapsed:.2f}s")
print(f"  Speed:        {speed:.1f} tokens/s")
print(f"  Response:     {output['choices'][0]['message']['content'][:120]}...")
