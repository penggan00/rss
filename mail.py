# "$HOME/rss/rss_venv/bin/python" -m pip install html5lib beautifulsoup4 requests pdfplumber python-dotenv python-telegram-bot alibabacloud_alimt20181012 alibabacloud_tea_openapi
import re
import imaplib
import email
import logging
import sys
import os
import asyncio
import tempfile
from email.header import decode_header
from email.utils import parseaddr
from pathlib import Path
from bs4 import BeautifulSoup
from dotenv import load_dotenv
from telegram import Bot
from telegram.constants import ParseMode
import pdfplumber
from logging.handlers import RotatingFileHandler
import uuid
import json
import requests
from alibabacloud_alimt20181012.client import Client as AlimtClient
from alibabacloud_alimt20181012 import models as alimt_models
from alibabacloud_tea_openapi import models as open_api_models
from bs4.element import NavigableString

# PDF 解析白名单：主题含以下任一关键词才解析 PDF
PDF_SUBJECT_KEYWORDS = ['账单', '中国银行', '建设银行', '工商银行', '信用卡']
# ============ 路径 ============
BASE_DIR = Path(__file__).parent.absolute()
LOG_FILE = BASE_DIR / "mail.log"

# ============ 环境变量 ============
load_dotenv(BASE_DIR / ".env")

IMAP_SERVER = os.getenv('IMAP_SERVER', 'imap.qq.com')
IMAP_PORT = int(os.getenv('IMAP_PORT', '993'))
EMAIL_USER = os.getenv('EMAIL_USER')
EMAIL_PASSWORD = os.getenv('EMAIL_PASSWORD')

TELEGRAM_API_KEY = os.getenv('TELEGRAM_API_KEY')
TELEGRAM_CHAT_ID = os.getenv('TELEGRAM_CHAT_ID')

ENABLE_TRANSLATION = os.getenv('ENABLE_TRANSLATION', 'false').lower() == 'true'

# 阿里云机器翻译（主）
ALIYUN_AK_ID = os.getenv('ALIYUN_AK_ID')
ALIYUN_AK_SECRET = os.getenv('ALIYUN_AK_SECRET')
ALIYUN_MT_REGION = os.getenv('ALIYUN_MT_REGION', 'cn-hangzhou')

# DeepL（备用）
DEEPL_API_KEY = os.getenv('DEEPL_API_KEY')
DEEPL_API_URL = os.getenv('DEEPL_API_URL', 'https://api-free.deepl.com/v2/translate')

VERBOSE_LOG = True   # ★ 默认开启，不再从 .env 读
#VERBOSE_LOG = False   # 默认关闭调试输出

EMAIL_RE = re.compile(
    r"(?<![A-Za-z0-9_.+-])[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@"
    r"[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)+"
    r"(?![A-Za-z0-9_.-])"
)

# ============ 日志 ============
# ---- 终端 handler：所有级别都显示 ----
console_handler = logging.StreamHandler(sys.stdout)
console_handler.setLevel(logging.INFO)
console_handler.setFormatter(logging.Formatter(
    '%(asctime)s - %(levelname)s - %(message)s'
))

# ---- 文件 handler：只记录 ERROR 及以上（发送失败等），10MB 轮转 ----
# backupCount=0 表示不保留历史文件，只有当前这一个文件
# 超 10MB 时，旧文件直接丢弃，新文件从空开始写
file_handler = RotatingFileHandler(
    LOG_FILE,
    maxBytes=10 * 1024 * 1024,   # 10MB
    backupCount=0,               # ★ 不保留历史文件，只有一个文件
    encoding='utf-8'
)
file_handler.setLevel(logging.ERROR)   # ★ 只记录 ERROR
file_handler.setFormatter(logging.Formatter(
    '%(asctime)s - %(levelname)s - %(message)s'
))

# ---- root logger ----
root_logger = logging.getLogger()
root_logger.setLevel(logging.INFO)
root_logger.handlers.clear()
root_logger.addHandler(console_handler)
#root_logger.addHandler(file_handler)

logger = logging.getLogger(__name__)


def vprint(*args, **kwargs):
    if VERBOSE_LOG:
        print(*args, **kwargs)


# ============ HTML 清理器 ============
class TelegramHTMLCleaner:
    """
    把邮件 HTML 清理成 Telegram 支持的 HTML：
    只保留 <b> <i> <u> <s> <code> <pre> <a href>
    """

    TAG_MAP = {
        'strong': 'b', 'b': 'b',
        'em': 'i', 'i': 'i',
        'u': 'u', 'ins': 'u',
        's': 's', 'strike': 's', 'del': 's',
        'code': 'code', 'pre': 'pre',
        'a': 'a',
    }

    UNWRAP_TAGS = [
        'html', 'body',
        'div', 'span', 'p', 'font', 'section', 'article',
        'h1', 'h2', 'h3', 'h4', 'h5', 'h6',
        'table', 'thead', 'tbody', 'tr', 'td', 'th',
        'ul', 'ol', 'li', 'blockquote',
        'center', 'small', 'big', 'label', 'figure',
    ]

    ALLOWED_TAGS = {'b', 'i', 'u', 's', 'code', 'pre', 'a'}

    REMOVE_TAGS = [
        'script', 'style', 'noscript', 'meta', 'link', 'head',
        'iframe', 'object', 'embed', 'applet', 'svg',
        'form', 'input', 'button', 'select', 'textarea',
        'nav', 'footer', 'header', 'aside',
        'img', 'video', 'audio', 'canvas',
        'hr',
    ]

    BLOCK_TAGS = {
        'div', 'p', 'section', 'article',
        'h1', 'h2', 'h3', 'h4', 'h5', 'h6',
        'tr', 'li', 'blockquote',
    }
    def _compact_links(self, soup):
        """压缩 <a> 内部和相邻 <a> 之间的空白"""
        for a in soup.find_all('a'):
            # 1. 把 <a> 内部的文本节点 trim，去掉首尾空白
            texts = []
            for child in list(a.children):
                if isinstance(child, str):
                    t = child.strip()
                    if t:
                        texts.append(t)
                    child.extract()
            if texts:
                a.append(' '.join(texts))

        # 2. 删除相邻 <a> 之间的纯空白兄弟节点
        for a in soup.find_all('a'):
            nxt = a.next_sibling
            while nxt is not None:
                if getattr(nxt, 'name', None) == 'a':
                    break
                if isinstance(nxt, str) and not nxt.strip():
                    to_del = nxt
                    nxt = nxt.next_sibling
                    to_del.replace_with('\n')   # 换成一个 \n
                else:
                    break
    def __init__(self):
        self.stats = {}

    def clean(self, html):
        if not html or not html.strip():
            return ""
        try:
            soup = BeautifulSoup(html, 'html5lib')
            vprint(f"📥 原始 HTML 长度: {len(html)}")

            self._remove_tags(soup)
            self._remove_empty_links(soup)
            self._unwrap_tags(soup)
            self._map_tags(soup)
            self._unwrap_unknown_tags(soup)      # ← 加这行
            self._clean_attributes(soup)
            self._preserve_breaks(soup)
            self._compact_links(soup)

            # 只取 body 内容，避免 <html>/<head>/<body>/<!DOCTYPE> 传给 Telegram
            if soup.body:
                result = ''.join(str(c) for c in soup.body.children)
            else:
                result = str(soup)

            result = self._final_cleanup(result)
            vprint(f"📤 清理后 HTML 长度: {len(result)}")
            vprint(f"📊 清理统计: {self.stats}")
            logger.info(f"🔍 clean 后前 300 字符：{repr(result[:300])}")   # ← 加这行
            return result.strip()

        except Exception as e:
            logger.error(f"HTML 清理失败: {e}")
            return html

    def _remove_tags(self, soup):
        count = 0
        for tag_name in self.REMOVE_TAGS:
            for el in soup.find_all(tag_name):
                el.decompose()
                count += 1
        self.stats['removed'] = count

    def _remove_empty_links(self, soup):
        count = 0
        for link in soup.find_all('a'):
            text = link.get_text(strip=True)
            href = link.get('href', '')
            invalid = (
                not href or href == '#' or
                href.startswith(('javascript:', 'mailto:')) or
                not text
            )
            if invalid:
                link.unwrap()
                count += 1
        self.stats['empty_links'] = count

    def _unwrap_tags(self, soup):
        count = 0
        for tag_name in self.UNWRAP_TAGS:
            for el in soup.find_all(tag_name):
                if tag_name in self.BLOCK_TAGS:
                    el.insert_before(soup.new_string('\n'))
                    el.insert_after(soup.new_string('\n\n'))
                el.unwrap()
                count += 1
        self.stats['unwrapped'] = count

    def _map_tags(self, soup):             # ← 现在要补这个
        count = 0
        for tag in soup.find_all(True):
            name = tag.name.lower()
            if name in self.TAG_MAP:
                new_name = self.TAG_MAP[name]
                if new_name != name:
                    tag.name = new_name
                    count += 1
        self.stats['mapped'] = count
        
    def _unwrap_unknown_tags(self, soup):
        """解包所有 Telegram 不支持的标签"""
        count = 0
        for _ in range(5):
            unknown = [t for t in soup.find_all(True)
                    if t.name not in self.ALLOWED_TAGS]
            if not unknown:
                break
            for tag in unknown:
                tag.unwrap()
                count += 1
        self.stats['unknown_unwrapped'] = count

    def _clean_attributes(self, soup):
        for tag in soup.find_all(True):
            if tag.name == 'a' and 'href' in tag.attrs:
                href = tag['href']
                # 先把已有的 &amp; 还原成 &，再统一转义，避免双重转义
                href = href.replace('&amp;', '&')
                href = href.replace('&', '&amp;')
                tag.attrs = {'href': href}
            else:
                tag.attrs = {}

    def _preserve_breaks(self, soup):
        for br in soup.find_all('br'):
            br.replace_with(soup.new_string('\n'))

    def _final_cleanup(self, html):
        if not html:
            return html
        # 全局删除所有不可见/零宽字符
        html = re.sub(
            r'[\u00ad\u034f\u200b\u200c\u200d\u2060\ufeff\u00a0\u202f\u205f\u3000]',
            '',
            html
        )
        html = re.sub(r'<!DOCTYPE[^>]*>', '', html, flags=re.IGNORECASE)
        html = re.sub(r'<!--.*?-->', '', html, flags=re.DOTALL)
        html = re.sub(r'(\n\s*){3,}', '\n\n', html)
        html = re.sub(r'>[ \t]+<', '><', html)
        return html
# ============ 邮件 → Telegram ============
class EmailToTelegram:

    def __init__(self):
        missing = []
        if not EMAIL_USER: missing.append('EMAIL_USER')
        if not EMAIL_PASSWORD: missing.append('EMAIL_PASSWORD')
        if not TELEGRAM_API_KEY: missing.append('TELEGRAM_API_KEY')
        if not TELEGRAM_CHAT_ID: missing.append('TELEGRAM_CHAT_ID')
        if missing:
            logger.error(f"缺少环境变量: {', '.join(missing)}")
            sys.exit(1)

        self.bot = Bot(token=TELEGRAM_API_KEY)
        self.chat_id = TELEGRAM_CHAT_ID.split(',')[0].strip()
        self.cleaner = TelegramHTMLCleaner()
        # 阿里云机器翻译 client
        self._alimt_client = None
        if ALIYUN_AK_ID and ALIYUN_AK_SECRET:
            try:
                cfg = open_api_models.Config(
                    access_key_id=ALIYUN_AK_ID,
                    access_key_secret=ALIYUN_AK_SECRET,
                )
                cfg.endpoint = f'mt.{ALIYUN_MT_REGION}.aliyuncs.com'
                self._alimt_client = AlimtClient(cfg)
            except Exception as e:
                logger.warning(f"⚠️ 阿里云机器翻译初始化失败: {e}")
    # ---------- IMAP ----------
    def connect(self):
        try:
            mail = imaplib.IMAP4_SSL(IMAP_SERVER, IMAP_PORT)
            mail.login(EMAIL_USER, EMAIL_PASSWORD)
            logger.info("✅ 邮箱连接成功")
            return mail
        except Exception as e:
            logger.error(f"❌ 邮箱连接失败: {e}")
            return None

    def get_unread(self, mail):
        try:
            mail.select('INBOX')
            status, messages = mail.search(None, 'UNSEEN')
            if status != 'OK':
                return []
            ids = messages[0].split()
            logger.info(f"📬 未读邮件: {len(ids)} 封")
            return ids
        except Exception as e:
            logger.error(f"❌ 获取未读邮件失败: {e}")
            return []

    # ---------- 解析邮件 ----------
    def decode(self, text):
        if not text:
            return ""
        parts = decode_header(text)
        out = ""
        for part, enc in parts:
            if isinstance(part, bytes):
                out += part.decode(enc or 'utf-8', errors='ignore')
            else:
                out += part
        return out

    def extract(self, msg):
        subject = self.decode(msg.get('Subject', '无主题'))
        from_ = self.decode(msg.get('From', '未知'))
        html_content = ""
        plain_content = ""

        if msg.is_multipart():
            for part in msg.walk():
                ctype = part.get_content_type()
                disp = str(part.get('Content-Disposition'))
                if 'attachment' in disp:
                    continue
                if ctype == 'text/plain' and not plain_content:
                    try:
                        body = part.get_payload(decode=True)
                        plain_content = body.decode(
                            part.get_content_charset() or 'utf-8',
                            errors='ignore')
                    except Exception:
                        pass
                elif ctype == 'text/html' and not html_content:
                    try:
                        body = part.get_payload(decode=True)
                        html_content = body.decode(
                            part.get_content_charset() or 'utf-8',
                            errors='ignore')
                    except Exception:
                        pass
        else:
            ctype = msg.get_content_type()
            body = msg.get_payload(decode=True)
            charset = msg.get_content_charset() or 'utf-8'
            try:
                if ctype == 'text/plain':
                    plain_content = body.decode(charset, errors='ignore')
                elif ctype == 'text/html':
                    html_content = body.decode(charset, errors='ignore')
            except Exception:
                pass

        return {
            'subject': subject,
            'from': from_,
            'html': html_content,
            'plain': plain_content,
        }

    def _dump(self, title, content, max_len=999999):
        if not VERBOSE_LOG:
            return
        sep = "=" * 70
        header = f"📋 {title}  (长度={len(content) if content else 0})"
        body = content or "(空)"
        if len(body) > max_len:
            body = body[:max_len] + f"\n... [已截断，共 {len(content)} 字符]"
        logger.info("\n%s\n%s\n%s\n%s\n%s", sep, header, sep, body, sep)

    def _debug_escape(self, html, stage, force=False):
        """调试：检查 HTML 里的转义问题

        - 默认只在 VERBOSE_LOG=true 时输出
        - force=True 时无视 VERBOSE_LOG，强制输出（用于发送失败等关键场景）
        """
        if not VERBOSE_LOG and not force:
            return

        if not html:
            logger.debug(f"[{stage}] HTML 为空")
            return

        logger.info(f"[{stage}] 长度={len(html)}")

        # 1. 统计裸 & （未转义的 &）
        bare_amp = re.findall(
            r'&(?!(?:amp|lt|gt|quot|apos|#\d+|#x[0-9a-fA-F]+);)',
            html
        )
        if bare_amp:
            ctx = []
            for m in re.finditer(
                r'.{0,20}&(?!(?:amp|lt|gt|quot|apos|#\d+|#x[0-9a-fA-F]+);).{0,20}',
                html
            ):
                ctx.append(m.group(0))
            logger.warning(f"[{stage}] ⚠️ 发现 {len(bare_amp)} 个裸 & ：{ctx[:5]}")

        # 2. 统计可疑的 < （后面不是合法标签名）
        bare_lt = re.findall(
            r'<(?!/?(?:b|i|u|s|code|pre|a)(?:\s|/?>))[^>]{0,50}>',
            html
        )
        if bare_lt:
            logger.warning(f"[{stage}] ⚠️ 发现 {len(bare_lt)} 个可疑 < ：{bare_lt[:5]}")

        # 3. 统计双重转义
        dbl = re.findall(r'&amp;(?:amp|lt|gt|quot);', html)
        if dbl:
            logger.warning(f"[{stage}] ⚠️ 发现 {len(dbl)} 个双重转义：{dbl[:5]}")

        # 4. 检查 href
        hrefs = re.findall(r'href="([^"]*)"', html)
        for h in hrefs:
            if re.search(r'&(?!(?:amp|lt|gt|quot|apos|#\d+|#x[0-9a-fA-F]+);)', h):
                logger.warning(f"[{stage}] ⚠️ href 里有裸 & ：{h[:100]}")
            if '&amp;amp;' in h:
                logger.warning(f"[{stage}] ⚠️ href 双重转义：{h[:100]}")

        # 5. 检查未闭合标签
        for tag in ['a', 'b', 'i', 'u', 's', 'code', 'pre']:
            opens = len(re.findall(rf'<{tag}(?:\s|>)', html))
            closes = len(re.findall(rf'</{tag}>', html))
            if opens != closes:
                logger.warning(
                    f"[{stage}] ⚠️ <{tag}> 不配对: 开={opens} 闭={closes}"
                )

    def remove_long_urls(self, html, max_url_length=1500):
        """
        移除 HTML 里的超长 URL：
        - <a href="超长URL">文本</a> → 只保留文本
        - 裸 URL 超长 → 替换成 [链接已移除]
        """
        if not html:
            return html

        # 1. 处理 <a href="...">
        def replace_long_href(match):
            href = match.group(1)
            text = match.group(2)
            if len(href) > max_url_length:
                logger.info(f"🚫 移除超长链接: {href[:50]}... ({len(href)} 字符)")
                return text  # 只保留链接文本
            return match.group(0)

        html = re.sub(
            r'<a\s+href="([^"]+)"[^>]*>(.*?)</a>',
            replace_long_href,
            html,
            flags=re.DOTALL | re.IGNORECASE
        )

        # 2. 处理裸 URL（不在标签里的）
        def replace_long_plain(match):
            url = match.group(0)
            if len(url) > max_url_length:
                logger.info(f"🚫 移除超长裸 URL: {url[:50]}... ({len(url)} 字符)")
                return '[链接已移除]'
            return url

        # 裸 URL 匹配：不在 <...> 里的 http(s)://
        html = re.sub(
            r'(?<!["\'=])https?://[^\s<>"\']+',
            replace_long_plain,
            html
        )

        return html

    def _preprocess_blank_lines(self, html):
        if not html:
            return html

        INVISIBLE = (
            '\u00ad'
            '\u2000-\u200a'
            '\u200b\u200c\u200d\u2060\ufeff'
            '\u00a0\u202f\u205f\u3000'
            '\t\r'
        )

        segments = self.split_html_segments(html)
        result = []
        for typ, content in segments:
            if typ == 'tag':
                result.append(content)
                continue

            lines = content.split('\n')
            cleaned = []
            for line in lines:
                # 去掉隐藏/空白后，看还有没有可见内容
                stripped = re.sub(f'[{INVISIBLE}]+', '', line.strip())
                if stripped:
                    cleaned.append(line)     # 有文字 → 原样保留（行内隐藏字符不动）
                else:
                    cleaned.append('')       # 整行只有隐藏/空白 → 清空
            result.append('\n'.join(cleaned))

        text = ''.join(result)
        text = re.sub(r'\n{3,}', '\n\n', text)
        text = text.strip('\n')
        logger.info(f"🔍 _preprocess_blank_lines 后最大连续换行数: {max((len(m.group(0)) for m in re.finditer(r'\n+', text)), default=0)}")
        return text

    def dedup_links(self, html):
        if not html:
            return html

        seen = set()          # ← 共用一个

        def replace_a(match):
            full = match.group(0)
            href = match.group(1)
            text = match.group(2)
            if href in seen:
                logger.info(f"🔁 重复超链接，只留文本: {href[:80]}")
                return text
            seen.add(href)
            return full

        html = re.sub(
            r'<a\s+href="([^"]+)"[^>]*>(.*?)</a>',
            replace_a, html,
            flags=re.DOTALL | re.IGNORECASE
        )

        def replace_url(match):
            url = match.group(0)
            core = re.sub(r'[。，、；：！？）】」》\'"]+$', '', url)
            tail = url[len(core):]
            if core in seen:
                logger.info(f"🔁 重复裸 URL，删除: {core[:80]}")
                return ''
            seen.add(core)
            return core + tail

        html = re.sub(
            r'(?<!["\'=])https?://[^\s<>"\']+',
            replace_url, html
        )

        return html
    
    def should_parse_pdf(self, data):
        """主题含关键词才解析 PDF，避免无谓翻译消耗额度"""
        subject = (data.get('subject') or '').lower()
        return any(kw.lower() in subject for kw in PDF_SUBJECT_KEYWORDS)

    def is_boc_mail(self, data):
        from_ = (data.get('from') or '').lower()
        subject = data.get('subject') or ''
        return 'bankofchina.com' in from_ or 'boc.cn' in from_ or '中国银行' in subject
    
    def is_ccb_mail(self, data):
        """判断是否建行信用卡邮件"""
        from_ = (data.get('from') or '').lower()
        subject = data.get('subject') or ''
        return 'ccb.com' in from_ or '中国建设银行' in subject

    def format_ccb_summary(self, text):
        """建行账单汇总精简：去掉啰嗦表头，压缩成键值一行"""
        if not text:
            return text

        AMT = r'(-?[\d,]+(?:\.\d+)?)'

        # ---- 1. 删掉账单汇总表头块 ----
        text = re.sub(
            r'账户币种Currency\s*\n'
            r'\s*上期全部应还款额Last Statement Balance\s*\n'
            r'\s*\+\s*\n'
            r'\s*消费/取现/其它费用New Spending/Cash advance/Charges\s*\n'
            r'\s*-\s*\n'
            r'\s*还款/退货/费用返还Payment/Credit\s*\n'
            r'\s*=\s*\n'
            r'\s*<b>本期全部应还款额</b><b>New Balance</b>\s*\n',
            '',
            text
        )

        # ---- 2. 币种汇总：人民币/美元/欧元 各 4 个金额 → 一行（宽松版） ----
        for cn, en in [('人民币', 'CNY'), ('美元', 'USD'), ('欧元', 'EUR')]:
            pat = re.compile(
                rf'{cn}（{en}）\s*\n'
                rf'\s*{AMT}\s*\n'
                rf'\s*{AMT}\s*\n'
                rf'\s*{AMT}\s*\n'
                rf'\s*<b>{AMT}</b>',
                re.MULTILINE
            )
            text = pat.sub(
                lambda m: (f"{cn} 上期{m.group(1)} +消费{m.group(2)} "
                        f"-还款{m.group(3)} =应还{m.group(4)}"),
                text
            )

        # ---- 3. 信用信息：本期账单日 / 授信额度 / 取现额度 / 可用额度 ----
        text = re.sub(
            r'本期账单日\s*\n\s*Statement Date\s*\n\s*\n\s*(\d{4}-\d{2}-\d{2})',
            r'本期账单日 \1',
            text
        )
        # 授信额度（宽松版）
        text = re.sub(
            r'授信额度\s*\n\s*Credit Limit\s*\n+'
            r'\s*<a href="[^"]*">\s*\n+'
            r'\s*((?:CNY\s*)?[\d,]+(?:\.\d+)?)</a>',
            r'授信额度 \1',
            text
        )
        text = re.sub(
            r'取现额度\s*\n\s*Cash Advance Limit\s*\n\s*\n\s*((?:CNY\s*)?[\d,]+(?:\.\d+)?)',
            r'取现额度 \1',
            text
        )
        text = re.sub(
            r'截止本期账单日\s*\n\s*可用额度\s*\n\s*Available Limit\s*\n\s*\n\s*([\d,]+(?:\.\d+)?)',
            r'可用额度 \1',
            text
        )

        # ---- 4. 积分余额：整行删（宽松版） ----
        text = re.sub(
            r'<b>\s*积分余额.*?点击查询积分</a></b>',
            '',
            text,
            flags=re.DOTALL
        )

        # ---- 5. 账单周期/到期还款日 ----
        text = re.sub(
            r'账单周期Statement Cycle\s*\n'
            r'\s*<b>([^<]+)</b>'
            r'<b>本期到期还款日</b><b>Payment Due Date</b><b>([^<]+)</b>',
            r'账单周期 \1\n到期还款日 \2',
            text
        )

        # ---- 6. 应还款表头删掉 ----
        text = re.sub(
            r'账户币种Currency\s*\n'
            r'\s*<b>本期全部应还款额</b><b>New Balance</b>\s*\n'
            r'\s*最低还款额Min\.Payment\s*\n'
            r'\s*争议款/笔数Dispute Amt/Nbr\s*\n',
            '',
            text
        )

        # ---- 7. 应还款行：人民币（CNY） 应还 最低 争议 ----
        text = re.sub(
            rf'^(人民币（CNY）)\s*\n'
            rf'\s*<b>{AMT}</b>\s*\n'
            rf'\s*{AMT}\s*\n'
            r'\s*(-)',
            lambda m: f"{m.group(1)} 应还{m.group(2)} 最低{m.group(3)} 争议{m.group(4)}",
            text,
            flags=re.MULTILINE
        )

        # ---- 8. 专项分期：整块替换（宽松版） ----
        text = re.sub(
            r'<b>\s*专项分期剩余总金额：\s*CNY\s*[\d.]+</b>.*?服务。',
            '专项分期：CNY 0.00',
            text,
            flags=re.DOTALL
        )

        # ---- 9. 应还款明细表头删掉 ----
        text = re.sub(
            r'信用卡卡号Card Number\s*\n'
            r'\s*账户币种Currency\s*\n'
            r'\s*应还款额/溢缴款New Balance\s*\n'
            r'\s*最低还款额Min\.Payment\s*\n'
            r'\s*账户币种Currency\s*\n'
            r'\s*应还款额/溢缴款New Balance\s*\n'
            r'\s*最低还款额Min\.Payment\s*\n',
            '',
            text
        )

        # ---- 10. 应还款明细行（卡号那行） ----
        text = re.sub(
            rf'^(\d{{8}}\*{{4}}\d{{4}})\s*\n'
            rf'\s*(人民币\(CNY\))\s*\n'
            rf'\s*{AMT}\s*\n'
            rf'\s*{AMT}',
            lambda m: f"{m.group(1)} {m.group(2)} 应还{m.group(3)} 最低{m.group(4)}",
            text,
            flags=re.MULTILINE
        )

        # ---- 11. 交易明细表头删掉 ----
        text = re.sub(
            r'交易日\s*\n'
            r'\s*银行记账日\s*\n'
            r'\s*卡号后四位\s*\n'
            r'\s*交易描述\s*\n'
            r'\s*交易币/金额\s*\n'
            r'\s*结算币/金额\s*\n'
            r'\s*T-Date\s*\n'
            r'\s*P-Date\s*\n'
            r'\s*Card Number\s*\n'
            r'\s*Description\s*\n'
            r'\s*Trans\.Curr/Amt\s*\n'
            r'\s*Sett\.Curr/Amt\s*\n',
            '',
            text
        )

        # ---- 12. [人民币账户] 那行删掉 ----
        text = re.sub(
            r'\[人民币账户\] RMB Account\s*\n'
            r'\s*上期账单余额\(Previous Balance\)\s*\n'
            r'\s*[\d,]+(?:\.\d+)?\s*\n',
            '',
            text
        )

        # ---- 13. 去掉行首缩进 ----
        lines = text.split('\n')
        lines = [ln.lstrip() if ln.strip() else '' for ln in lines]
        text = '\n'.join(lines)

        # ---- 14. 压缩空行 ----
        text = re.sub(r'\n{3,}', '\n\n', text)
        text = text.strip('\n')
        logger.info(f"🔍 _preprocess_blank_lines 后最大连续换行数: {max((len(m.group(0)) for m in re.finditer(r'\n+', text)), default=0)}")
        return text
    
    def format_ccb_records(self, text):
        """建行交易明细：8 行一条 → 2 行一条"""
        if not text:
            return text

        DATE_RE = re.compile(r'^\d{4}-\d{2}-\d{2}$')
        CARD_RE = re.compile(r'^\d{4}$')
        CUR_RE = re.compile(r'^[A-Z]{3}$')
        AMT_RE = re.compile(r'^-?[\d,]+(?:\.\d+)?$')

        lines = text.split('\n')
        out = []
        i = 0
        n = len(lines)

        while i < n:
            if not lines[i].strip():
                out.append('')
                i += 1
                continue

            # 收集接下来 8 个非空字段
            fields = []
            j = i
            while j < n and len(fields) < 8:
                s = lines[j].strip()
                if s:
                    fields.append(s)
                j += 1

            if (len(fields) == 8
                    and DATE_RE.match(fields[0])
                    and DATE_RE.match(fields[1])
                    and CARD_RE.match(fields[2])
                    and CUR_RE.match(fields[4])
                    and CUR_RE.match(fields[6])
                    and AMT_RE.match(fields[5])
                    and AMT_RE.match(fields[7])):
                out.append(f"{fields[0]} {fields[3]}")
                out.append(f"{fields[2]} {fields[4]} {fields[5]}")
                out.append('')
                i = j
            else:
                out.append(lines[i].rstrip())
                i += 1

        result = '\n'.join(out)
        result = re.sub(r'\n{3,}', '\n\n', result)
        return result.strip('\n')

    def format_boc_pdf(self, pdf_text):
        """中国银行信用卡账单 PDF 格式化"""
        if not pdf_text:
            return pdf_text

        lines = pdf_text.split('\n')
        out = []

        # 头部：账单月份
        m = re.search(r'中国银行信用卡账单\((\d{4}年\d{2}月)\)', pdf_text)
        if m:
            out.append(f"中国银行信用卡账单 {m.group(1)}")
            out.append('')

        # 总览
        m = re.search(r'(\d{4}-\d{2}-\d{2})\s+(\d{4}-\d{2}-\d{2})\s+([\d.]+)', pdf_text)
        if m:
            out.append(f"到期还款日 {m.group(1)}")
            out.append(f"账单日 {m.group(2)}")
            out.append(f"本期人民币欠款 {m.group(3)}")
            out.append('')

        # 卡列表（卡号 + 应还 + 最低）
        card_lines = re.findall(
            r'(\d{4}\s+\d{4}\s+\*{4}\s+\d{4})\s+([\d.]+)\s+([\d.]+)',
            pdf_text
        )
        for card, balance, minpay in card_lines:
            out.append(f"【卡 {card.replace(' ', '')}】")
            out.append(f"本期应还 {balance} 最低 {minpay}")
            out.append('')

        # 明细：按"人民币交易明细"分块
        # 每块对应一张卡，直到下一个卡名或"第 N 页"
        blocks = re.split(r'人民币交易明细/RMB Transaction Detailed List', pdf_text)

        for block in blocks[1:]:   # 跳过第一块（表头之前）
            # 找卡名和卡号
            card_m = re.search(r'(.+?)\(卡号：(\d{4})\)', block)
            card_name = card_m.group(1).strip() if card_m else ''
            card_no = card_m.group(2) if card_m else ''

            # 找汇总行
            sum_m = re.search(
                r'人民币/RMB\s+(欠款/DEBT|存款/CREDIT)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)',
                block
            )

            if card_name:
                out.append(f"━━━ 卡 {card_no}（{card_name}）━━━")
            if sum_m:
                out.append(f"本期支出 {sum_m.group(3)} 存入 {sum_m.group(2)} 余额 {sum_m.group(4)}")

            # 明细行：扫描 block，遇到日期行就提取
            # 描述可能跨行，攒"上一行"
            block_lines = block.split('\n')
            pending_desc = []
            for line in block_lines:
                line = line.strip()
                if not line:
                    continue
                # 匹配明细行：日期 日期 卡号 [描述] 金额
                dm = re.match(
                    r'^(\d{4}-\d{2}-\d{2})\s+(\d{4}-\d{2}-\d{2})\s+(\d{4})\s+(.*?)\s+([\d,]+\.\d{2})$',
                    line
                )
                if dm:
                    date, post, cn, desc, amt = dm.groups()
                    full_desc = ' '.join(pending_desc + [desc]).strip()
                    full_desc = re.sub(r'\s*CHN\s*$', '', full_desc)
                    out.append(f"{date} {full_desc} 支出{amt}")
                    pending_desc = []
                else:
                    # 攒可能属于下一行描述的内容
                    if not line.startswith(('交易日', '银行记账日', '第', '卡号后四位',
                                            'Transaction', 'Posting', 'Description',
                                            'Digits', 'of Card', '人民币交易明细')):
                        pending_desc.append(line)

            out.append('')

        return '\n'.join(out).strip('\n')
    # ---------- PDF 提取 ----------
    def extract_pdf_text(self, msg):
        texts = []
        for part in msg.walk():
            ctype = part.get_content_type()
            filename = part.get_filename() or ""
            disp = str(part.get('Content-Disposition', ''))

            is_pdf = (
                ctype == 'application/pdf'
                or ctype in ('application/x-pdf', 'application/octet-stream')
                or filename.lower().endswith('.pdf')
                or ('attachment' in disp and 'pdf' in ctype.lower())
                or 'pdf' in filename.lower()
            )
            if not is_pdf:
                continue
            data = part.get_payload(decode=True)
            if not data:
                logger.warning(f"📄 PDF {filename} 数据为空")
                continue
            try:
                with tempfile.NamedTemporaryFile(delete=False, suffix='.pdf') as f:
                    f.write(data)
                    path = f.name
                try:
                    page_count = 0
                    with pdfplumber.open(path) as pdf:
                        page_count = len(pdf.pages)
                        for page in pdf.pages:
                            t = page.extract_text()
                            if t:
                                texts.append(t)
                    total = sum(len(t) for t in texts)
                    logger.info(f"📄 PDF 已解析: {filename} 页数={page_count} 提取字符={total}")
                    if total == 0:
                        logger.warning(f"📄 PDF {filename} 提取到 0 字符——可能是扫描件或图片型 PDF")
                finally:
                    os.unlink(path)
            except Exception as e:
                logger.warning(f"PDF 解析失败 {filename}: {e}")
        return "\n".join(texts)
    
    # ---------- 中文检测 ----------
    def is_chinese(self, text):
        if not text:
            return True
        plain = re.sub(r'<[^>]+>', '', text)
        cn = len(re.findall(r'[\u4e00-\u9fff]', plain))
        return cn / max(len(plain), 1) > 0.1

    # ---------- 翻译 ----------
    def translate(self, text):
        if not text or not ENABLE_TRANSLATION:
            return text
        if len(text) > 1000:
            return self._translate_long(text)
        r = self._aliyun(text)
        if r is not None:
            return r
        r = self._deepl(text)
        if r is not None:
            return r
        return text

    def _translate_long(self, text):
        """把长文本切成 <=700 字符的小段，逐段翻译再拼回"""
        MAX = 8000

        def hard_split(seg: str) -> list:
            """单段超过 MAX 时，按句子/标点硬切"""
            if len(seg) <= MAX:
                return [seg]
            sentences = re.split(r'(?<=[.!?。！？；;])\s+', seg)
            out, cur = [], ""
            for s in sentences:
                while len(s) > MAX:
                    if cur:
                        out.append(cur)
                        cur = ""
                    out.append(s[:MAX])
                    s = s[MAX:]
                if len(cur) + len(s) + 1 > MAX:
                    out.append(cur)
                    cur = s
                else:
                    cur = (cur + " " + s) if cur else s
            if cur:
                out.append(cur)
            return out

        out = []
        cur = ""

        for para in text.split('\n\n'):
            if not para.strip():
                continue

            if len(para) > MAX:
                if cur:
                    out.append(self._translate_piece(cur))
                    cur = ""
                for piece in hard_split(para):
                    out.append(self._translate_piece(piece))
                continue

            if len(cur) + len(para) + 2 > MAX:
                if cur:
                    out.append(self._translate_piece(cur))
                cur = para
            else:
                cur = (cur + "\n\n" + para) if cur else para

        if cur:
            out.append(self._translate_piece(cur))

        return "\n\n".join(out)

    def _translate_piece(self, piece: str) -> str:
        """单段翻译：火山 → DeepL → 原文（不再递归回 translate）"""
        if not piece.strip():
            return piece
        r = self._aliyun(piece)
        if r is not None:
            return r
        r = self._deepl(piece)
        if r is not None:
            return r
        return piece
    
    def _detect_src_lang(self, text):
        """简易语言检测，零依赖。"""
        if not text:
            return "en"
        clean = re.sub(r'[^\w\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af\u0400-\u04ff]',
                       '', text, flags=re.UNICODE)
        if not clean:
            return "en"
        total = len(clean)
        zh = len(re.findall(r'[\u4e00-\u9fff]', clean))
        ja = len(re.findall(r'[\u3040-\u30ff]', clean))
        ko = len(re.findall(r'[\uac00-\ud7af]', clean))
        ru = len(re.findall(r'[\u0400-\u04ff]', clean))
        if zh / total > 0.3:
            return "zh"
        if ja / total > 0.3:
            return "ja"
        if ko / total > 0.3:
            return "ko"
        if ru / total > 0.3:
            return "ru"
        return "en"

    def _aliyun(self, text):
        """阿里云机器翻译（首选），失败返回 None 由 _deepl 兜底"""
        if not self._alimt_client:
            logger.warning("⚠️ 阿里云机器翻译未配置")
            return None

        try:
            src_lang = self._detect_src_lang(text)
            # 阿里云语言代码：zh / en / ja / ko / ru / auto
            # _detect_src_lang 返回的代码刚好兼容（zh/en/ja/ko/ru）
            if src_lang == "zh":
                # 中文邮件不需要翻译，理论上不会走到这里
                return None

            request = alimt_models.TranslateGeneralRequest(
                format_type='text',
                source_language=src_lang,
                target_language='zh',
                source_text=text,
                scene='general',
            )
            response = self._alimt_client.translate_general(request)

            translated = None
            if response and response.body and response.body.data:
                translated = response.body.data.translated

            if translated and translated != text:
                logger.info("✅ 阿里云翻译成功")
                return translated

            logger.warning("⚠️ 阿里云返回空或相同文本")
            return None

        except Exception as e:
            logger.warning(f"⚠️ 阿里云翻译失败: {e}")
            return None
    def _deepl(self, text):
        if not DEEPL_API_KEY:
            return None
        try:
            import requests
            r = requests.post(
                DEEPL_API_URL,
                json={"text": [text], "target_lang": "ZH"},
                headers={"Authorization": f"DeepL-Auth-Key {DEEPL_API_KEY}"},
                timeout=15)
            if r.status_code == 200:
                t = r.json().get("translations", [{}])[0].get("text")
                if t and t != text:
                    logger.info("✅ DeepL 翻译成功")
                    return t
            else:
                logger.warning(f"DeepL 状态码: {r.status_code}")
        except Exception as e:
            logger.warning(f"DeepL 失败: {e}")
        return None

    # ---------- 切分 HTML 段 ----------
    def split_html_segments(self, html):
        segments = []
        i = 0
        n = len(html)
        while i < n:
            if html[i] == '<':
                j = html.find('>', i)
                if j == -1:
                    segments.append(('text', html[i:]))
                    break
                segments.append(('tag', html[i:j+1]))
                i = j + 1
                continue
            j = html.find('<', i)
            if j == -1:
                j = n
            segments.append(('text', html[i:j]))
            i = j
        return segments

    def is_url(self, text):
        return bool(re.search(r'https?://\S+', text))

    def translate_html(self, html):
        if not html or not ENABLE_TRANSLATION:
            return html

        soup = BeautifulSoup(html, 'html5lib')

        # 只翻译普通文本节点，不把标签和属性交给翻译服务
        for text_node in soup.find_all(string=True):
            original = str(text_node)

            if not original.strip():
                continue

            parent = text_node.parent
            if parent and parent.name in {'code', 'pre', 'a'}:
                continue

            if self.is_chinese(original):
                continue

            translated = self.translate(original)
            if translated and translated != original:
                text_node.replace_with(translated)

        # 翻译后统一修复链接转义
        for tag in soup.find_all('a', href=True):
            href = tag['href']

            while '&amp;' in href:
                href = href.replace('&amp;', '&')

            href = href.replace('&', '&amp;')
            tag['href'] = href

        if soup.body:
            return ''.join(str(child) for child in soup.body.children)

        return str(soup)
    
    def _clean_translate_artifacts(self, text):
        """清理翻译后产生的语言标注括号和 ASS 样式串

        只在翻译成功后调用，不翻译时不会触发。
        """
        if not text:
            return text

        # 1. ASS/SSA 样式串：{\fn黑体\fs22\bord1...}
        text = re.sub(r'\{[^{}]*\\[^{}]*\}', '', text)

        # 2. 语言标注括号：(英语) (韩语) (中文(简体)) 等
        lang_names = (
            r'中文(?:\([^)]*\))?|繁体中文|简体中文'
            r'|英语|英文'
            r'|韩语|韩文|朝鲜语'
            r'|日语|日文'
            r'|俄语|俄文'
            r'|法语|法文'
            r'|德语|德文'
            r'|西班牙语|西班牙文'
            r'|葡萄牙语|葡萄牙文'
            r'|意大利语|意大利文'
            r'|阿拉伯语|阿拉伯文'
        )
        text = re.sub(rf'[（(]\s*(?:{lang_names})\s*[）)]', '', text)

        return text
    def _resanitize_href(self, html):
        """翻译后修复 href 里的转义"""
        if 'href=' not in html:
            return html
        try:
            soup = BeautifulSoup(html, 'html5lib')
            for a in soup.find_all('a', href=True):
                href = a['href']
                                # 先把所有 &amp; 还原成 &，再把 & 转义成 &amp;
                # 循环处理，避免双重转义残留
                prev = None
                while prev != href:
                    prev = href
                    href = href.replace('&amp;', '&')
                href = href.replace('&', '&amp;')
                a['href'] = href
            # 只取 body 内容
            if soup.body:
                return ''.join(str(c) for c in soup.body.children)
            return str(soup)
        except Exception as e:
            logger.warning(f"_resanitize_href 失败: {e}")
            return html
    # ---------- 转义 HTML ----------
    def escape_html(self, text):
        if not text:
            return ""
        text = text.replace('&', '&amp;')
        text = text.replace('<', '&lt;')
        text = text.replace('>', '&gt;')
        return text

    def format_email_addresses(self, html):
        if not html:
            return html

        soup = BeautifulSoup(html, 'html5lib')

        # 邮件若将邮箱包在链接中，移除链接但保留文字
        for link in soup.find_all('a'):
            if EMAIL_RE.search(link.get_text()):
                link.unwrap()

        for node in list(soup.find_all(string=True)):
            if node.parent and node.parent.name in {'code', 'pre'}:
                continue

            text = str(node)
            matches = list(EMAIL_RE.finditer(text))
            if not matches:
                continue

            parts = []
            last = 0
            for match in matches:
                if last < match.start():
                    parts.append(NavigableString(text[last:match.start()]))

                code = soup.new_tag('code')
                code.string = match.group()
                parts.append(code)
                last = match.end()

            if last < len(text):
                parts.append(NavigableString(text[last:]))

            for part in parts:
                node.insert_before(part)
            node.extract()

        if soup.body:
            return ''.join(str(child) for child in soup.body.children)
        return str(soup)
    
    def build(self, data, msg=None):
        subject = data['subject']
        from_ = data['from']
        name, addr = parseaddr(from_)
        if not name and addr:
            name = addr.split('@')[0]
        if name:
            name = re.sub(r'[<>]', '', name).strip()

        # 1. 清理 HTML
        if data['html']:
            content = self.cleaner.clean(data['html'])
        elif data['plain']:
            content = self.escape_html(data['plain'])
        else:
            content = "【此邮件无正文内容】"

        # 2. PDF（仅主题命中关键词时才解析）
        if msg is not None and self.should_parse_pdf(data):
            pdf_text = self.extract_pdf_text(msg)
            if pdf_text:
                # ★ 中行 PDF 格式化
                if self.is_boc_mail(data):
                    pdf_text = self.format_boc_pdf(pdf_text)
                content += "\n\n<b>📄 PDF 附件内容</b>\n\n"
                content += self.escape_html(pdf_text)

        # 3. 超长 URL 过滤
        content = self.remove_long_urls(content)
        content = self.dedup_links(content)
        # 3.5 隐藏行清理 + 空行压缩
        content = self._preprocess_blank_lines(content)

        # ★ 调试：打印链接附近真实字符
        idx = content.find('您可能需要')
        if idx >= 0:
            logger.info(f"🔍 链接附近 repr：{repr(content[idx:idx+600])}")

        content = re.sub(r'(</a>)\s*\n+\s*(<a\s)', r'\1\n\2', content)
        
        # ★ 建行明细格式化
        if self.is_ccb_mail(data):
            content = self.format_ccb_summary(content)   # ← 先精简汇总
            content = self.format_ccb_records(content)   # ← 再格式化明细
            self._dump("③.5 建行格式化后", content)
        # 4. 翻译
        need_translation = ENABLE_TRANSLATION and not self.is_chinese(content)
        logger.info(f"🌐 需要翻译: {need_translation}")

        if need_translation:
            subject = self.translate(subject) or subject
            subject = self._clean_translate_artifacts(subject)

            content = self.translate_html(content)
            content = self._clean_translate_artifacts(content)

        # 正文中的邮箱地址用等宽字体显示，避免被识别为可点击邮箱
        content = self.format_email_addresses(content)

        # 5. 组装
        parts = []
        if name:
            parts.append(f"<b>{self.escape_html(name)}</b>")
        if addr:
            parts.append(f"<code>{self.escape_html(addr)}</code>")
        header = " ".join(parts)
        if subject:
            header += f"\n<i>{self.escape_html(subject)}</i>"
        result = f"{header}\n\n{content}"

        return result

    # ---------- 发送 ----------
    def split_message(self, text, max_length=3800):
        """按换行优先切分 HTML 文本流，并为每段补齐格式标签"""
        text = re.sub(r'(\n\s*){3,}', '\n\n', text).strip()
        if not text:
            return []

        soup = BeautifulSoup(text, 'html5lib')
        root = soup.body or soup
        allowed_tags = {'b', 'i', 'u', 's', 'code', 'pre', 'a'}

        # 保存每个可见字符及其所属格式标签
        stream = []
        for node in root.find_all(string=True):
            if not isinstance(node, NavigableString) or node.parent is None:
                continue
            if node.__class__.__name__ == 'Comment':
                continue

            parents = []
            parent = node.parent
            while parent is not None and parent is not root:
                if getattr(parent, 'name', None) in allowed_tags:
                    href = str(parent.get('href') or '') if parent.name == 'a' else ''
                    parents.append((parent.name, href))
                parent = parent.parent
            parents.reverse()

            for char in str(node):
                stream.append((char, tuple(parents)))

        if not stream:
            return [text]

        suffix = '\n\n【消息续接...】'
        prefix = '【接上条消息】\n'
        chunks = []
        start = 0

        while start < len(stream):
            prefix_length = len(prefix) if chunks else 0
            remaining = len(stream) - start

            # 剩余内容加前缀可放入一段时，作为最后一段
            if remaining <= max_length - prefix_length:
                chunks.append(stream[start:])
                break

            # 非最后一段要预留前缀和续接标记
            available = max_length - prefix_length - len(suffix)
            if available <= 0:
                raise ValueError("max_length 太小，无法容纳续接标记")

            end = start + available
            split_at = -1

            # 优先在双换行后切分
            for i in range(end - 1, start, -1):
                if stream[i][0] == '\n' and stream[i - 1][0] == '\n':
                    split_at = i + 1
                    break

            # 找不到双换行，再找单换行
            if split_at == -1:
                for i in range(end - 1, start, -1):
                    if stream[i][0] == '\n':
                        split_at = i + 1
                        break

            # 换行太靠前或没有换行，就在字符边界切，绝不截断 HTML 标签
            if split_at == -1 or split_at - start < available * 0.85:
                split_at = end

            chunks.append(stream[start:split_at])
            start = split_at

        def escape_text(value):
            return (
                value.replace('&', '&amp;')
                     .replace('<', '&lt;')
                     .replace('>', '&gt;')
            )

        def render_chunk(chunk):
            result = []
            current_tags = []

            for char, tags in chunk:
                common = 0
                while common < len(current_tags) and common < len(tags):
                    if current_tags[common] != tags[common]:
                        break
                    common += 1

                while len(current_tags) > common:
                    name, _ = current_tags.pop()
                    result.append(f'</{name}>')

                for name, href in tags[common:]:
                    if name == 'a' and href:
                        safe_href = href.replace('&', '&amp;').replace('"', '&quot;')
                        result.append(f'<a href="{safe_href}">')
                    else:
                        result.append(f'<{name}>')
                    current_tags.append((name, href))

                result.append(escape_text(char))

            while current_tags:
                name, _ = current_tags.pop()
                result.append(f'</{name}>')

            return ''.join(result)

        parts = []
        for i, chunk in enumerate(chunks):
            part = render_chunk(chunk)

            if i > 0:
                part = prefix + part
            if i < len(chunks) - 1:
                part += suffix

            parts.append(part)

        return parts

    async def send(self, text):
        text = re.sub(r'(\n\s*){3,}', '\n\n', text).strip()
        parts = self.split_message(text)

        for i, p in enumerate(parts):
            self._dump(f"② 发送前 第 {i+1}/{len(parts)} 段", p)   # ← 新增

        success = True
        for i, part in enumerate(parts):
            if not await self._send_one(part, i + 1, len(parts)):
                success = False
                break
            if i < len(parts) - 1:
                await asyncio.sleep(1)
        return success

    async def _send_one(self, part, idx, total):
        vprint("=" * 60)
        vprint(f"📤 发送 {idx}/{total}:")
        vprint(part[:500])
        vprint("=" * 60)

        # 兜底：清掉残留的 HTML 注释、空属性标签等 Telegram 不支持的标签
        part = re.sub(r'<!--.*?-->', '', part, flags=re.DOTALL)
        part = re.sub(r'<\s*code\s+[^>]*>', '<code>', part)
        part = re.sub(r'<\s*code\s*>\s*<\s*/\s*code\s*>', '', part)

        # ★ 在这里保护 @ 和 #
        soup = BeautifulSoup(part, 'html5lib')
        for text_node in soup.find_all(string=True):
            if not text_node.strip():
                continue
            if text_node.parent and text_node.parent.name in {'a', 'code', 'pre'}:
                continue
            text_node.replace_with(
                NavigableString(
                    str(text_node)
                    .replace('@', '\uFF20')
                    .replace('#', '\uFF03')
                )
            )

        if soup.body:
            part = ''.join(str(child) for child in soup.body.children)
        else:
            part = str(soup)

        self._debug_escape(part, f"发送前 {idx}/{total}")

        try:
            await self.bot.send_message(
                chat_id=self.chat_id,
                text=part,
                parse_mode=ParseMode.HTML,
                disable_web_page_preview=True,
            )
            logger.info(f"✅ 发送成功 (HTML) {idx}/{total}")
            return True
        except Exception as e:
            logger.error(f"❌ HTML 发送失败: {e}")
            logger.error(f"❌ 失败段落全文（{len(part)} 字符）：\n{part}")
            self._debug_escape(part, f"发送失败 {idx}/{total}", force=True)

            # ---- 回退到纯文本 ----
            plain = re.sub(r'<[^>]+>', '', part)
            plain = plain.replace('&amp;', '&').replace('&lt;', '<').replace('&gt;', '>')

            try:
                await self.bot.send_message(
                    chat_id=self.chat_id,
                    text=plain,
                    parse_mode=None,
                    disable_web_page_preview=True,
                )
                logger.info(f"✅ 发送成功 (纯文本) {idx}/{total}")
                return True
            except Exception as e2:
                logger.error(f"❌ 纯文本也失败: {e2}")
                logger.error(f"❌ plain 全文（{len(plain)} 字符）：\n{plain}")
                self._debug_escape(plain, f"纯文本发送失败 {idx}/{total}", force=True)
                return False

    # ---------- 主流程 ----------
    async def run(self):
        logger.info("=" * 60)
        logger.info("🚀 邮件 → Telegram 启动")
        logger.info("=" * 60)

        mail = self.connect()
        if not mail:
            return False

        try:
            ids = self.get_unread(mail)
            if not ids:
                logger.info("没有未读邮件")
                return True

            ok = 0
            for eid in ids:
                try:
                    logger.info(f"📧 处理邮件 {eid}")
                    status, data = mail.fetch(eid, '(RFC822)')
                    if status != 'OK':
                        logger.error(f"❌ 获取邮件 {eid} 失败")
                        continue

                    msg = email.message_from_bytes(data[0][1])
                    info = self.extract(msg)
                    logger.info(f"   主题: {info['subject']}")
                    logger.info(f"   发件人: {info['from']}")
                    if info['html']:
                        self._dump(f"① 解析后 HTML（邮件 {eid}）", info['html'])
                    elif info['plain']:
                        self._dump(f"① 解析后 plain（邮件 {eid}）", info['plain'])
                    text = self.build(info, msg)
                    if await self.send(text):
                        mail.store(eid, '+FLAGS', '\\Seen')
                        ok += 1
                        logger.info(f"✅ 邮件 {eid} 已发送并标记已读")
                    else:
                        logger.error(
                            f"❌ 邮件 {eid} 发送失败 | "
                            f"主题: {info['subject']} | 发件人: {info['from']}"
                        )
                except Exception as e:
                    logger.error(f"❌ 处理邮件 {eid} 出错: {e}")
                await asyncio.sleep(2)

            logger.info(f"完成: {ok}/{len(ids)}")
            return ok > 0
        finally:
            try:
                mail.close()
                mail.logout()
            except Exception:
                pass

async def main():
    bot = EmailToTelegram()
    await bot.run()


if __name__ == '__main__':
    try:
        asyncio.run(main())
        sys.exit(0)
    except Exception as e:
        logger.error(f"致命错误: {e}")
        sys.exit(1)