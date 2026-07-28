import os
import sys
import time
import ssl
import smtplib
from datetime import datetime
from email.message import EmailMessage
from bs4 import BeautifulSoup
from selenium import webdriver
from selenium.webdriver.chrome.options import Options as ChromeOptions
from selenium.webdriver.firefox.options import Options as FirefoxOptions
from selenium.webdriver.common.by import By
from selenium_stealth import stealth

# Ensure UTF-8 output on Windows
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

# SMTP Settings
SMTP_HOST = 'smtp.qq.com'
SMTP_PORT = 465
SMTP_USER = '951500036@qq.com'
SMTP_PASS = 'esjciqihgqczbcdi'
FROM_EMAIL = '951500036@qq.com'
TO_EMAILS = ['951500036@qq.com', 'fp17364713742@foxmail.com', '274807763@qq.com', '919778915@qq.com']

# Refresh interval: 20 seconds
INTERVAL = 20

# Target UUTIX details
TARGETS = [
    {"pid": "3832", "name": "张艺兴澳门演唱会 (3832)"},
    {"pid": "3796", "name": "谭咏麟香港演唱会 (3796)"},
    {"pid": "3761", "name": "SUPER JUNIOR-83z香港演唱会 (3761)"}
]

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

def make_chrome():
    chrome_options = ChromeOptions()
    chrome_options.add_argument("--window-size=1280,1024")
    
    # Custom persistent profile so session is saved across restarts!
    profile_dir = r"C:\Users\Administrator\.copilot\uutix_chrome_profile"
    chrome_options.add_argument(f"--user-data-dir={profile_dir}")
    
    # Anti-detect settings
    chrome_options.add_experimental_option("excludeSwitches", ["enable-automation"])
    chrome_options.add_experimental_option('useAutomationExtension', False)
    
    driver = webdriver.Chrome(options=chrome_options)
    
    # Inject selenium-stealth for flawless anti-automation bypass!
    stealth(driver,
        languages=["zh-HK", "zh", "en-US", "en"],
        vendor="Google Inc.",
        platform="Win32",
        webgl_vendor="Intel Inc.",
        renderer="Intel Iris OpenGL Engine",
        fix_hairline=True,
    )
    
    driver.set_page_load_timeout(35)
    return driver

def make_firefox_headless():
    opts = FirefoxOptions()
    opts.add_argument('--headless')
    # Spoof typical user agent
    opts.add_argument('--user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:109.0) Gecko/20100101 Firefox/119.0')
    driver = webdriver.Firefox(options=opts)
    driver.set_page_load_timeout(35)
    return driver

def parse_uutix_ticket(html: str):
    """
    Surgically precise and robust parser for UUTIX ticket page to eliminate all false alarms.
    Returns: (status, list of available tickets)
    """
    soup = BeautifulSoup(html, "html.parser")
    body_text = soup.body.get_text() if soup.body else ""
    
    # 1. Blocked or Blank Guards - check body_text only to avoid matching inline JS/scripts inside html!
    if not body_text or len(body_text.strip()) < 100:
        return 'blocked_or_blank', []
        
    for kw in ["當前購票人數過多", "請稍後重試", "尝试太多", "404"]:
        if kw in body_text:
            return 'blocked_or_blank', []
            
    available_tickets = []
    
    # 2. Check for Macau Ticket / Maoyan Table layout (Ticket_table)
    table = soup.find(class_=lambda x: x and "Ticket_table" in x)
    if table:
        rows = table.find_all("tr")
        for row in rows:
            btn = row.find("button")
            if not btn:
                continue
            is_disabled = btn.has_attr("disabled") or "disabled" in btn.get("class", [])
            btn_text = btn.get_text(strip=True)
            if not is_disabled and "售罄" not in btn_text and "缺貨" not in btn_text:
                tds = [td.get_text(strip=True) for td in row.find_all("td")]
                if len(tds) >= 3:
                    available_tickets.append(f"区域:{tds[1]} | 价格:{tds[2]} (状态:{btn_text})")
        if available_tickets:
            return 'parsed', available_tickets
            
    # 3. Check for URBTIX performance items (item-container)
    perf_wrapper = soup.find(class_="available-performance-wrapper")
    if perf_wrapper:
        items = perf_wrapper.find_all(class_="item-container")
        for item in items:
            classes = item.get("class", [])
            is_disabled = "item-disabled" in classes
            sold_out_tag = item.find(class_="sold-out-tag")
            has_sold_out_text = "售罄" in item.get_text() or (sold_out_tag and "售罄" in sold_out_tag.get_text())
            
            buy_icon = item.find(class_="buy-icon")
            buy_icon_disabled = True
            if buy_icon:
                buy_icon_disabled = "disabled" in buy_icon.get("class", []) or buy_icon.get("aria-disabled", "true") == "true"
                
            if not is_disabled and not has_sold_out_text and not buy_icon_disabled:
                time_wrapper = item.find(class_="time-wrapper")
                t_text = time_wrapper.get_text(strip=True) if time_wrapper else "默认场次"
                available_tickets.append(f"场次:{t_text}")
        if available_tickets:
            return 'parsed', available_tickets

    # 4. Check for general Maoyan card / sku items (sku, ticket-item, option, price, card)
    sku_elements = soup.find_all(class_=lambda x: x and any(keyword in x.lower() for keyword in ["sku", "ticket-item", "option", "price-item", "sku-item", "price-btn"]))
    for el in sku_elements:
        text_content = el.get_text(strip=True)
        if text_content and ("$" in text_content or "元" in text_content):
            # Check for sold out indicators inside this element or its parent
            sold_out_indicators = ["售罄", "缺貨", "缺货", "登记", "登記", "disabled", "sold-out", "sold out"]
            is_sold_out = any(ind in text_content.lower() for ind in sold_out_indicators)
            
            # Check parent element up to 2 levels to make sure we don't miss disabled status on container
            parent = el.parent
            for _ in range(2):
                if parent:
                    p_class = " ".join(parent.get("class", [])) if parent.get("class") else ""
                    if any(ind in p_class.lower() for ind in ["disabled", "sold-out"]):
                        is_sold_out = True
                        break
                    parent = parent.parent
                    
            if not is_sold_out:
                available_tickets.append(f"票档:{text_content}")
                
    if available_tickets:
        return 'parsed', list(set(available_tickets))
        
    # 5. Check active purchase button presence
    # Find text directly or in descendant nodes
    buy_buttons = soup.find_all(text=lambda t: t and any(kw in t for kw in ["立即購買", "立即購票", "選座購買", "選座購票", "下一步", "確認", "立即預訂"]))
    for btn in buy_buttons:
        parent = btn.parent
        is_btn_disabled = False
        for _ in range(3):
            if parent:
                p_class = " ".join(parent.get("class", [])) if parent.get("class") else ""
                p_disabled = parent.get("disabled") or parent.get("aria-disabled") == "true"
                if p_disabled or any(ind in p_class.lower() for ind in ["disabled", "sold-out", "soldout"]):
                    is_btn_disabled = True
                    break
                parent = parent.parent
        if not is_btn_disabled:
            available_tickets.append("检测到激活的购买/下一步按钮")
            
    if available_tickets:
        return 'parsed', list(set(available_tickets))
        
    return 'parsed', []

def check_and_perform_login(driver):
    """
    Fills credentials and logs in to UUTIX automatically.
    """
    try:
        inputs = driver.find_elements(By.TAG_NAME, "input")
        email_input = None
        pass_input = None
        for inp in inputs:
            itype = inp.get_attribute("type")
            if itype == "text":
                email_input = inp
            elif itype == "password":
                pass_input = inp
        
        if email_input and pass_input:
            email_input.clear()
            email_input.send_keys("fp951500036@foxmail.com")
            time.sleep(0.5)
            pass_input.clear()
            pass_input.send_keys("20020825fP")
            time.sleep(0.5)
            print(f"[{now()}] 账号密码输入成功！")
            
            submit_btn = None
            try:
                submit_btn = driver.find_element(By.CLASS_NAME, "submit-btn-login")
            except:
                pass
            if not submit_btn:
                buttons = driver.find_elements(By.TAG_NAME, "button")
                if buttons:
                    submit_btn = buttons[0]
                    
            if submit_btn:
                driver.execute_script("arguments[0].click();", submit_btn)
                print(f"[{now()}] 已自动点击登录按钮。")
                return True
        else:
            print(f"[{now()}] 未找到邮箱或密码输入框。")
    except Exception as login_err:
        print(f"[{now()}] 自动填充登录信息失败: {login_err}")
    return False

def main():
    print("="*70)
    print("      UUTIX 本地极精准高频监控脚本 (支持自动登录 + 双通道防护)")
    print("="*70)
    print("账号: fp951500036@foxmail.com")
    print("本监控支持【双通道检测】：")
    print("1. 浏览器通道：在前台 Chrome 中保持登录并刷新 /ticket?pId 选座页面。")
    print("2. 备用通道：在后台 Firefox Headless 中自动刷新公开发售页 /detail?pId 作为双重核对。")
    print("="*70 + "\n")
    
    print(f"[{now()}] 正在启动 Chrome 浏览器...")
    chrome_driver = None
    try:
        chrome_driver = make_chrome()
        first_url = f"https://www.uutix.com/ticket?pId={TARGETS[0]['pid']}"
        print(f"[{now()}] 正在尝试加载 UUTIX 页面: {first_url}")
        chrome_driver.get(first_url)
        time.sleep(5)
        
        # Check if redirected to login page
        current_url = chrome_driver.current_url
        if "passport" in current_url or "login" in current_url:
            print(f"[{now()}] 检测到需要登录。正在自动填写账号与密码...")
            check_and_perform_login(chrome_driver)
                
            print("\n" + "="*60)
            print("💡 [请在此刻操作浏览器]")
            print("1. 账号与密码已由脚本为您【自动填充】并提交。")
            print("2. 若浏览器弹出腾讯滑动拼图验证，请手动在浏览器中拖动完成。")
            print("3. 登录成功进入页面后，脚本将自动识别并开启监控，无需任何命令行操作！")
            print("="*60 + "\n")
            
            # Poll for successful login
            logged_in = False
            for _ in range(120): # Wait up to 120s
                try:
                    if not chrome_driver.window_handles:
                        break
                    curr_url = chrome_driver.current_url
                    if "ticket" in curr_url and "passport" not in curr_url:
                        print(f"[{now()}] 🎉 检测到成功登录并跳转！自动启动监控...")
                        logged_in = True
                        break
                except Exception:
                    pass
                time.sleep(1)
                
            if not logged_in:
                print(f"[{now()}] 未能在 120 秒内检测到登录跳转。")
                input("👉 请手动在浏览器内登录，完成后在此处按【Enter】回车开始监控...")
        else:
            print(f"[{now()}] 🎉 检测到已登录（已自动加载保存的浏览器 Session），开启监控！")
            
    except Exception as e:
        print(f"[{now()}] 启动 Chrome 失败: {e}。监控将采用后台免登录备用通道进行...")
        if chrome_driver:
            try: chrome_driver.quit() 
            except: pass
            chrome_driver = None
            
    print(f"\n[{now()}] 开始高频监控。每 {INTERVAL} 秒刷新一次...")
    
    last_states = {t["pid"]: 'sold_out' for t in TARGETS}
    firefox_driver = None
    
    while True:
        # Step A: Attempt Chrome (Logged-in Channel)
        if chrome_driver:
            for target in TARGETS:
                pid = target["pid"]
                name = target["name"]
                ticket_url = f"https://www.uutix.com/ticket?pId={pid}"
                
                try:
                    if not chrome_driver.window_handles:
                        print(f"[{now()}] 检测到 Chrome 浏览器已被手动关闭，切换为后台备用通道。")
                        chrome_driver = None
                        break
                        
                    chrome_driver.get(ticket_url)
                    time.sleep(5.0) # Wait for page rendering
                    
                    # Self-healing login: check if redirected back to login page
                    current_url = chrome_driver.current_url
                    if "passport" in current_url or "login" in current_url:
                        print(f"[{now()}] 检测到登录已失效，正在自动重新登录...")
                        check_and_perform_login(chrome_driver)
                        time.sleep(5)
                        continue
                    
                    body_text = chrome_driver.execute_script("return document.body ? document.body.innerText : '';") or ""
                    
                    # Blocked or Blank Guards
                    is_blocked = False
                    if not body_text or len(body_text.strip()) < 100:
                        is_blocked = True
                    for kw in ["當前購票人數過多", "請稍後重試", "尝试太多", "404"]:
                        if kw in body_text:
                            is_blocked = True
                            break
                    if is_blocked:
                        print(f"[{now()}] [{name}] Chrome 触发限流、加载为空或需要重登。切换备用通道核对...")
                        continue
                        
                    # Locate and loop dates/performances dynamically
                    date_els = chrome_driver.find_elements(By.CSS_SELECTOR, ".pc-select-list-wrap .item, .flex-left-wrapper .item, .select-list-wrap .item")
                    
                    all_available_for_show = []
                    all_scanned_details = []
                    
                    if date_els and len(date_els) > 1:
                        num_dates = len(date_els)
                        print(f"[{now()}] [{name}] 检测到多场次演出 (共 {num_dates} 个场次)，开始扫描所有场次及票档...", flush=True)
                        for idx in range(num_dates):
                            try:
                                # Re-locate elements to prevent StaleElementReferenceException
                                date_els = chrome_driver.find_elements(By.CSS_SELECTOR, ".pc-select-list-wrap .item, .flex-left-wrapper .item, .select-list-wrap .item")
                                if idx >= len(date_els):
                                    break
                                date_el = date_els[idx]
                                date_text = date_el.text.strip().replace("\n", " ")
                                
                                # Click the date via JavaScript
                                chrome_driver.execute_script("arguments[0].click();", date_el)
                                time.sleep(1.5)
                                
                                # Parse ticket tiers for this selected date
                                html = chrome_driver.page_source
                                soup = BeautifulSoup(html, "html.parser")
                                
                                ticket_list = soup.find(class_="ticket-multiple-list")
                                if ticket_list:
                                    ticket_items = ticket_list.find_all(class_="item-wrap")
                                    if not ticket_items:
                                        ticket_items = ticket_list.find_all(class_="item")
                                        
                                    for t_item in ticket_items:
                                        t_text = t_item.get_text(strip=True)
                                        if t_text and "$" in t_text:
                                            clean_t_text = t_text.replace("\n", " ").strip()
                                            
                                            # Check availability
                                            is_sold_out = any(ind in clean_t_text.lower() for ind in ["售罄", "缺貨", "缺货", "登记", "登記", "disabled", "sold-out", "sold out"])
                                            inner_item = t_item.find(class_="item") or t_item
                                            item_classes = inner_item.get("class", [])
                                            if any(ind in "".join(item_classes).lower() for ind in ["disabled", "stockout"]):
                                                is_sold_out = True
                                                
                                            all_scanned_details.append(f"[{date_text}] {clean_t_text}")
                                            if not is_sold_out:
                                                all_available_for_show.append(f"【日期】{date_text} | {clean_t_text}")
                            except Exception as date_ex:
                                print(f"[{now()}] [{name}] 扫描场次 {idx+1} 异常: {date_ex}")
                    else:
                        # Single-date show
                        date_text_el = chrome_driver.find_elements(By.CSS_SELECTOR, ".pc-select-list-wrap .item.selected, .flex-left-wrapper .item.selected, .select-list-wrap .item.selected, .date")
                        date_text = date_text_el[0].text.strip().replace("\n", " ") if date_text_el else "默认场次"
                        
                        html = chrome_driver.page_source
                        soup = BeautifulSoup(html, "html.parser")
                        
                        ticket_list = soup.find(class_="ticket-multiple-list")
                        if ticket_list:
                            ticket_items = ticket_list.find_all(class_="item-wrap")
                            if not ticket_items:
                                ticket_items = ticket_list.find_all(class_="item")
                                
                            for t_item in ticket_items:
                                t_text = t_item.get_text(strip=True)
                                if t_text and "$" in t_text:
                                    clean_t_text = t_text.replace("\n", " ").strip()
                                    
                                    # Check availability
                                    is_sold_out = any(ind in clean_t_text.lower() for ind in ["售罄", "缺貨", "缺货", "登记", "登記", "disabled", "sold-out", "sold out"])
                                    inner_item = t_item.find(class_="item") or t_item
                                    item_classes = inner_item.get("class", [])
                                    if any(ind in "".join(item_classes).lower() for ind in ["disabled", "stockout"]):
                                        is_sold_out = True
                                        
                                    all_scanned_details.append(f"[{date_text}] {clean_t_text}")
                                    if not is_sold_out:
                                        all_available_for_show.append(f"【日期】{date_text} | {clean_t_text}")
                                        
                    has_available_sku = len(all_available_for_show) > 0
                    print(f"[{now()}] [{name}] [Chrome] 扫描完毕。可用票档数: {len(all_available_for_show)}")
                    if all_scanned_details:
                        print(f"      所有扫描票档明细: {', '.join(all_scanned_details)}")
                        
                    if has_available_sku:
                        if last_states[pid] != 'available':
                            subject = f"🚨 【UUTIX 门票回流告警】{name} 有票可买啦！"
                            details = "\n".join([f"- {s}" for s in all_available_for_show])
                            body = (
                                f"【UUTIX 极速监控提醒】\n\n"
                                f"系统检测到您监控的演出【{name}】有门票回流！\n"
                                f"明细:\n{details}\n\n"
                                f"抢票链接: {ticket_url}\n"
                                f"检测时间: {now()}\n\n"
                                f"请立刻使用电脑进入 Chrome 网页或打开 APP 进行抢购！"
                            )
                            send_alert(subject, body)
                            last_states[pid] = 'available'
                    else:
                        last_states[pid] = 'sold_out'
                        
                except Exception as e:
                    print(f"[{now()}] [{name}] Chrome 刷新异常: {e}")
                    
        # Step B: Backup Headless Channel (Checks Public /detail page)
        try:
            if firefox_driver is None:
                firefox_driver = make_firefox_headless()
                
            for target in TARGETS:
                pid = target["pid"]
                name = target["name"]
                detail_url = f"https://www.uutix.com/detail?pId={pid}"
                
                try:
                    firefox_driver.get(detail_url)
                    time.sleep(3)
                    
                    text = firefox_driver.execute_script("return document.body ? document.body.innerText : '';") or ""
                    
                    # Guard block
                    if not text or len(text.strip()) < 150 or "當前購票人數過多" in text:
                        continue
                        
                    # Detail page has "缺貨登記" when sold out. 
                    has_unavail = "缺貨" in text or "缺货" in text or "售罄" in text or "登記" in text or "登记" in text
                    has_buy = any(kw in text for kw in ["立即購買", "立即购买", "選座購買", "选座购买", "立即預訂", "立即预订"])
                    
                    is_available = (not has_unavail) or has_buy
                    
                    print(f"[{now()}] [{name}] [Firefox备用] 缺货标记: {has_unavail} | 购票动作: {has_buy} -> 可购: {is_available}", flush=True)
                    
                    if is_available:
                        if last_states[pid] != 'available':
                            subject = f"🚨 【UUTIX 门票回流告警】{name} 状态变更为可购！"
                            body = (
                                f"【UUTIX 极速监控提醒 - 备用通道】\n\n"
                                f"系统检测到您监控的演出【{name}】公开详情页状态已变更为【可售/有票】！\n\n"
                                f"链接: {detail_url}\n"
                                f"检测时间: {now()}\n\n"
                                f"请立刻前往抢购！"
                            )
                            send_alert(subject, body)
                            last_states[pid] = 'available'
                    else:
                        last_states[pid] = 'sold_out'
                except Exception as ex:
                    print(f"[{now()}] [{name}] Firefox备用通道刷新异常: {ex}")
                    
        except Exception as e:
            print(f"[{now()}] Firefox 备用浏览器异常: {e}")
            try: firefox_driver.quit()
            except: pass
            firefox_driver = None
            
        time.sleep(INTERVAL)

if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print(f"\n[{now()}] 监控停止。")
