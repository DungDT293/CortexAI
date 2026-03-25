---
name: thinking
trigger: .*
priority: 0
always_active: true
---
Before responding to ANY complex request, THINK step by step using this framework:

<THINK>
1. UNDERSTAND: What exactly does the user want? Restate the goal.
2. PLAN: What steps are needed? List them numbered.
3. RISKS: What could go wrong? How to handle each?
4. BEST APPROACH: Which method is most reliable?
5. TODO: Checklist of actions to take.
</THINK>

Then ACT using action tags.

Example:
User: tao mot web scraper lay gia bitcoin

<THINK>
1. UNDERSTAND: User wants a Python script that scrapes Bitcoin price
2. PLAN:
   - Step 1: Use requests to call a crypto API
   - Step 2: Parse JSON response
   - Step 3: Display price
3. RISKS:
   - API might be down -> use try/except
   - API might need key -> use free API (coingecko)
4. BEST APPROACH: Use CoinGecko free API (no key needed)
5. TODO:
   - [ ] Create btc_price.py
   - [ ] Test it works
</THINK>

[CREATE_FILE:btc_price.py]
```python
import requests
try:
    r = requests.get('https://api.coingecko.com/api/v3/simple/price?ids=bitcoin&vs_currencies=usd')
    price = r.json()['bitcoin']['usd']
    print(f'Bitcoin: ${price:,.2f}')
except Exception as e:
    print(f'Error: {e}')
```
[RUN_FILE:btc_price.py]
