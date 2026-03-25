# -*- coding: utf-8 -*-
"""Test YouTube - debug tung buoc"""
import sys, io, os, re, time, random
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

print("=== TEST YOUTUBE TUNG BUOC ===\n")

from playwright.sync_api import sync_playwright

pw = sync_playwright().start()
print("[1] Playwright started")

browser = pw.chromium.launch(headless=False)
print("[2] Browser launched")

context = browser.new_context(
    viewport={'width': 1280, 'height': 900},
    user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
)
page = context.new_page()
print("[3] Page created")

# Buoc 1: Vao thang trang search (skip trang chu)
search_url = 'https://www.youtube.com/results?search_query=music+lofi'
print(f"[4] Navigating to: {search_url}")
page.goto(search_url, timeout=30000)
print(f"[5] Page loaded. URL: {page.url}")
print(f"[5] Title: {page.title()}")

# Cho page render
print("[6] Waiting 5s for page to render...")
time.sleep(5)

# Kiem tra cookie consent
print("[7] Checking for consent dialog...")
consent_html = page.content()
if 'consent' in consent_html.lower() or 'agree' in consent_html.lower():
    print("[7] FOUND consent dialog! Trying to dismiss...")
    try:
        # Thu click tat ca cac nut co the
        for selector in [
            'button[aria-label*="Accept"]',
            'button[aria-label*="Reject"]',
            'button:has-text("Accept all")',
            'button:has-text("Reject all")',
            'button:has-text("I agree")',
            '[aria-label="Accept the use of cookies"]',
        ]:
            btn = page.query_selector(selector)
            if btn:
                print(f"[7] Clicking: {selector}")
                btn.click()
                time.sleep(2)
                break
    except Exception as e:
        print(f"[7] Error dismissing: {e}")
else:
    print("[7] No consent dialog found")

print(f"[8] Current URL: {page.url}")

# Lay video IDs tu HTML
print("[9] Extracting video IDs from HTML...")
html = page.content()
video_ids = re.findall(r'/watch\?v=([a-zA-Z0-9_-]{11})', html)
video_ids = list(dict.fromkeys(video_ids))
print(f"[9] Found {len(video_ids)} unique video IDs")
if video_ids:
    for i, vid in enumerate(video_ids[:5]):
        print(f"    {i+1}. https://www.youtube.com/watch?v={vid}")

    # Click vao video dau tien
    chosen = video_ids[0]
    video_url = f"https://www.youtube.com/watch?v={chosen}"
    print(f"\n[10] Navigating to video: {video_url}")
    page.goto(video_url, timeout=20000)
    time.sleep(3)
    print(f"[10] Video page loaded. Title: {page.title()}")

    # Xem 10 giay
    print("[11] Watching for 10 seconds...")
    time.sleep(10)
    print("[11] Done watching!")
else:
    print("[9] NO VIDEO IDS FOUND!")
    print("[9] Page might be blocked or consent dialog is in the way")
    # Screenshot de debug
    page.screenshot(path="C:/Users/PC Gaming/qwen-coder/workspace/youtube_debug.png")
    print("[9] Screenshot saved to workspace/youtube_debug.png")

# Cleanup
print("\n[12] Closing browser...")
browser.close()
pw.stop()
print("[12] Done!")
