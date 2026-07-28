import os
import sys
import time
import ssl
import smtplib
from datetime import datetime
from email.message import EmailMessage
from bs4 import BeautifulSoup
from selenium import webdriver
from selenium.webdriver.firefox.options import Options as FirefoxOptions
from selenium.common.exceptions import TimeoutException, WebDriverException

# Ensure console output uses UTF-8 on Windows
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

# Target URL
TARGET_URL = "https://www.studiocity-macau.com/en/events/2026-super-junior-83z-fancon-tour-1983-in-macau"

# SMTP Configuration
SMTP_HOST = 'smtp.qq.com'
SMTP_PORT = 465
SMTP_USER = '951500036@qq.com'
SMTP_PASS = 'esjciqihgqczbcdi'
FROM_EMAIL = '951500036@qq.com'
TO_EMAILS = ['951500036@qq.com', 'fp17364713742@foxmail.com', '274807763@qq.com', '919778915@qq.com']

# Check interval (20 seconds)
INTERVAL = 20

def now():
    return datetime.now().strftime('%Y-%m-%d %H:%M:%S')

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

def make_driver():
    opts = FirefoxOptions()
    opts.add_argument('--headless')
    opts.add_argument('--user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:109.0) Gecko/20100101 Firefox/119.0')
    driver = webdriver.Firefox(options=opts)
    driver.set_page_load_timeout(45) # Increased to 45 seconds
    return driver

def check_event_status(html: str):
    """
    Parses the HTML and determines if the ticket is available.
    Returns: (is_available, reason, list_of_triggers)
    """
    soup = BeautifulSoup(html, "html.parser")
    body_text = soup.body.get_text() if soup.body else ""
    
    # Standard check: if page is loading empty or extremely short, it's blocked or blank
    if not body_text or len(body_text.strip()) < 300:
        return False, "blank_or_blocked", []
        
    triggers = []
    
    # 1. Look for "(Sold out)" in text elements
    has_sold_out = False
    for el in soup.find_all(string=True):
        t = el.strip()
        # Ignore long javascript/JSON blocks
        if len(t) < 100 and "sold out" in t.lower():
            has_sold_out = True
            break
            
    if not has_sold_out:
        triggers.append("网页正文里未检测到 (Sold out) 售罄标识！状态疑似发生变更。")
        
    # 2. Check for buy/book now buttons inside main content area
    for tag in soup.find_all(["a", "button"]):
        text = tag.get_text(strip=True)
        href = tag.get("href", "")
        classes = tag.get("class", [])
        class_str = " ".join(classes) if classes else ""
        
        # Exclude general header floating Book Now button which is always there
        if "btn-headerBookNow" in class_str or "btn-bookNow" in class_str:
            continue
            
        if not text:
            continue
            
        text_lower = text.lower()
        
        # Avoid false positives like Terms or Conditions
        if "terms" in text_lower or "conditions" in text_lower or "entry" in text_lower:
            continue
            
        # Target keywords
        keywords = ["book now", "booknow", "buy ticket", "buy now", "立即预订", "立即预定", "立即购票", "立即購買", "立即購票"]
        if any(kw in text_lower for kw in keywords):
            triggers.append(f"检测到新增购买按钮/链接: Text='{text}' | Tag='{tag.name}' | Href='{href}' | Class='{class_str}'")
            
        # Or checking if any link to a Melco ticket subdomain appears (e.g. tickets.studiocity-macau.com)
        if href and "tickets.studiocity-macau.com" in href.lower():
            triggers.append(f"检测到新增售票链接指向 Studio City 购票系统: Href='{href}' | Text='{text}'")

    if triggers:
        return True, "available", triggers
        
    return False, "sold_out", []

def main():
    print("="*80)
    print("      新濠影滙 (Studio City Macau) SUPER JUNIOR-83z 门票监控系统 (性能优化版)")
    print("="*80)
    print(f"监控目标: {TARGET_URL}")
    print(f"轮询间隔: {INTERVAL} 秒")
    print("="*80 + "\n")
    
    driver = None
    last_state = 'sold_out'
    consecutive_errors = 0
    error_alert_sent = False
    
    while True:
        try:
            if driver is None:
                driver = make_driver()
                print(f"[{now()}] Headless Firefox browser initialized.", flush=True)
                
            driver.get(TARGET_URL)
            time.sleep(5)  # Wait for SPA client-side rendering
            
            html = driver.page_source
            is_available, status, triggers = check_event_status(html)
            
            if status == 'blank_or_blocked':
                print(f"[{now()}] [警告] 网页加载为空或被阻断。重试...", flush=True)
                time.sleep(3)
                continue
                
            consecutive_errors = 0
            error_alert_sent = False
            
            print(f"[{now()}] 刷新检测完毕. 是否有票: {is_available} | 售罄标存在: {status == 'sold_out'}", flush=True)
            
            if is_available:
                if last_state != 'available':
                    subject = "🚨 【新濠影滙 SUPER JUNIOR-83z 开售/回流告警】有票啦！"
                    details = "\n".join([f"- {t}" for t in triggers])
                    body = (
                        f"【Studio City 门票极速监控提醒】\n\n"
                        f"系统检测到您监控的 SUPER JUNIOR-83z 澳门站演出页面状态发生变更！\n"
                        f"可能已经【开启预订】或【开始售票/有门票回流】！\n\n"
                        f"检测到的触发信号:\n{details}\n\n"
                        f"监控页面链接: {TARGET_URL}\n"
                        f"检测时间: {now()}\n\n"
                        f"请立刻前往抢购！"
                    )
                    send_alert(subject, body)
                    last_state = 'available'
            else:
                last_state = 'sold_out'
                
        except TimeoutException as e:
            consecutive_errors += 1
            print(f"[{now()}] 页面加载超时 (连续 {consecutive_errors} 次). 保持并复用浏览器...", flush=True)
            if consecutive_errors >= 15:
                if not error_alert_sent:
                    subject = "⚠️ 【新濠影滙监控故障】页面加载持续超时"
                    body = (
                        f"【监控故障提醒】\n\n"
                        f"您监控的新濠影滙页面连续 15 次发生页面加载超时！\n"
                        f"可能该网站网络过慢，请检查运行状态。"
                    )
                    send_alert(subject, body)
                    error_alert_sent = True
                    
        except WebDriverException as e:
            consecutive_errors += 1
            print(f"[{now()}] 浏览器运行异常 (连续 {consecutive_errors} 次): {e}. 重新初始化...", flush=True)
            try:
                if driver is not None:
                    driver.quit()
            except Exception:
                pass
            driver = None
            
            if consecutive_errors >= 15:
                if not error_alert_sent:
                    subject = "⚠️ 【新濠影滙监控故障】浏览器运行发生持续异常"
                    body = (
                        f"【监控故障提醒】\n\n"
                        f"您监控的新濠影滙页面连续 15 次发生浏览器运行错误！\n"
                        f"错误信息: {e}\n\n"
                        f"可能该网站对服务器节点进行了限制，请检查运行状态。"
                    )
                    send_alert(subject, body)
                    error_alert_sent = True
                time.sleep(10)
                
        except Exception as e:
            print(f"[{now()}] 监控循环发生非预期错误: {e}", flush=True)
            
        time.sleep(INTERVAL)

if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print(f"\n[{now()}] 监控停止。")
