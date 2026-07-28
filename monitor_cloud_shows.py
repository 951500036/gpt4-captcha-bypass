import os
import sys
import time
import ssl
import smtplib
import threading
from datetime import datetime
from email.message import EmailMessage
from bs4 import BeautifulSoup
from selenium import webdriver
from selenium.webdriver.firefox.options import Options
from selenium.webdriver.common.by import By
from selenium.common.exceptions import TimeoutException, WebDriverException

# Ensure console output uses UTF-8 to prevent encoding crashes on Windows
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

# Target Configurations
SHOWS_TO_MONITOR = [
    {
        "id": "macau_kun",
        "name": "KUN 2026 澳门演唱会 (澳门售票网)",
        "url": "https://www.macauticket.com/TicketWeb2023/programme/P-056009?ticketSection=2026-08-02",
        "type": "macauticket"
    },
    {
        "id": "fantopia_kun",
        "name": "KUN 2026 澳门演唱会 (Fantopia)",
        "url": "https://www.fantopia.io/events-tickets?eventsKey=wov62b49&areaKey=SEs=",
        "type": "fantopia"
    },
    {
        "id": "fantopia_tws",
        "name": "TWS 2026 澳门演唱会 (Fantopia)",
        "url": "https://www.fantopia.io/events-tickets?eventsKey=dih64izh&areaKey=SEs=",
        "type": "fantopia"
    },
    {
        "id": "macau_itzy",
        "name": "ITZY 2026 澳门演唱会 (澳门售票网)",
        "url": "https://www.macauticket.com/TicketWeb2023/programme/P-055989",
        "type": "macauticket"
    },
    {
        "id": "macau_lay_zhang",
        "name": "张艺兴 2026 澳门演唱会 (澳门售票网)",
        "url": "https://www.macauticket.com/TicketWeb2023/programme/P-056010",
        "type": "macauticket"
    },
    # UUTIX Targets integrated into cloud shows monitor as requested
    {
        "id": "uutix_3832",
        "name": "张艺兴澳门演唱会 (UUTIX-3832)",
        "url": "https://www.uutix.com/detail?pId=3832",
        "type": "uutix"
    },
    {
        "id": "uutix_3796",
        "name": "谭咏麟香港演唱会 (UUTIX-3796)",
        "url": "https://www.uutix.com/detail?pId=3796",
        "type": "uutix"
    },
    {
        "id": "uutix_3761",
        "name": "SUPER JUNIOR-83z香港演唱会 (UUTIX-3761)",
        "url": "https://www.uutix.com/detail?pId=3761",
        "type": "uutix"
    }
]

# SMTP Configuration
SMTP_HOST = 'smtp.qq.com'
SMTP_PORT = 465
SMTP_USER = '951500036@qq.com'
SMTP_PASS = 'esjciqihgqczbcdi'
FROM_EMAIL = '951500036@qq.com'
TO_EMAILS = ['951500036@qq.com', 'fp17364713742@foxmail.com', '274807763@qq.com', '919778915@qq.com']

# Refresh interval (10 seconds for Macau/Fantopia, 20 seconds for UUTIX to avoid rate limit)
INTERVAL_DEFAULT = 10
INTERVAL_UUTIX = 20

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
        print(f"[{now()}] Email alert successfully sent to all four recipients.")
    except Exception as e:
        print(f"[{now()}] Failed to send email: {e}")

def make_driver():
    opts = Options()
    opts.add_argument('--headless')
    # Use standard Firefox User Agent
    opts.add_argument('--user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:109.0) Gecko/20100101 Firefox/119.0')
    driver = webdriver.Firefox(options=opts)
    driver.set_page_load_timeout(45) # Increased to 45 seconds for robustness
    return driver

def parse_macauticket(soup: BeautifulSoup):
    """
    Surgically precise parser for macauticket.com.
    Inspects the Ticket_table and checks each button's disabled state.
    """
    table = soup.find(class_=lambda x: x and "Ticket_table" in x)
    if not table:
        return 'loading_or_blocked', []
        
    rows = table.find_all("tr")
    available_tickets = []
    
    for row in rows:
        btn = row.find("button")
        if not btn:
            continue
            
        is_disabled = btn.has_attr("disabled")
        btn_text = btn.get_text(strip=True)
        
        # Safe-checking availability
        if not is_disabled and "售罄" not in btn_text and "缺货" not in btn_text:
            # Extract cells
            tds = [td.get_text(strip=True) for td in row.find_all("td")]
            if len(tds) >= 3:
                # Format: [Time] Section - Price
                info = f"【场次/票档】 时间:{tds[0]} | 区域:{tds[1]} | 价格:{tds[2]} (状态:{btn_text})"
                available_tickets.append(info)
                
    return 'parsed', available_tickets

def parse_fantopia_tier_card(card_soup: BeautifulSoup):
    """
    Helper to parse a single tier card on Fantopia.
    Returns (tier_name, price, is_available)
    """
    # 1. Tier Name
    title_el = card_soup.find(class_=lambda x: x and "text-base" in x and "font-bold" in x)
    tier_name = title_el.get_text(strip=True) if title_el else "Unknown Tier"
    
    # 2. Price
    price_el = card_soup.find("span", string=lambda t: t and "MOP" in t)
    if not price_el:
        price_el = card_soup.find(string=lambda t: t and "MOP" in t)
    price_str = price_el.get_text(strip=True) if price_el else "Unknown Price"
    
    # 3. Status text
    status_el = card_soup.find(class_=lambda x: x and "text-[#9D9DA3]" in x)
    status_text = status_el.get_text(strip=True) if status_el else ""
    
    # Analyze if available
    sold_out_keywords = ["缺貨", "缺货", "售罄", "sold", "out of stock"]
    is_sold_out = any(kw in status_text.lower() for kw in sold_out_keywords)
    is_available = not is_sold_out
    
    # Normalize price
    if price_str == "Unknown Price" and len(card_soup.get_text()) > 0:
        import re
        mop_match = re.search(r'[\d,]+\s*MOP', card_soup.get_text())
        if mop_match:
            price_str = mop_match.group(0)

    return tier_name, price_str, is_available, status_text

def monitor_single_show(show):
    show_id = show["id"]
    show_name = show["name"]
    show_url = show["url"]
    show_type = show["type"]
    
    print(f"[{now()}] [{show_name}] Thread started.", flush=True)
    
    driver = None
    last_state = 'sold_out'
    consecutive_errors = 0
    error_alert_sent = False
    
    # Use different intervals based on platform type
    sleep_interval = INTERVAL_UUTIX if show_type == "uutix" else INTERVAL_DEFAULT
    
    while True:
        try:
            if driver is None:
                driver = make_driver()
                print(f"[{now()}] [{show_name}] Headless browser launched.", flush=True)
                
            driver.get(show_url)
            time.sleep(6 if show_type != "uutix" else 3) # Wait for complete client-side JS rendering
            
            html = driver.page_source
            soup = BeautifulSoup(html, "html.parser")
            
            # Reset error counters on successful page load
            consecutive_errors = 0
            error_alert_sent = False
            
            if show_type == "macauticket":
                status, available_list = parse_macauticket(soup)
                if status == 'loading_or_blocked':
                    print(f"[{now()}] [{show_name}] Page loading or blocked. Retrying...", flush=True)
                    time.sleep(3)
                    continue
                    
                total_available = len(available_list)
                print(f"[{now()}] [{show_name}] Checked. Available tiers count: {total_available}", flush=True)
                
                if available_list:
                    if last_state != 'available':
                        subject = f"🚨 【回流告警】{show_name} 有票啦！"
                        details = "\n".join(available_list)
                        body = (
                            f"【澳门售票网 极速监控提醒】\n\n"
                            f"系统检测到您监控的演出【{show_name}】有门票回流！\n\n"
                            f"可购票档明细:\n{details}\n\n"
                            f"抢票链接: {show_url}\n"
                            f"检测时间: {now()}\n\n"
                            f"请立刻前往抢购！"
                        )
                        send_alert(subject, body)
                        last_state = 'available'
                else:
                    last_state = 'sold_out'
                    
            elif show_type == "fantopia":
                # For Fantopia, check for multiple dates and click through them
                date_buttons = driver.find_elements(By.XPATH, "//div[contains(@class, 'cursor-pointer') and .//div[contains(@class, 'whitespace-nowrap')]]")
                all_available_tickets = []
                
                if date_buttons:
                    num_dates = len(date_buttons)
                    for idx in range(num_dates):
                        date_buttons = driver.find_elements(By.XPATH, "//div[contains(@class, 'cursor-pointer') and .//div[contains(@class, 'whitespace-nowrap')]]")
                        if idx >= len(date_buttons):
                            break
                        btn = date_buttons[idx]
                        date_text = btn.find_element(By.CLASS_NAME, "whitespace-nowrap").text.strip()
                        
                        driver.execute_script("arguments[0].click();", btn)
                        time.sleep(1.5)
                        
                        current_soup = BeautifulSoup(driver.page_source, "html.parser")
                        cards = current_soup.find_all(class_=lambda x: x and "border-" in x and "rounded-xl" in x)
                        
                        for card in cards:
                            tier, price, is_avail, status_text = parse_fantopia_tier_card(card)
                            if is_avail:
                                all_available_tickets.append(f"【场次】 {date_text} | 票档: {tier} | 价格: {price}")
                else:
                    cards = soup.find_all(class_=lambda x: x and "border-" in x and "rounded-xl" in x)
                    for card in cards:
                        tier, price, is_avail, status_text = parse_fantopia_tier_card(card)
                        if is_avail:
                            all_available_tickets.append(f"【场次】 默认场次 | 票档: {tier} | 价格: {price}")
                            
                total_available = len(all_available_tickets)
                print(f"[{now()}] [{show_name}] Checked. Available tiers count: {total_available}", flush=True)
                
                if all_available_tickets:
                    if last_state != 'available':
                        subject = f"🚨 【回流告警】{show_name} 有票啦！"
                        details = "\n".join(all_available_tickets)
                        body = (
                            f"【Fantopia 极速监控提醒】\n\n"
                            f"系统检测到您监控的演出【{show_name}】有门票回流！\n\n"
                            f"可购票档明细:\n{details}\n\n"
                            f"抢票链接: {show_url}\n"
                            f"检测时间: {now()}\n\n"
                            f"请立刻前往抢购！"
                        )
                        send_alert(subject, body)
                        last_state = 'available'
                else:
                    last_state = 'sold_out'
                    
            elif show_type == "uutix":
                text = driver.execute_script("return document.body ? document.body.innerText : '';") or ""
                
                if not text or len(text.strip()) < 150 or "當前購票人數過多" in text:
                    print(f"[{now()}] [{show_name}] Page returned busy or empty. Skipping and retrying in next loop...", flush=True)
                    time.sleep(3)
                    continue
                    
                # Look for unavailable or buy indicators
                has_unavail = "缺貨" in text or "缺货" in text or "售罄" in text or "登記" in text or "登记" in text
                has_buy = any(kw in text for kw in ["立即購買", "立即购买", "選座購買", "选座购买", "立即預訂", "立即预订"])
                
                is_available = (not has_unavail) or has_buy
                print(f"[{now()}] [{show_name}] Checked. Has Sold-out marker: {has_unavail} | Has Buy keywords: {has_buy} -> Available: {is_available}", flush=True)
                
                if is_available:
                    if last_state != 'available':
                        subject = f"🚨 【UUTIX 云端回流告警】{show_name} 可购啦！"
                        body = (
                            f"【UUTIX 云端极速监控提醒】\n\n"
                            f"系统检测到您监控的演出【{show_name}】详情页状态已解除售罄登记！\n"
                            f"目前可能已重新【开售】或【有余票回流】！\n\n"
                            f"详情页链接: {show_url}\n"
                            f"检测时间: {now()}\n\n"
                            f"请立刻前往抢购！"
                        )
                        send_alert(subject, body)
                        last_state = 'available'
                else:
                    last_state = 'sold_out'
            
        except TimeoutException as e:
            consecutive_errors += 1
            print(f"[{now()}] [{show_name}] Page load timed out ({consecutive_errors} consecutive). Reusing browser...", flush=True)
            # Do NOT quit, do NOT set driver to None. We simply try again in the next loop on the same browser!
            if consecutive_errors >= 15:
                if not error_alert_sent:
                    subject = f"⚠️ 【监控故障】{show_name} 监控发生持续超时"
                    body = (
                        f"【云端监控故障提醒】\n\n"
                        f"您监控的演出【{show_name}】连续 15 次发生页面加载超时！\n"
                        f"可能该网站网络过慢或发生了拥堵，请检查运行状态。"
                    )
                    send_alert(subject, body)
                    error_alert_sent = True
                    
        except WebDriverException as e:
            consecutive_errors += 1
            print(f"[{now()}] [{show_name}] Browser/Network error ({consecutive_errors} consecutive): {e}. Re-initializing browser...", flush=True)
            try:
                if driver is not None:
                    driver.quit()
            except Exception as quit_err:
                print(f"[{now()}] [{show_name}] Failed to quit driver: {quit_err}", flush=True)
            driver = None
            
            if consecutive_errors >= 15:
                if not error_alert_sent:
                    subject = f"⚠️ 【监控故障】{show_name} 浏览器发生持续异常"
                    body = (
                        f"【云端监控故障提醒】\n\n"
                        f"您监控的演出【{show_name}】浏览器引擎连续 15 次发生异常！\n"
                        f"错误信息: {e}\n\n"
                        f"请检查网络或系统运行状态。"
                    )
                    send_alert(subject, body)
                    error_alert_sent = True
                time.sleep(10)
                
        except Exception as e:
            print(f"[{now()}] [{show_name}] Unexpected error: {e}", flush=True)
            
        time.sleep(sleep_interval)

def main():
    print("="*70)
    print("      云端 24H 极速门票回流监控系统 (已整合 UUTIX 监控 - 性能优化版)")
    print(f"      当前监控项目数: {len(SHOWS_TO_MONITOR)}")
    print(f"      默认轮询间隔: {INTERVAL_DEFAULT} 秒 | UUTIX 轮询间隔: {INTERVAL_UUTIX} 秒")
    print("="*70 + "\n")
    
    threads = []
    for show in SHOWS_TO_MONITOR:
        t = threading.Thread(target=monitor_single_show, args=(show,), name=show["id"])
        t.daemon = True
        t.start()
        threads.append(t)
        time.sleep(2) # Stagger start to prevent CPU/RAM spike
        
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print(f"\n[{now()}] Cloud monitors stopped by user.")

if __name__ == '__main__':
    main()
