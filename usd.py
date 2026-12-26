# "$HOME/rss/rss_venv/bin/python" -m pip install requests python-dotenv pytz lunarcalendar
import os
import time
from datetime import datetime, timedelta
import pytz
import requests
from dotenv import load_dotenv
from lunarcalendar import Converter, Solar

load_dotenv()

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_API_KEY")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")

OILPRICE_API_KEY = os.getenv("OILPRICE_API_KEY")
QWEATHER_API_KEY = os.getenv("QWEATHER_API_KEY")
QWEATHER_API_HOST = os.getenv("QWEATHER_API_HOST")

HONGKONG = pytz.timezone("Asia/Hong_Kong")
BEIJING = pytz.timezone("Asia/Shanghai")

BASE_DATE = datetime(2024, 12, 6, tzinfo=HONGKONG)

SINA_HEADERS = {
    "Referer": "https://finance.sina.com.cn",
    "User-Agent": "Mozilla/5.0",
}


def escape_markdown(text):
    text = str(text)
    for char in ["_", "*", "[", "`"]:
        text = text.replace(char, f"\\{char}")
    return text


def format_price(price, is_etf=False):
    try:
        price = float(price)
        return f"{price:.3f}" if is_etf else f"{price:.2f}"
    except (TypeError, ValueError):
        return "0.00"


def fetch_sina_parts(code):
    """获取一只代码的新浪行情字段。"""
    try:
        response = requests.get(
            f"https://hq.sinajs.cn/list={code}",
            headers=SINA_HEADERS,
            timeout=10,
        )
        response.raise_for_status()

        if "=" not in response.text:
            return []

        value = (
            response.text.split("=", 1)[1]
            .strip()
            .strip('"')
            .strip(";")
        )

        return value.split(",") if value else []
    except Exception as e:
        print(f"新浪行情请求失败 {code}: {e}")
        return []


def fetch_sina_quotes(codes):
    """批量获取新浪行情。"""
    codes = [str(code).strip() for code in codes if str(code).strip()]
    if not codes:
        return {}

    url = "https://hq.sinajs.cn/list=" + ",".join(codes)

    try:
        response = requests.get(
            url,
            headers=SINA_HEADERS,
            timeout=10,
        )
        response.raise_for_status()

        result = {}

        for line in response.text.splitlines():
            if "=" not in line:
                continue

            left, right = line.split("=", 1)
            code = left.strip().replace("var hq_str_", "")
            value = right.strip().strip('"').strip(";")

            if value:
                result[code] = value.split(",")

        return result
    except Exception as e:
        print(f"新浪行情批量请求失败: {e}")
        return {}


def get_cities():
    """和风天气城市配置。"""
    return {
        "南昌": "101240101",
        "萍乡": "101240901",
    }


def send_to_telegram(message):
    url = (
        f"https://api.telegram.org/bot"
        f"{TELEGRAM_BOT_TOKEN}/sendMessage"
    )
    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "text": message,
        "parse_mode": "Markdown",
        "disable_web_page_preview": True,
    }

    try:
        with open("/tmp/usd_send.log", "a") as f:
            f.write(
                f"{datetime.now().strftime('%F %T')} "
                f"pid={os.getpid()} sending len={len(message)}\n"
            )

        response = requests.post(url, json=payload, timeout=10)

        with open("/tmp/usd_send.log", "a") as f:
            f.write(
                f"{datetime.now().strftime('%F %T')} "
                f"pid={os.getpid()} status={response.status_code}\n"
            )
    except Exception as e:
        with open("/tmp/usd_send.log", "a") as f:
            f.write(
                f"{datetime.now().strftime('%F %T')} "
                f"pid={os.getpid()} error={e}\n"
            )


def get_reminders():
    now = datetime.now(HONGKONG)
    solar_today = Solar(now.year, now.month, now.day)
    messages = []

    daily_reminder = os.getenv("DAILY_REMINDER", "")
    if daily_reminder:
        messages.append(daily_reminder)

    passport_reminder = os.getenv("PASSPORT_REMINDER", "")
    if passport_reminder:
        parts = passport_reminder.split(":", 1)
        if len(parts) == 2:
            try:
                interval = int(parts[0])
                reminder_msg = parts[1]

                if interval > 0:
                    days_since_base = (now - BASE_DATE).days
                    if days_since_base % interval == 0:
                        messages.append(reminder_msg)
            except ValueError:
                pass

    annual_reminders = os.getenv("ANNUAL_REMINDERS", "")
    if annual_reminders:
        for item in annual_reminders.split(";"):
            if not item.strip():
                continue

            parts = item.strip().split(":", 1)
            if len(parts) != 2:
                continue

            try:
                date_str, msg = parts
                month, day = map(int, date_str.split(","))
                if now.month == month and now.day == day:
                    messages.append(msg)
            except ValueError:
                pass

    specific_year_reminders = os.getenv(
        "SPECIFIC_YEAR_REMINDERS",
        "",
    )
    if specific_year_reminders:
        for item in specific_year_reminders.split(";"):
            if not item.strip():
                continue

            parts = item.strip().split(":", 1)
            if len(parts) != 2:
                continue

            try:
                date_str, msg = parts
                year, month, day = map(int, date_str.split(","))
                if (
                    now.year == year
                    and now.month == month
                    and now.day == day
                ):
                    messages.append(msg)
            except ValueError:
                pass

    monthly_reminder = os.getenv("MONTHLY_REMINDER", "")
    if monthly_reminder and now.day == 1:
        messages.append(monthly_reminder)

    lunar_birthdays = os.getenv("LUNAR_BIRTHDAYS", "")
    if lunar_birthdays:
        lunar_today = Converter.Solar2Lunar(solar_today)

        for item in lunar_birthdays.split(";"):
            if not item.strip():
                continue

            parts = item.strip().split(":", 1)
            if len(parts) != 2:
                continue

            try:
                date_str, msg = parts
                month, day = map(int, date_str.split(","))
                if (
                    lunar_today.month == month
                    and lunar_today.day == day
                ):
                    messages.append(msg)
            except ValueError:
                pass

    return messages


def get_tomorrow_rain_info():
    tomorrow_date = (
        datetime.now(BEIJING) + timedelta(days=1)
    ).strftime("%Y-%m-%d")

    rainy_cities = []

    rain_keywords = [
        "雨", "阵雨", "雷雨", "小雨", "中雨", "大雨", "毛毛雨",
        "rain", "shower", "storm", "drizzle", "thunder",
    ]
    snow_keywords = [
        "雪", "小雪", "中雪", "大雪", "阵雪", "雨夹雪",
        "snow", "sleet",
    ]
    severe_keywords = [
        "冰雹", "暴雪", "暴雨", "大风", "沙尘暴", "沙尘",
        "道路结冰", "结冰", "冰冻", "霜冻",
        "大雾", "浓雾", "强浓雾",
        "台风",
        "hail", "blizzard", "gale", "sandstorm", "freeze", "frost",
        "fog", "typhoon",
    ]

    for city_name, city_id in get_cities().items():
        try:
            url = f"https://{QWEATHER_API_HOST}/v7/weather/3d"
            params = {
                "location": city_id,
                "key": QWEATHER_API_KEY,
            }

            response = requests.get(url, params=params, timeout=10)
            response.raise_for_status()
            data = response.json()

            if data.get("code") != "200":
                print(
                    f"[API ERROR] {city_name}: "
                    f"{data.get('code')}-{data.get('message')}"
                )
                continue

            for daily_data in data["daily"]:
                if daily_data["fxDate"] != tomorrow_date:
                    continue

                weather_text = "".join([
                    daily_data.get("textDay", "").lower().strip(),
                    daily_data.get("textNight", "").lower().strip(),
                ])

                is_severe = any(
                    keyword.lower() in weather_text
                    for keyword in severe_keywords
                )
                is_rain = any(
                    keyword.lower() in weather_text
                    for keyword in rain_keywords
                )
                is_snow = any(
                    keyword.lower() in weather_text
                    for keyword in snow_keywords
                )

                if is_severe:
                    rainy_cities.append(
                        f"⚠️ *{city_name}："
                        f"{daily_data['textDay']}转"
                        f"{daily_data['textNight']}，"
                        f"气温 {daily_data['tempMin']}~"
                        f"{daily_data['tempMax']}℃（异常天气，注意防范）*"
                    )
                elif is_rain or is_snow:
                    rainy_cities.append(
                        f"*{city_name}："
                        f"{daily_data['textDay']}转"
                        f"{daily_data['textNight']}，"
                        f"气温 {daily_data['tempMin']}~"
                        f"{daily_data['tempMax']}℃*"
                    )
                break
            else:
                print(
                    f"[WARNING] {city_name} "
                    "未找到明日天气数据"
                )

        except requests.exceptions.RequestException as e:
            print(
                f"[NETWORK ERROR] "
                f"获取{city_name}天气失败: {e}"
            )
        except KeyError as e:
            print(
                f"[DATA ERROR] {city_name} "
                f"数据解析异常: 缺少字段 {e}"
            )

    if rainy_cities:
        return "\n".join(rainy_cities) + "\n"

    return ""


def format_cn_or_etf(code, name, is_etf=False):
    """格式化A股、ETF和沪深指数。"""
    try:
        quote = fetch_sina_quotes([code]).get(code)

        if not quote:
            return f"⚠️ 获取 {escape_markdown(name)} 数据失败\n"

        if code.startswith("sh") or code.startswith("sz"):
            if code.startswith(("sh510", "sh512", "sh515",
                                "sh516", "sz159", "sz16")):
                is_etf = True

        if code.startswith(("sh000", "sz399")):
            if len(quote) < 4:
                return f"⚠️ 获取 {escape_markdown(name)} 数据失败\n"

            price = float(quote[1])
            prev_close = float(quote[2])
        else:
            if len(quote) < 32:
                return f"⚠️ 获取 {escape_markdown(name)} 数据失败\n"

            price = float(quote[3])
            prev_close = float(quote[2])

        change = price - prev_close
        change_percent = (
            change / prev_close * 100
            if prev_close
            else 0
        )

        if change > 0:
            emoji = "🔴"
            sign = "+"
        elif change < 0:
            emoji = "🔵"
            sign = "-"
        else:
            emoji = "🟡"
            sign = ""

        price_str = format_price(price, is_etf=is_etf)

        return (
            f"{emoji} {escape_markdown(name)}: "
            f"*{escape_markdown(price_str)}* "
            f"(*{sign}{escape_markdown(f'{abs(change_percent):.2f}%')}*, "
            f"{sign}{escape_markdown(format_price(abs(change), is_etf))})\n"
        )

    except Exception as e:
        print(f"获取 {name} 数据异常: {e}")
        return ""


def get_cn_stock(code, name):
    return format_cn_or_etf(code, name)


def get_etf_stock(code, name):
    return format_cn_or_etf(code, name, is_etf=True)


def get_ci_stock(code, name):
    return format_cn_or_etf(code, name)


def format_sina_us_index(code, name):
    """格式化新浪纳斯达克、道琼斯指数行情。"""
    quote = fetch_sina_parts(code)

    if not quote or len(quote) <= 26:
        return f"⚠️ 获取 {escape_markdown(name)} 数据失败\n"

    try:
        price = float(quote[1])
        prev_close = float(quote[26])

        change = price - prev_close
        change_percent = change / prev_close * 100 if prev_close else 0

        if change > 0:
            emoji, sign = "🔴", "+"
        elif change < 0:
            emoji, sign = "🔵", "-"
        else:
            emoji, sign = "🟡", ""

        return (
            f"{emoji} {escape_markdown(name)}: "
            f"*{escape_markdown(f'{price:.2f}')}* "
            f"(*{sign}{escape_markdown(f'{abs(change_percent):.2f}%')}*, "
            f"{sign}{escape_markdown(f'{abs(change):.2f}')})\n"
        )
    except (IndexError, TypeError, ValueError) as e:
        print(f"解析美股指数 {name} 失败: {e}")
        return ""


def get_usa_index(code, name):
    return format_sina_us_index(code, name)


def get_hk_index(code, name):
    """格式化恒生指数。"""
    quote = fetch_sina_parts("rt_hkHSI")

    if not quote or len(quote) < 9:
        return f"⚠️ 获取 {escape_markdown(name)} 数据失败\n"

    try:
        price = float(quote[2])
        prev_close = float(quote[3])
        change = float(quote[7])
        change_percent = float(quote[8])

        if change > 0:
            emoji = "🔴"
            sign = "+"
        elif change < 0:
            emoji = "🔵"
            sign = "-"
        else:
            emoji = "🟡"
            sign = ""

        return (
            f"{emoji} {escape_markdown(name)}: "
            f"*{escape_markdown(f'{price:.2f}')}* "
            f"(*{sign}{escape_markdown(f'{abs(change_percent):.2f}%')}*, "
            f"{sign}{escape_markdown(f'{abs(change):.2f}')})\n"
        )
    except (IndexError, TypeError, ValueError) as e:
        print(f"解析恒生指数失败: {e}")
        return ""


def get_gold_data_formatted():
    """
    hf_XAU 为新浪国际现货黄金，单位为美元。
    hf_AUTD 已经空值，因此不能用作上海 Au99.99。
    """
    quote = fetch_sina_parts("hf_XAU")

    if not quote or len(quote) < 11:
        return "⚠️ 黄金数据: 数据暂不可用\n"

    try:
        price = float(quote[0])
        prev_close = float(quote[7])
        change = price - prev_close
        change_percent = (
            change / prev_close * 100
            if prev_close
            else 0
        )

        if change > 0:
            emoji = "🔴"
            sign = "+"
        elif change < 0:
            emoji = "🔵"
            sign = "-"
        else:
            emoji = "🟡"
            sign = ""

        return (
            f"{emoji} 国际黄金: "
            f"*{escape_markdown(f'{price:.2f}')}* "
            f"(*{sign}{escape_markdown(f'{abs(change_percent):.2f}%')}*, "
            f"{sign}{escape_markdown(f'{abs(change):.2f}')})\n"
        )
    except (IndexError, TypeError, ValueError) as e:
        print(f"解析黄金数据失败: {e}")
        return ""


def get_usd_cny_formatted():
    quote = fetch_sina_parts("fx_susdcny")

    if not quote or len(quote) < 3:
        return "⚠️ USD/CNY: 数据暂不可用\n"

    try:
        price = float(quote[1])
        prev_close = float(quote[2])
        change = price - prev_close
        change_percent = (
            change / prev_close * 100
            if prev_close
            else 0
        )

        if change > 0:
            emoji = "🔴"
            sign = "+"
        elif change < 0:
            emoji = "🔵"
            sign = "-"
        else:
            emoji = "🟡"
            sign = ""

        return (
            f"{emoji} USD/CNY: "
            f"*{escape_markdown(f'{price:.4f}')}* "
            f"(*{sign}{escape_markdown(f'{abs(change_percent):.2f}%')}*, "
            f"{sign}{escape_markdown(f'{abs(change):.4f}')})\n"
        )
    except (IndexError, TypeError, ValueError) as e:
        print(f"解析美元人民币汇率失败: {e}")
        return ""


def get_dxy_sina():
    """从新浪获取美元指数。"""
    try:
        response = requests.get(
            "https://hq.sinajs.cn/list=DINIW",
            headers=SINA_HEADERS,
            timeout=10,
        )
        response.raise_for_status()

        if "=" not in response.text:
            return None

        content = (
            response.text.split("=", 1)[1]
            .strip()
            .strip('"')
            .strip(";")
        )
        parts = content.split(",")

        if len(parts) < 11:
            return None

        prev_close = float(parts[7])
        price = float(parts[1])

        return {
            "price": price,
            "prev_close": prev_close,
        }
    except Exception as e:
        print(f"获取美元指数失败: {e}")
        return None


def format_dxy():
    data = get_dxy_sina()

    if not data:
        return "⚠️ 美元指数: 数据暂不可用\n"

    price = data["price"]
    prev_close = data["prev_close"]
    change = price - prev_close
    change_percent = (
        change / prev_close * 100
        if prev_close
        else 0
    )

    if change > 0:
        emoji = "🔴"
        sign = "+"
    elif change < 0:
        emoji = "🔵"
        sign = "-"
    else:
        emoji = "🟡"
        sign = ""

    return (
        f"{emoji} 美元指数: "
        f"*{escape_markdown(f'{price:.2f}')}* "
        f"(*{sign}{escape_markdown(f'{abs(change_percent):.2f}%')}*, "
        f"{sign}{escape_markdown(f'{abs(change):.2f}')})\n"
    )


def format_oil_price(code, name):
    """格式化布伦特原油。"""
    try:
        url = (
            "https://api.oilpriceapi.com/v1/prices/latest"
            f"?by_code={code}"
        )
        headers = {
            "Authorization": f"Token {OILPRICE_API_KEY}"
        }

        response = requests.get(url, headers=headers, timeout=10)
        if response.status_code != 200:
            return ""

        data = response.json()
        price_data = data.get("data", {})
        price = float(price_data.get("price", 0))

        changes = price_data.get("changes", {})
        change_data = changes.get("24h", {})
        change = float(change_data.get("percent", 0))
        previous_price = float(
            change_data.get("previous_price", 0)
        )

        if price == 0:
            return f"⚠️ {escape_markdown(name)}: 数据暂不可用\n"

        change_amount = (
            price - previous_price
            if previous_price
            else price * (change / 100)
        )

        if change_amount > 0:
            emoji = "🔴"
            sign = "+"
        elif change_amount < 0:
            emoji = "🔵"
            sign = "-"
        else:
            emoji = "🟡"
            sign = ""

        return (
            f"{emoji} {escape_markdown(name)}: "
            f"*{escape_markdown(f'{price:.2f}')}* "
            f"(*{sign}{escape_markdown(f'{abs(change):.2f}%')}*, "
            f"{sign}{escape_markdown(f'{abs(change_amount):.2f}')})\n"
        )
    except Exception as e:
        print(f"格式化原油数据失败: {e}")
        return ""


def get_stock_list():
    stocks = []
    stock_str = os.getenv("STOCK_LIST", "")

    for item in stock_str.split(";"):
        if not item.strip():
            continue

        parts = item.strip().split(":", 1)
        if len(parts) == 2:
            stocks.append((parts[0].strip(), parts[1].strip()))

    return stocks


def get_etf_list():
    etfs = []
    etf_str = os.getenv("STOCK_ETF", "")

    for item in etf_str.split(";"):
        if not item.strip():
            continue

        parts = item.strip().split(":", 1)
        if len(parts) == 2:
            etfs.append((parts[0].strip(), parts[1].strip()))

    return etfs


def get_index_list():
    indexes = []
    index_str = os.getenv("INDEX_LIST", "")

    for item in index_str.split(";"):
        if not item.strip():
            continue

        parts = item.strip().split(":", 1)
        if len(parts) == 2:
            indexes.append((parts[0].strip(), parts[1].strip()))

    return indexes


def main():
    message_parts = []

    now = datetime.now(HONGKONG)
    weekday_map = {
        0: "一",
        1: "二",
        2: "三",
        3: "四",
        4: "五",
        5: "六",
        6: "日",
    }

    message_parts.append(
        f"*{now.year}年{now.month}月{now.day}日"
        f"  星期{weekday_map[now.weekday()]}*  "
    )

    solar_today = Solar(now.year, now.month, now.day)
    lunar_today = Converter.Solar2Lunar(solar_today)

    lunar_month_names = [
        "正月", "二月", "三月", "四月", "五月", "六月",
        "七月", "八月", "九月", "十月", "冬月", "腊月",
    ]

    lunar_day_names = [
        "初一", "初二", "初三", "初四", "初五", "初六",
        "初七", "初八", "初九", "初十", "十一", "十二",
        "十三", "十四", "十五", "十六", "十七", "十八",
        "十九", "二十", "廿一", "廿二", "廿三", "廿四",
        "廿五", "廿六", "廿七", "廿八", "廿九", "三十",
    ]

    message_parts.append(
        "  农历"
        f"{lunar_month_names[lunar_today.month - 1]}"
        f"{lunar_day_names[lunar_today.day - 1]}\n\n"
    )

    reminders = get_reminders()
    if reminders:
        message_parts.extend(
            f"• *{reminder}*\n"
            for reminder in reminders
        )

    rain_info = get_tomorrow_rain_info()
    if rain_info:
        message_parts.append(rain_info)

    message_parts.append("-" * 36 + "\n")

    for code, name in get_index_list():
        code_lower = code.lower()

        if code_lower.startswith(("sh", "sz")):
            message_parts.append(get_ci_stock(code, name))
        elif code_lower == "hkHSI".lower():
            message_parts.append(get_hk_index(code, name))
        elif code_lower in ("gb_ixic", "gb_dji"):
            message_parts.append(get_usa_index(code, name))

    message_parts.append("-" * 36 + "\n")

    for code, name in get_etf_list():
        message_parts.append(get_etf_stock(code, name))

    for code, name in get_stock_list():
        message_parts.append(get_cn_stock(code, name))

    message_parts.append("-" * 36 + "\n")

    gold_data = get_gold_data_formatted()
    if gold_data:
        message_parts.append(gold_data)

    brent_data = format_oil_price(
        "BRENT_CRUDE_USD",
        "布伦特原油",
    )
    if brent_data:
        message_parts.append(brent_data)

    dxy_data = format_dxy()
    if dxy_data:
        message_parts.append(dxy_data)

    usd_cny_data = get_usd_cny_formatted()
    if usd_cny_data:
        message_parts.append(usd_cny_data)

    full_message = "".join(
        str(part) for part in message_parts if part
    )

    send_to_telegram(full_message)


if __name__ == "__main__":
    main()