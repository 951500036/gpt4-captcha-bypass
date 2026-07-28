import os
import sys
import time
import ssl
import smtplib
import threading
from datetime import datetime, timedelta
from email.message import EmailMessage
from bs4 import BeautifulSoup
from selenium import webdriver
from selenium.webdriver.chrome.options import Options as ChromeOptions
from selenium.webdriver.firefox.options import Options as FirefoxOptions
from selenium.common.exceptions import TimeoutException, WebDriverException

# Reconfigure stdout to use UTF-8 to avoid UnicodeEncodeError in Windows CMD
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

# Target URBTIX event URL (Default to Louis Koo show)
DEFAULT_URL = 'https://www.urbtix.hk/event-detail/15261/'

# SMTP Configurations
SMTP_HOST = 'smtp.qq.com'
SMTP_PORT = 465
SMTP_USER = '951500036@qq.com'
SMTP_PASS = 'esjciqihgqczbcdi'
FROM_EMAIL = '951500036@qq.com'
TO_EMAILS = ['951500036@qq.com', 'fp17364713742@foxmail.com', '274807763@qq.com', '919778915@qq.com']

# Refresh interval (20 seconds)
INTERVAL = 20

# Thread-safe structures for Night-time alert control (21:00 PM to 08:00 AM)
_night_alert_lock = threading.Lock()
_night_alert_sent = False
_last_night_date = None

def now():
    return datetime.now().strftime('%Y-%m-%d %H:%M:%S')

def is_night_period():
    current_hour = datetime.now().hour
    return current_hour >= 21 or current_hour < 8

def can_send_night_warning():
    """
    Checks if a warning alert email can be sent under the night-time constraint:
    Between 21:00 PM and 08:00 AM, send exactly ONE warning email per night period,
    then suppress further warning emails and silently self-heal.
    """
    global _night_alert_sent, _last_night_date
    if not is_night_period():
        with _night_alert_lock:
            _night_alert_sent = False
            _last_night_date = None
        return True
        
    now_dt = datetime.now()
    if now_dt.hour < 8:
        night_start_date = (now_dt - timedelta(days=1)).strftime('%Y-%m-%d')
    else:
        night_start_date = now_dt.strftime('%Y-%m-%d')
        
    with _night_alert_lock:
        if _last_night_date != night_start_date:
            _night_alert_sent = False
            _last_night_date = night_start_date
            
        if _night_alert_sent:
            return False
            
        _night_alert_sent = True
        return True

def send_alert(subject: str, body: str):
    msg = EmailMessage()
    msg['Subject'] = subject
    msg['From'] = FROM_EMAIL
    msg['To'] = ', '.join(TO_EMAILS)
    msg.set_content(body)
    
    context = ssl.create_default_context()
    try:
        with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, context=context, timeout=30) as server:
            server.login(SMTP_USER, SMTP_PASS)
            server.send_message(msg, to_addrs=TO_EMAILS)
        print(f"[{now()}] Email alert successfully sent to all four mailboxes.")
    except Exception as e:
        print(f"[{now()}] Failed to send email alert: {e}")

def parse_ticket_status(html: str):
    """
    Strictest possible parser to eliminate all false positives.
    Checks for the specific DOM components of URBTIX (Maoyan ticketing system).
    """
    soup = BeautifulSoup(html, "html.parser")
    
    # Check if the page is blocked/blank/loading
    body_text = soup.body.get_text() if soup.body else ""
    if not body_text or len(body_text.strip()) < 200 or "城市售票网" not in body_text:
        return 'blocked_or_blank', [], []

    if "等候登入" in body_text or "Waiting for Access" in body_text:
        return 'in_queue', [], []

    if "TencentCaptcha" in html or "captcha" in html.lower() or "尝试太多了" in body_text:
        return 'blocked_or_blank', [], []
        
    perf_wrapper = soup.find(class_="available-performance-wrapper")
    if not perf_wrapper:
        return 'blocked_or_blank', [], []
        
    items = perf_wrapper.find_all(class_="item-container")
    if not items:
        return 'blocked_or_blank', [], []
        
    available_sessions = []
    sold_out_sessions = []
    
    for item in items:
        classes = item.get("class", [])
        is_disabled = "item-disabled" in classes
        
        # Check sold out tag
        sold_out_tag = item.find(class_="sold-out-tag")
        has_sold_out_text = "售罄" in item.get_text() or (sold_out_tag and "售罄" in sold_out_tag.get_text())
        
        # Check buy icon
        buy_icon = item.find(class_="buy-icon")
        buy_icon_disabled = True
        if buy_icon:
            buy_classes = buy_icon.get("class", [])
            aria_disabled = buy_icon.get("aria-disabled", "true")
            buy_icon_disabled = "disabled" in buy_classes or aria_disabled == "true"
            
        # Extract session time info
        time_wrapper = item.find(class_="time-wrapper")
        date_str, weekday_str, time_str = "", "", ""
        if time_wrapper:
            date_el = time_wrapper.find(class_="date")
            weekday_el = time_wrapper.find(class_="week-day")
            time_el = time_wrapper.find(class_="time")
            if date_el: date_str = date_el.get_text(strip=True)
            if weekday_el: weekday_str = weekday_el.get_text(strip=True)
            if time_el: time_str = time_el.get_text(strip=True)
            
        session_info = f"{date_str} ({weekday_str}) {time_str}"
        
        # Absolute verification of ticket availability
        if not is_disabled and not has_sold_out_text and not buy_icon_disabled:
            available_sessions.append(session_info)
        else:
            sold_out_sessions.append(session_info)
            
    return 'parsed', available_sessions, sold_out_sessions

def make_chrome():
    chrome_options = ChromeOptions()
    chrome_options.add_argument("--window-size=1280,1024")
    # Anti-detect features to bypass Tencent Captcha/WAF smoothly
    chrome_options.add_experimental_option("excludeSwitches", ["enable-automation"])
    chrome_options.add_experimental_option('useAutomationExtension', False)
    
    driver = webdriver.Chrome(options=chrome_options)
    
    # Spoof navigator.webdriver to undefined
    driver.execute_cdp_cmd("Page.addScriptToEvaluateOnNewDocument", {
        "source": """
            Object.defineProperty(navigator, 'webdriver', {
                get: () => undefined
            })
        """
    })
    driver.set_page_load_timeout(45)
    return driver

def make_chrome_headless():
    chrome_options = ChromeOptions()
    chrome_options.add_argument("--window-size=1280,1024")
    # Anti-detect features to bypass Tencent Captcha/WAF smoothly
    chrome_options.add_experimental_option("excludeSwitches", ["enable-automation"])
    chrome_options.add_experimental_option('useAutomationExtension', False)
    
    driver = webdriver.Chrome(options=chrome_options)
    
    # Spoof navigator.webdriver to undefined
    driver.execute_cdp_cmd("Page.addScriptToEvaluateOnNewDocument", {
        "source": """
            Object.defineProperty(navigator, 'webdriver', {
                get: () => undefined
            })
        """
    })
    driver.set_page_load_timeout(45)
    return driver

def make_firefox_fallback():
    firefox_options = FirefoxOptions()
    firefox_options.set_preference("dom.webdriver.enabled", False)
    firefox_options.set_preference("useAutomationExtension", False)
    driver = webdriver.Firefox(options=firefox_options)
    driver.set_page_load_timeout(45)
    return driver

def main():
    print("="*60)
    print("      城市售票网（URBTIX）本地极精准高频监控脚本 (20秒刷新 - 自带静默自愈版)")
    print("="*60)
    
    # Check if there is an argument that looks like a URL
    url_arg = [arg for arg in sys.argv[1:] if arg.startswith("http")]
    user_input = ""
    interactive_mode = False
    
    if url_arg:
        user_input = url_arg[0]
    elif sys.stdin.isatty() and "--daemon" not in sys.argv:
        interactive_mode = True
        print("请输入你想监控的 URBTIX 网页链接（例如 https://www.urbtix.hk/event-detail/XXXXX/）")
        print("如直接按【回车（Enter）】，将默认监控古天乐演唱会。")
        print("="*60)
        try:
            user_input = input("👉 请输入或粘贴链接: ").strip()
        except (EOFError, Exception):
            pass
            
    url_to_monitor = user_input if user_input else DEFAULT_URL
    print(f"\n[{now()}] 监控目标链接: {url_to_monitor}")
    
    if interactive_mode:
        # Interactive start prompts for initial user slide puzzle bypass helper
        driver = None
        try:
            print(f"[{now()}] 正在启动 Google Chrome 浏览器...")
            driver = make_chrome()
            print(f"[{now()}] Google Chrome 启动成功！")
        except Exception as e:
            print(f"[{now()}] 启动 Chrome 失败 ({e})。尝试启动 Firefox 作为备用...")
            try:
                driver = make_firefox_fallback()
                print(f"[{now()}] Firefox 启动成功！")
            except Exception as e2:
                print(f"[{now()}] 错误: 无法启动任何浏览器: {e2}")
                sys.exit(1)
                
        try:
            print(f"[{now()}] 正在加载监控页面: {url_to_monitor}")
            driver.get(url_to_monitor)
            time.sleep(5)
            
            html = driver.page_source
            status, _, _ = parse_ticket_status(html)
            
            print("\n" + "="*60)
            if status == 'blocked_or_blank':
                print("⚠️ [检测提示] 页面尚未完全加载，或触发了腾讯验证码/WAF防护。")
                print("💡 请在弹出的浏览器窗口中查看，并手动完成验证滑块（若有）。")
            else:
                print("🟢 [成功加载] 浏览器已成功渲染出节目场次列表。")
            print("💡 验证通过或页面显示正常后，请在终端按【Enter】回车键开始自动监控...")
            print("="*60 + "\n")
            try:
                input("👉 验证完成后，请在此处按【Enter】开始监控...")
            except (EOFError, Exception):
                pass
        finally:
            try:
                driver.quit()
            except Exception:
                pass
                
    print(f"\n[{now()}] 开始高精度监控守护循环。每 {INTERVAL} 秒刷新一次...")
    
    driver = None
    last_state = None
    consecutive_blocks = 0
    exception_count = 0
    block_alert_sent = False
    exception_alert_sent = False
    status = None
    total_scans = 0
    
    while True:
        try:
            if driver is None:
                print(f"[{now()}] 正在初始化可视化浏览器窗口...", flush=True)
                try:
                    driver = make_chrome_headless()
                    print(f"[{now()}] 守护浏览器 (Chrome) 初始化完毕。", flush=True)
                except Exception as e:
                    print(f"[{now()}] 启动 Chrome 失败 ({e})。尝试启动 Firefox 作为备用...", flush=True)
                    try:
                        driver = make_firefox_fallback()
                        print(f"[{now()}] 守护浏览器 (Firefox) 初始化完毕。", flush=True)
                    except Exception as e2:
                        print(f"[{now()}] 启动守护浏览器异常: {e2}. 5秒后重试...", flush=True)
                        time.sleep(5)
                        continue
                    
                driver.get(url_to_monitor)
                time.sleep(10)
                
            # Perform scan
            if status != 'in_queue':
                driver.refresh()
                time.sleep(10)
            else:
                # If we are in the queue, sleep and wait for the page's auto-retry JS to proceed
                print(f"[{now()}] [排队中] 处于城市售票网等候登入队列中，保持页面不刷新以维持队列位置...", flush=True)
                time.sleep(10)
            
            total_scans += 1
            html = driver.page_source
            status, available_list, sold_out_list = parse_ticket_status(html)
            
            if status == 'in_queue':
                consecutive_blocks = 0  # It is queue page, not an actual block!
                print(f"[{now()}] [第 {total_scans} 次检测] 等候登入队列自动轮询中...", flush=True)
                time.sleep(5)
                continue
                
            if status == 'blocked_or_blank':
                consecutive_blocks += 1
                print(f"[{now()}] [第 {total_scans} 次检测] [提示] 网页加载为空、在加载中或触发验证码 (连续 {consecutive_blocks} 次)。", flush=True)
                
                if consecutive_blocks >= 15:
                    if not block_alert_sent:
                        subject = "🚨 URBTIX 监控异常提醒：检测到腾讯验证码阻断！"
                        body = (
                            f"【URBTIX 监控异常提醒】\n\n"
                            f"系统检测到监控的城市售票网页面【连续 15 次】触发腾讯滑动验证码或加载为空！\n"
                            f"此阻断需要手动介入，若在夜间请忽略，脚本会自动在后台持续静默重试恢复。\n\n"
                            f"链接: {url_to_monitor}\n"
                            f"提示时间: {now()}"
                        )
                        if can_send_night_warning():
                            send_alert(subject, body)
                        else:
                            print(f"[{now()}] 夜间时段(21:00-08:00)已发送过警告，本夜间不重复发送警告。将自主静默重试自愈...", flush=True)
                        block_alert_sent = True
                    time.sleep(15)
                else:
                    time.sleep(2)
                continue
                
            # Reset error counters on successful normal parse
            consecutive_blocks = 0
            block_alert_sent = False
            exception_count = 0
            exception_alert_sent = False
            
            total_count = len(available_list) + len(sold_out_list)
            print(f"[{now()}] [第 {total_scans} 次检测] 检测成功！共找到 {total_count} 个场次。", flush=True)
            
            if available_list:
                print(f"      🎉 [有票可购] 场次: {', '.join(available_list)}", flush=True)
                if last_state != 'available':
                    subject = "🚨 URBTIX 门票回流告警：监控演唱会有票啦！"
                    details = "\n".join([f"- {item}" for item in available_list])
                    body = (
                        f"【URBTIX 极速监控提醒】\n\n"
                        f"系统检测到你监控的城市售票网网页状态变为【有票可售】！\n"
                        f"可购场次:\n{details}\n\n"
                        f"抢票链接: {url_to_monitor}\n"
                        f"检测时间: {now()}\n\n"
                        f"请立即进入页面抢票下单！"
                    )
                    send_alert(subject, body)
                    last_state = 'available'
            else:
                if sold_out_list:
                    print(f"      ❌ [已售罄/无票] 场次: {', '.join(sold_out_list)}", flush=True)
                last_state = 'sold_out'
                
        except (TimeoutException, WebDriverException) as e:
            exception_count += 1
            print(f"[{now()}] 浏览器加载异常 (连续 {exception_count} 次): {e}. 自动关闭并重建浏览器自愈...", flush=True)
            try:
                if driver is not None:
                    driver.quit()
            except Exception:
                pass
            driver = None
            
            if exception_count >= 15:
                if not exception_alert_sent:
                    subject = "🚨 URBTIX 监控异常提醒：监控发生加载异常！"
                    body = (
                        f"【URBTIX 异常中断提醒】\n\n"
                        f"系统检测到监控连续 15 次发生浏览器加载异常！\n"
                        f"错误信息: {e}\n\n"
                        f"可能网络拥堵，脚本会在后台持续自愈重试，并在夜间限制警告发送。"
                    )
                    if can_send_night_warning():
                        send_alert(subject, body)
                    else:
                        print(f"[{now()}] 夜间时段(21:00-08:00)已发送过故障警告，本夜不重复报警，脚本继续自动重建修复中...", flush=True)
                    exception_alert_sent = True
            time.sleep(5)
            
        except Exception as e:
            print(f"[{now()}] 监控发生非预期故障: {e}. 5秒后尝试继续...", flush=True)
            time.sleep(5)
            
        time.sleep(INTERVAL)

if __name__ == '__main__':
    main()
