# -*- coding: utf-8 -*-
"""
Personal Assistant Tools v6.0
YouTube, News, Google Trends, Browser Automation, Scheduler
GTX 1660 SUPER + 32GB RAM
"""
import os, re, json, time, random, threading
from datetime import datetime

# =====================================================
# SCHEDULER: Background task runner
# =====================================================

_scheduled_tasks = []
_scheduler_running = False

def schedule_task(task_name, interval_minutes, callback, kwargs=None):
    """Schedule a recurring task"""
    task = {
        'name': task_name,
        'interval': interval_minutes,
        'callback': callback,
        'kwargs': kwargs or {},
        'next_run': time.time() + interval_minutes * 60,
        'active': True,
        'created': datetime.now().strftime('%H:%M'),
    }
    _scheduled_tasks.append(task)
    return (
        f"[SCHEDULE] '{task_name}' every {interval_minutes} min "
        f"(start: {datetime.now().strftime('%H:%M')})"
    )

def cancel_task(task_name):
    """Cancel a scheduled task"""
    for t in _scheduled_tasks:
        if task_name.lower() in t['name'].lower():
            t['active'] = False
            return f"[CANCEL] Cancelled '{t['name']}'"
    return f"[ERROR] Task not found: '{task_name}'"

def list_scheduled():
    """List all scheduled tasks"""
    if not _scheduled_tasks:
        return "[SCHEDULE] No tasks scheduled."
    lines = ["[SCHEDULE] Active tasks:\n"]
    for i, t in enumerate(_scheduled_tasks, 1):
        status = "ACTIVE" if t['active'] else "STOPPED"
        next_time = datetime.fromtimestamp(t['next_run']).strftime('%H:%M') if t['active'] else "---"
        lines.append(f"  {i}. [{status}] {t['name']} | Every {t['interval']} min | Next: {next_time}")
    return '\n'.join(lines)

def _scheduler_loop():
    """Background loop checking and running scheduled tasks (runs in daemon thread)"""
    global _scheduler_running
    _scheduler_running = True
    while _scheduler_running:
        now = time.time()
        for task in _scheduled_tasks:
            if task['active'] and now >= task['next_run']:
                try:
                    print(f"\n  [AUTO] Running: {task['name']}...")
                    result = task['callback'](**task['kwargs'])
                    preview = result[:300] if isinstance(result, str) else str(result)[:300]
                    print(f"  [AUTO] {task['name']} done!")
                    print(f"  {preview}...")
                    print()
                except Exception as e:
                    print(f"  [AUTO ERROR] {task['name']}: {e}")
                task['next_run'] = now + task['interval'] * 60
        time.sleep(30)  # Check every 30 seconds

def start_scheduler():
    """Start scheduler background thread"""
    global _scheduler_running
    if _scheduler_running:
        return
    t = threading.Thread(target=_scheduler_loop, daemon=True)
    t.start()

def stop_scheduler():
    """Stop scheduler"""
    global _scheduler_running
    _scheduler_running = False

# =====================================================
# BROWSER HELPERS
# =====================================================

def _get_browser():
    """
    Launch Chrome with CDP + copied profile cookies.
    1. Copy cookies from real profile to temp dir
    2. Launch Chrome with temp dir + debug port
    3. Connect via CDP
    = Real login sessions + no lock issues + no automation banner
    """
    from playwright.sync_api import sync_playwright
    import subprocess as sp, shutil, socket
    pw = sync_playwright().start()

    # Find Chrome
    chrome_paths = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
    ]
    chrome_path = None
    for p in chrome_paths:
        if os.path.exists(p):
            chrome_path = p
            break

    if not chrome_path:
        browser = pw.chromium.launch(headless=False)
        return pw, browser, browser.new_context()

    debug_port = 9222

    # Kill existing Chrome
    print(f"  [BROWSER] Closing Chrome...")
    try:
        sp.run(['taskkill', '/IM', 'chrome.exe', '/F'], capture_output=True, timeout=5)
    except: pass
    time.sleep(3)

    # Copy profile cookies to temp dir
    user_data = os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\User Data")
    profile_src = os.path.join(user_data, 'Profile 1')  # dungdong333
    temp_dir = os.path.join(os.environ.get('TEMP', '.'), 'qwen_chrome_profile')
    temp_default = os.path.join(temp_dir, 'Default')

    print(f"  [BROWSER] Copying profile cookies...")
    os.makedirs(temp_default, exist_ok=True)
    # Copy important files for login sessions
    for fname in ['Cookies', 'Login Data', 'Web Data', 'Preferences',
                   'Secure Preferences', 'Bookmarks', 'Favicons']:
        src = os.path.join(profile_src, fname)
        dst = os.path.join(temp_default, fname)
        if os.path.exists(src):
            try: shutil.copy2(src, dst)
            except: pass
    # Copy Local State (needed for cookie encryption)
    ls_src = os.path.join(user_data, 'Local State')
    ls_dst = os.path.join(temp_dir, 'Local State')
    if os.path.exists(ls_src):
        try: shutil.copy2(ls_src, ls_dst)
        except: pass

    # Launch Chrome with temp profile + debug port
    print(f"  [BROWSER] Launching Chrome...")
    cmd = [
        chrome_path,
        f'--remote-debugging-port={debug_port}',
        f'--user-data-dir={temp_dir}',
        '--no-first-run',
        '--no-default-browser-check',
        '--start-maximized',
        '--disable-session-crashed-bubble',
        '--hide-crash-restore-bubble',
    ]
    sp.Popen(cmd, stdout=sp.DEVNULL, stderr=sp.DEVNULL)

    # Wait for port
    print(f"  [BROWSER] Waiting for Chrome...")
    for i in range(20):
        time.sleep(1)
        s = socket.socket()
        if s.connect_ex(('127.0.0.1', debug_port)) == 0:
            s.close()
            print(f"  [BROWSER] Chrome ready! ({i+1}s)")
            break
        s.close()
    else:
        print(f"  [BROWSER] Timeout! Using Playwright")
        browser = pw.chromium.launch(headless=False)
        return pw, browser, browser.new_context()

    # Connect CDP
    try:
        browser = pw.chromium.connect_over_cdp(f'http://127.0.0.1:{debug_port}')
        context = browser.contexts[0] if browser.contexts else browser.new_context()
        print(f"  [BROWSER] Connected! (profile cookies copied)")
        return pw, browser, context
    except Exception as e:
        print(f"  [BROWSER] CDP failed: {e}")
        browser = pw.chromium.launch(headless=False)
        return pw, browser, browser.new_context()


def _dismiss_consent(page):
    """Dismiss consent/cookie dialog if present (YouTube, Google...)"""
    try:
        time.sleep(1)
        for selector in [
            'button[aria-label*="Accept"]', 'button[aria-label*="Reject"]',
            'button:has-text("Accept all")', 'button:has-text("Reject all")',
            'button:has-text("I agree")', 'button:has-text("Agree")',
            '[aria-label="Accept the use of cookies"]',
            'tp-yt-paper-button:has-text("Accept")',
            'button.VfPpkd-LgbsSe',
            'button:has-text("Accept & continue")',
            'button:has-text("Consent")',
        ]:
            btn = page.query_selector(selector)
            if btn and btn.is_visible():
                btn.click()
                time.sleep(2)
                return True
    except:
        pass
    return False


def _close_browser(pw, browser, context):
    """Safely close browser (works for both persistent and normal context)"""
    try:
        if context:
            context.close()
    except: pass
    try:
        if browser:
            browser.close()
    except: pass
    try:
        if pw:
            pw.stop()
    except: pass


# =====================================================
# YOUTUBE: Lightweight (no browser)
# =====================================================

def youtube_random_video(topic=None):
    """Open a random YouTube video (or by topic) - no browser automation"""
    try:
        import requests

        query = topic or random.choice([
            'technology news', 'programming tutorial', 'music chill',
            'science documentary', 'AI news', 'cooking recipe',
            'travel vlog', 'comedy', 'history documentary'
        ])

        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
            'Accept-Language': 'vi-VN,vi;q=0.9,en;q=0.8',
        }

        search_url = f"https://www.youtube.com/results?search_query={query.replace(' ', '+')}"
        r = requests.get(search_url, headers=headers, timeout=10)

        # Find video IDs from HTML
        video_ids = re.findall(r'"videoId":"([a-zA-Z0-9_-]{11})"', r.text)
        video_ids = list(dict.fromkeys(video_ids))[:20]

        if not video_ids:
            return f"[YOUTUBE] No videos found for '{query}'"

        vid = random.choice(video_ids[:10])
        url = f"https://www.youtube.com/watch?v={vid}"

        titles = re.findall(r'"title":\{"runs":\[\{"text":"([^"]+)"\}', r.text)
        title = titles[0] if titles else "Unknown"

        os.startfile(url)

        return (
            f"[YOUTUBE] Random video opened\n"
            f"  Topic: {query}\n"
            f"  Title: {title}\n"
            f"  URL: {url}"
        )
    except Exception as e:
        return f"[YOUTUBE ERROR] {e}"


def youtube_search_and_report(query, max_results=5):
    """Search YouTube and report results (NO browser)"""
    try:
        import requests
        headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
        url = f"https://www.youtube.com/results?search_query={query.replace(' ', '+')}"
        r = requests.get(url, headers=headers, timeout=10)

        video_ids = re.findall(r'"videoId":"([a-zA-Z0-9_-]{11})"', r.text)
        titles = re.findall(r'"title":\{"runs":\[\{"text":"([^"]+)"\}', r.text)
        video_ids = list(dict.fromkeys(video_ids))[:max_results]

        lines = [f"[YOUTUBE SEARCH] '{query}' - {len(video_ids)} results:\n"]
        for i, vid in enumerate(video_ids):
            title = titles[i] if i < len(titles) else "N/A"
            lines.append(f"  {i+1}. {title}")
            lines.append(f"     https://www.youtube.com/watch?v={vid}")
            lines.append("")
        return '\n'.join(lines)
    except Exception as e:
        return f"[ERROR] {e}"


# =====================================================
# YOUTUBE: Real Browser (Playwright)
# PROVEN approach: search URL -> regex video IDs -> navigate to /watch?v=...
# =====================================================

def browse_youtube_live(query=None, workspace_dir=None, duration_minutes=2):
    """Open YouTube with REAL Chrome profile, search, pick video, PLAY, watch, report"""
    pw = None
    browser = None
    context = None
    try:
        print(f"  [YOUTUBE] Opening YouTube with your Chrome profile...")
        pw, browser, context = _get_browser()
        page = context.new_page() if browser else context.pages[0] if context.pages else context.new_page()

        # === STEP 1: Search ===
        search_term = query or random.choice([
            'lofi music', 'tech news 2025', 'coding tutorial',
            'nature documentary', 'AI news', 'science explained'
        ])
        search_url = f'https://www.youtube.com/results?search_query={search_term.replace(" ", "+")}'
        print(f"  [YOUTUBE] Search: '{search_term}'...")
        page.goto(search_url, timeout=25000)
        time.sleep(5)
        _dismiss_consent(page)

        # Natural scrolling on search results
        for _ in range(3):
            page.mouse.wheel(0, random.randint(200, 400))
            time.sleep(random.uniform(1.5, 3.0))

        # === STEP 2: Find video IDs ===
        html = page.content()
        video_ids = re.findall(r'/watch\?v=([a-zA-Z0-9_-]{11})', html)
        video_ids = list(dict.fromkeys(video_ids))
        print(f"  [YOUTUBE] Found {len(video_ids)} videos")

        if not video_ids:
            if workspace_dir:
                page.screenshot(path=os.path.join(workspace_dir, 'yt_debug.png'))
            _close_browser(pw, browser, context)
            return "[YOUTUBE] No videos found."

        # === STEP 3: Navigate to video ===
        chosen_id = random.choice(video_ids[:8])
        video_url = f'https://www.youtube.com/watch?v={chosen_id}'
        print(f"  [YOUTUBE] Opening video...")
        page.goto(video_url, timeout=20000)
        time.sleep(4)
        _dismiss_consent(page)

        # === STEP 4: CLICK PLAY if paused ===
        try:
            # Click on video player to start playing
            player = page.query_selector('video, .html5-main-video, #movie_player')
            if player:
                player.click()
                time.sleep(1)
                print(f"  [YOUTUBE] Clicked play!")
        except:
            # Fallback: click center of page
            try:
                page.mouse.click(683, 400)
                time.sleep(1)
            except: pass

        # Get title
        video_title = page.title().replace(' - YouTube', '').strip()
        print(f"  [YOUTUBE] Watching: {video_title[:60]}...")

        # === STEP 5: Watch with natural behavior ===
        watch_seconds = max(duration_minutes * 60, 20)
        start_time = time.time()
        last_log = start_time

        while time.time() - start_time < watch_seconds:
            r = random.random()
            if r < 0.08:
                page.mouse.wheel(0, random.randint(60, 150))
            elif r < 0.12:
                page.mouse.wheel(0, -random.randint(40, 100))
            elif r < 0.14:
                time.sleep(random.uniform(5.0, 15.0))

            time.sleep(random.uniform(5.0, 12.0))

            now = time.time()
            if now - last_log > 30:
                remaining = watch_seconds - (now - start_time)
                print(f"  [YOUTUBE] Watching... {remaining:.0f}s remaining")
                last_log = now

        total_watched = time.time() - start_time
        print(f"  [YOUTUBE] Done! Watched {total_watched:.0f}s")

        # === STEP 6: Report ===
        _close_browser(pw, browser, context)

        report = (
            f"[YOUTUBE] Video watched:\n"
            f"  Title: {video_title}\n"
            f"  Link: {video_url}\n"
            f"  Search: {search_term}\n"
            f"  Watch time: {total_watched:.0f}s ({total_watched/60:.1f} min)\n"
        )

        if workspace_dir:
            fname = f"youtube_{datetime.now().strftime('%Y%m%d_%H%M')}.md"
            fpath = os.path.join(workspace_dir, fname)
            with open(fpath, 'w', encoding='utf-8') as f:
                f.write(f"# YouTube Report\n{report}")
            report += f"\n  [SAVED] {fpath}"

        return report

    except Exception as e:
        _close_browser(pw, browser, context)
        return f"[YOUTUBE ERROR] {e}"


# =====================================================
# NEWS: RSS (lightweight, no browser)
# =====================================================

NEWS_FEEDS = {
    'vnexpress':   'https://vnexpress.net/rss/tin-moi-nhat.rss',
    'tuoitre':     'https://tuoitre.vn/rss/tin-moi-nhat.rss',
    'thanhnien':   'https://thanhnien.vn/rss/home.rss',
    'dantri':      'https://dantri.com.vn/rss/home.rss',
    'bbc_tech':    'https://feeds.bbci.co.uk/news/technology/rss.xml',
    'hackernews':  'https://hnrss.org/frontpage',
    'techcrunch':  'https://techcrunch.com/feed/',
}

def read_news(source=None, max_items=5):
    """Read news from RSS feeds (no browser)"""
    try:
        import feedparser

        if source and source.lower() in NEWS_FEEDS:
            feeds_to_read = {source.lower(): NEWS_FEEDS[source.lower()]}
        elif source:
            feeds_to_read = {source: source}
        else:
            feeds_to_read = {
                'vnexpress': NEWS_FEEDS['vnexpress'],
                'hackernews': NEWS_FEEDS['hackernews'],
            }

        lines = [f"[NEWS] {datetime.now().strftime('%Y-%m-%d %H:%M')}\n"]

        for name, url in feeds_to_read.items():
            feed = feedparser.parse(url)
            lines.append(f"  === {name.upper()} ===")
            for entry in feed.entries[:max_items]:
                title = entry.get('title', 'N/A')
                link = entry.get('link', '')
                pub = entry.get('published', '')[:16] if entry.get('published') else ''
                summary = entry.get('summary', '')
                summary = re.sub(r'<[^>]+>', '', summary)[:150]
                lines.append(f"  {pub} | {title}")
                if summary:
                    lines.append(f"    {summary}...")
                lines.append(f"    {link}")
                lines.append("")
            lines.append("")

        return '\n'.join(lines)
    except Exception as e:
        return f"[NEWS ERROR] {e}"


# =====================================================
# NEWS: Real Browser (Playwright)
# =====================================================

def browse_news_live(source='vnexpress', max_articles=3, workspace_dir=None,
                     keywords=None, duration_minutes=0):
    """
    Open real browser, go to news site, scroll and read articles.
    duration_minutes: reading time (0 = read articles then close, >0 = keep open X min)
    """
    pw = None
    browser = None
    try:
        urls = {
            'vnexpress':  'https://vnexpress.net',
            'tuoitre':    'https://tuoitre.vn',
            'thanhnien':  'https://thanhnien.vn',
            'dantri':     'https://dantri.com.vn',
            'bbc':        'https://www.bbc.com/news/technology',
            'hackernews': 'https://news.ycombinator.com',
            'techcrunch': 'https://techcrunch.com',
        }
        url = urls.get(source.lower(), source if source.startswith('http') else urls['vnexpress'])

        print(f"  [BROWSER] Opening {url}...")
        pw, browser, context = _get_browser()
        page = context.new_page()

        # Open homepage
        page.goto(url, wait_until='domcontentloaded', timeout=15000)
        time.sleep(2)

        # Slow natural scrolling (like a real person)
        print(f"  [BROWSER] Scrolling and reading...")
        for i in range(3):
            page.mouse.wheel(0, random.randint(300, 600))
            time.sleep(random.uniform(1.5, 3.0))

        # Find article links
        articles = []
        selectors_by_site = {
            'vnexpress':  'h3.title-news a, h2.title-news a',
            'tuoitre':    'h3 a, h2 a',
            'thanhnien':  'h3 a, h2 a',
            'dantri':     'h3 a, h2 a',
            'hackernews': '.titleline a',
            'bbc':        'h3 a',
            'techcrunch': 'h3 a',
        }
        selector = selectors_by_site.get(source.lower(), 'h3 a, h2 a')

        links = page.query_selector_all(selector)
        for link in links[:max_articles * 5]:  # Scan more to filter
            title = link.inner_text().strip()
            href = link.get_attribute('href') or ''
            if title and len(title) > 10 and href:
                # Keyword filter
                if keywords:
                    title_lower = title.lower()
                    if not any(kw.lower() in title_lower for kw in keywords):
                        continue
                if not href.startswith('http'):
                    href = url.rstrip('/') + '/' + href.lstrip('/')
                articles.append({'title': title, 'url': href})
            if len(articles) >= max_articles:
                break

        if keywords and not articles:
            browser.close(); pw.stop()
            kw_str = ', '.join(keywords) if keywords else ''
            return f"[NEWS] No articles found with keywords: {kw_str}"

        # Read each article
        report_lines = [
            f"# News Report - {source.upper()}",
            f"Date: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
            f"Source: {url}",
            f"Keywords: {', '.join(keywords) if keywords else 'All'}",
            "",
        ]

        start_time = time.time()
        total_seconds = duration_minutes * 60

        for i, article in enumerate(articles, 1):
            print(f"  [BROWSER] Reading article {i}/{len(articles)}: {article['title'][:60]}...")
            try:
                page.goto(article['url'], wait_until='domcontentloaded', timeout=15000)
                time.sleep(random.uniform(2.0, 4.0))

                # NATURAL scrolling - simulate real human reading behavior
                # Người thật cuộn rất chậm: 80-200px (1-3 dòng), dừng 3-8 giây đọc
                page_height = page.evaluate('document.body.scrollHeight')
                scroll_pos = 0
                while scroll_pos < min(page_height, 5000):
                    # Cuộn NHỎ: 80-180px (1-2 dòng text)
                    step = random.randint(80, 180)
                    page.mouse.wheel(0, step)
                    scroll_pos += step

                    # Dừng ĐỌC: 3-8 giây (người thật cần thời gian đọc)
                    time.sleep(random.uniform(3.0, 8.0))

                    # 25% chance cuộn ngược lên đọc lại (rất tự nhiên)
                    if random.random() < 0.25:
                        back = random.randint(60, 150)
                        page.mouse.wheel(0, -back)
                        scroll_pos -= back
                        time.sleep(random.uniform(2.0, 5.0))

                    # 10% chance dừng lâu hơn (như suy nghĩ, đọc kỹ)
                    if random.random() < 0.10:
                        time.sleep(random.uniform(5.0, 12.0))

                    # Đôi khi cuộn nhanh hơn 1 chút (skip quảng cáo/ảnh)
                    if random.random() < 0.15:
                        page.mouse.wheel(0, random.randint(200, 350))
                        scroll_pos += 300
                        time.sleep(random.uniform(0.5, 1.5))

                # Extract article content
                body = (page.query_selector('article') or
                        page.query_selector('.fck_detail') or
                        page.query_selector('.detail-content') or
                        page.query_selector('main') or
                        page.query_selector('body'))

                content = body.inner_text() if body else ""
                content_lines = [l.strip() for l in content.split('\n') if l.strip() and len(l.strip()) > 15]
                content_clean = '\n'.join(content_lines[:30])

                report_lines.append(f"## {i}. {article['title']}")
                report_lines.append(f"Link: {article['url']}")
                report_lines.append(f"")
                report_lines.append(content_clean[:2000])
                report_lines.append("")
                report_lines.append("---")
                report_lines.append("")

            except Exception as e:
                report_lines.append(f"## {i}. {article['title']}")
                report_lines.append(f"[ERROR reading this article: {e}]")
                report_lines.append("")

        # If duration_minutes set, continue browsing until time is up
        elapsed = time.time() - start_time
        if total_seconds > 0 and elapsed < total_seconds:
            remaining = total_seconds - elapsed
            print(f"  [BROWSER] {remaining:.0f}s remaining - continuing to browse...")
            page.goto(url, wait_until='domcontentloaded', timeout=15000)
            time.sleep(2)

            while time.time() - start_time < total_seconds:
                # Lướt trang chủ CHẬM như người thật
                page.mouse.wheel(0, random.randint(80, 200))
                time.sleep(random.uniform(3.0, 7.0))

                # Đôi khi cuộn ngược lên xem lại thumbnail
                if random.random() < 0.15:
                    page.mouse.wheel(0, -random.randint(60, 150))
                    time.sleep(random.uniform(2.0, 4.0))

                # 20% click vào bài đọc thêm
                if random.random() < 0.20:
                    extra_links = page.query_selector_all(selector)
                    if extra_links:
                        try:
                            chosen = random.choice(extra_links[:15])
                            chosen.click()
                            time.sleep(random.uniform(3.0, 6.0))
                            # Đọc bài: cuộn CHẬM
                            for _ in range(random.randint(3, 8)):
                                page.mouse.wheel(0, random.randint(80, 180))
                                time.sleep(random.uniform(3.0, 7.0))
                                if random.random() < 0.2:
                                    page.mouse.wheel(0, -random.randint(50, 120))
                                    time.sleep(random.uniform(2.0, 4.0))
                            page.go_back()
                            time.sleep(random.uniform(2.0, 4.0))
                        except:
                            pass
                remaining = total_seconds - (time.time() - start_time)
                if remaining > 0:
                    print(f"  [BROWSER] {remaining:.0f}s remaining...")

        total_elapsed = time.time() - start_time
        print(f"  [BROWSER] Total reading time: {total_elapsed:.0f}s")

        # Close browser
        browser.close()
        pw.stop()
        print(f"  [BROWSER] Browser closed.")

        # Save report
        report_content = '\n'.join(report_lines)
        if workspace_dir:
            fname = f"news_{source}_{datetime.now().strftime('%Y%m%d_%H%M')}.md"
            fpath = os.path.join(workspace_dir, fname)
            with open(fpath, 'w', encoding='utf-8') as f:
                f.write(report_content)
            report_content += f"\n\n[SAVED] {fpath}"

        return report_content

    except Exception as e:
        try:
            if browser: browser.close()
            if pw: pw.stop()
        except: pass
        return f"[BROWSER ERROR] {e}"


# =====================================================
# GOOGLE TRENDS: RSS (lightweight, no browser)
# =====================================================

def google_trends(country='vietnam'):
    """Get Google Trends via RSS (no browser)"""
    try:
        import requests

        geo_map = {
            'vietnam': 'VN', 'vn': 'VN', 'us': 'US', 'usa': 'US',
            'japan': 'JP', 'korea': 'KR', 'global': '',
        }
        geo = geo_map.get(country.lower(), 'VN')
        url = f"https://trends.google.com/trending/rss?geo={geo}"

        headers = {'User-Agent': 'Mozilla/5.0'}
        r = requests.get(url, headers=headers, timeout=10)

        import feedparser
        feed = feedparser.parse(r.text)

        lines = [f"[GOOGLE TRENDS] {country.upper()} - {datetime.now().strftime('%Y-%m-%d %H:%M')}\n"]
        for i, entry in enumerate(feed.entries[:15], 1):
            title = entry.get('title', 'N/A')
            traffic = entry.get('ht_approx_traffic', 'N/A') if hasattr(entry, 'ht_approx_traffic') else ''
            lines.append(f"  {i:2d}. {title}" + (f" ({traffic})" if traffic else ""))

        if len(feed.entries) == 0:
            lines.append("  (No data available, try again later)")

        return '\n'.join(lines)
    except Exception as e:
        return f"[TRENDS ERROR] {e}"


# =====================================================
# GOOGLE TRENDS: Real Browser (Playwright)
# =====================================================

def browse_google_trends_live(country='vietnam', workspace_dir=None):
    """Open Google Trends with real browser, read, save report"""
    pw = None
    browser = None
    try:
        geo = {
            'vietnam':'VN','vn':'VN','us':'US','usa':'US',
            'japan':'JP','korea':'KR','global':''
        }.get(country.lower(), 'VN')
        url = f'https://trends.google.com/trending?geo={geo}'

        print(f"  [BROWSER] Opening Google Trends ({country})...")
        pw, browser, context = _get_browser()
        page = context.new_page()

        page.goto(url, wait_until='domcontentloaded', timeout=15000)
        time.sleep(3)

        # Dismiss consent
        _dismiss_consent(page)

        # Scroll to read
        for _ in range(3):
            page.mouse.wheel(0, random.randint(200, 400))
            time.sleep(random.uniform(1.0, 2.0))

        # Get page content
        content = page.inner_text('body')
        lines = [l.strip() for l in content.split('\n') if l.strip() and len(l.strip()) > 3]
        report = '\n'.join(lines[:40])

        browser.close()
        pw.stop()

        result = f"[GOOGLE TRENDS LIVE] {country.upper()}\n{report[:3000]}"

        if workspace_dir:
            fname = f"trends_{country}_{datetime.now().strftime('%Y%m%d_%H%M')}.md"
            fpath = os.path.join(workspace_dir, fname)
            with open(fpath, 'w', encoding='utf-8') as f:
                f.write(result)
            result += f"\n\n[SAVED] {fpath}"

        return result

    except Exception as e:
        try:
            if browser: browser.close()
            if pw: pw.stop()
        except: pass
        return f"[TRENDS ERROR] {e}"


# =====================================================
# BROWSER: Read web page content (requests, no Playwright)
# =====================================================

def browse_and_read(url, wait_seconds=3):
    """Fetch web page and extract text content (no browser)"""
    try:
        import requests
        from bs4 import BeautifulSoup

        headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
        r = requests.get(url, headers=headers, timeout=15)
        r.encoding = r.apparent_encoding

        soup = BeautifulSoup(r.text, 'html.parser')

        # Remove script, style, nav, footer
        for tag in soup(['script', 'style', 'nav', 'footer', 'header', 'aside']):
            tag.decompose()

        title = soup.title.string if soup.title else "N/A"

        text = soup.get_text(separator='\n', strip=True)

        lines = [l.strip() for l in text.split('\n') if l.strip() and len(l.strip()) > 10]
        content = '\n'.join(lines[:50])

        if len(content) > 3000:
            content = content[:3000] + "\n... (truncated)"

        return (
            f"[WEB] {url}\n"
            f"[TITLE] {title}\n"
            f"[CONTENT]\n{content}"
        )
    except Exception as e:
        return f"[WEB ERROR] {e}"


# =====================================================
# MORNING REPORT: Combined summary
# =====================================================

def morning_report(workspace_dir):
    """Generate combined report: news, trends"""
    lines = [
        f"{'='*60}",
        f"  MORNING REPORT - {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        f"{'='*60}",
        "",
    ]

    # News
    lines.append(">>> LATEST NEWS <<<")
    lines.append(read_news(max_items=3))

    # Google Trends
    lines.append("\n>>> GOOGLE TRENDS <<<")
    lines.append(google_trends('vietnam'))

    # Save report
    report_file = os.path.join(workspace_dir, f"report_{datetime.now().strftime('%Y%m%d')}.md")
    report_content = '\n'.join(lines)

    with open(report_file, 'w', encoding='utf-8') as f:
        f.write(report_content)

    return report_content + f"\n\n[SAVED] {report_file}"
