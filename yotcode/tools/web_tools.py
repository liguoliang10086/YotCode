"""WebFetch / WebSearch 工具。

WebFetch 直接抓取 URL，HTML 会被转成可读文本；WebSearch 根据 settings 里的
webSearch.provider 选择 Brave 或 Tavily（需要对应 API Key）。
"""
from __future__ import annotations  # 类型注解延迟求值：只做提示，运行时不计算，避免循环导入

import html as html_lib  # 导入 html 模块，之后可以用 模块名.功能 调用
import json  # 导入 json 模块，之后可以用 模块名.功能 调用
import os  # 导入 os 模块，之后可以用 模块名.功能 调用
import re  # 导入 re 模块，之后可以用 模块名.功能 调用
from html.parser import HTMLParser  # 从指定模块导入名称（相对导入时点号表示当前包）
from typing import Any  # 从指定模块导入名称（相对导入时点号表示当前包）
from urllib.parse import parse_qs, urljoin, urlparse  # 从指定模块导入名称（相对导入时点号表示当前包）

import httpx  # 导入 httpx 模块，之后可以用 模块名.功能 调用

from ..utils import truncate_middle  # 从指定模块导入名称（相对导入时点号表示当前包）
from .base import Tool, ToolContext, ToolResult  # 从指定模块导入名称（相对导入时点号表示当前包）

USER_AGENT = (  # 给变量 USER_AGENT 赋值；冒号后面是类型提示，不强制检查
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "  # 执行一行 Python 代码
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36 YotCode/0.1"  # 执行一行 Python 代码
)  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
MAX_BYTES = 3 * 1024 * 1024  # 给变量 MAX_BYTES 赋值；冒号后面是类型提示，不强制检查


class _TextExtractor(HTMLParser):  # 定义类 _TextExtractor，继承 HTMLParser
    SKIP = {"script", "style", "noscript", "svg", "canvas", "template", "iframe"}  # 给变量 SKIP 赋值；冒号后面是类型提示，不强制检查
    BLOCK = {  # 给变量 BLOCK 赋值；冒号后面是类型提示，不强制检查
        "p", "div", "section", "article", "header", "footer", "main", "aside",  # 执行一行 Python 代码
        "h1", "h2", "h3", "h4", "h5", "h6", "li", "tr", "br", "hr", "pre",  # 执行一行 Python 代码
        "table", "blockquote", "ul", "ol", "dl", "dt", "dd", "form", "nav",  # 执行一行 Python 代码
    }  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

    def __init__(self) -> None:  # 定义函数 __init__：self 相当于 Java 的 this，必须写在第一个参数
        super().__init__(convert_charrefs=True)  # 调用父类（超类）的实现，等价于 Java 的 super.xxx()
        self.parts: list[str] = []  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.links: list[tuple[str, str]] = []  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self.title = ""  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._skip_depth = 0  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._in_title = False  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._current_link: str | None = None  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        self._link_text: list[str] = []  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:  # 定义函数 handle_starttag：self 相当于 Java 的 this，必须写在第一个参数
        attrs_dict = dict(attrs)  # 给变量 attrs_dict 赋值；冒号后面是类型提示，不强制检查
        if tag in self.SKIP:  # 条件判断：条件成立才执行下面缩进的代码
            self._skip_depth += 1  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
            return  # 返回结果并结束当前函数；没有值就返回 None
        if tag == "title":  # 条件判断：条件成立才执行下面缩进的代码
            self._in_title = True  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        if tag == "a" and attrs_dict.get("href"):  # 条件判断：条件成立才执行下面缩进的代码
            self._current_link = attrs_dict["href"]  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
            self._link_text = []  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        if tag in self.BLOCK:  # 条件判断：条件成立才执行下面缩进的代码
            self.parts.append("\n")  # 往列表末尾追加一个元素
        if tag == "li":  # 条件判断：条件成立才执行下面缩进的代码
            self.parts.append("- ")  # 往列表末尾追加一个元素

    def handle_endtag(self, tag: str) -> None:  # 定义函数 handle_endtag：self 相当于 Java 的 this，必须写在第一个参数
        if tag in self.SKIP and self._skip_depth:  # 条件判断：条件成立才执行下面缩进的代码
            self._skip_depth -= 1  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
            return  # 返回结果并结束当前函数；没有值就返回 None
        if tag == "title":  # 条件判断：条件成立才执行下面缩进的代码
            self._in_title = False  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        if tag == "a" and self._current_link:  # 条件判断：条件成立才执行下面缩进的代码
            text = "".join(self._link_text).strip()  # 给变量 text 赋值；冒号后面是类型提示，不强制检查
            if text and len(self.links) < 60:  # 条件判断：条件成立才执行下面缩进的代码
                self.links.append((text[:120], self._current_link))  # 往列表末尾追加一个元素
            self._current_link = None  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
        if tag in self.BLOCK:  # 条件判断：条件成立才执行下面缩进的代码
            self.parts.append("\n")  # 往列表末尾追加一个元素

    def handle_data(self, data: str) -> None:  # 定义函数 handle_data：self 相当于 Java 的 this，必须写在第一个参数
        if self._skip_depth:  # 条件判断：条件成立才执行下面缩进的代码
            return  # 返回结果并结束当前函数；没有值就返回 None
        if self._in_title:  # 条件判断：条件成立才执行下面缩进的代码
            self.title += data.strip() + " "  # 访问当前对象自身的属性或方法（self 就是 Java 的 this）
            return  # 返回结果并结束当前函数；没有值就返回 None
        if self._current_link is not None:  # 条件判断：条件成立才执行下面缩进的代码
            self._link_text.append(data)  # 往列表末尾追加一个元素
        self.parts.append(data)  # 往列表末尾追加一个元素

    def text(self) -> str:  # 定义函数 text：self 相当于 Java 的 this，必须写在第一个参数
        raw = "".join(self.parts)  # 给变量 raw 赋值；冒号后面是类型提示，不强制检查
        raw = re.sub(r"[ \t\u00a0]+", " ", raw)  # 给变量 raw 赋值；冒号后面是类型提示，不强制检查
        raw = re.sub(r"\n\s*\n\s*\n+", "\n\n", raw)  # 给变量 raw 赋值；冒号后面是类型提示，不强制检查
        lines = [line.strip() for line in raw.splitlines()]  # 给变量 lines 赋值；冒号后面是类型提示，不强制检查
        return "\n".join(line for line in lines if line)  # 返回结果并结束当前函数；没有值就返回 None


def html_to_text(html: str, base_url: str = "") -> tuple[str, str, list[tuple[str, str]]]:  # 定义函数 html_to_text：self 相当于 Java 的 this，必须写在第一个参数
    parser = _TextExtractor()  # 给变量 parser 赋值；冒号后面是类型提示，不强制检查
    try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
        parser.feed(html)  # 执行一行 Python 代码
    except Exception:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
        pass  # 空语句：什么都不做，仅用于占位保证语法完整
    text = parser.text()  # 给变量 text 赋值；冒号后面是类型提示，不强制检查
    if base_url:  # 条件判断：条件成立才执行下面缩进的代码
        links = [(label, urljoin(base_url, href)) for label, href in parser.links]  # 给变量 links 赋值；冒号后面是类型提示，不强制检查
    else:  # 否则：上面条件都不成立时执行这里
        links = parser.links  # 给变量 links 赋值；冒号后面是类型提示，不强制检查
    return parser.title.strip(), text, links  # 返回结果并结束当前函数；没有值就返回 None


def _relevant(text: str, prompt: str, max_chars: int = 16_000) -> str:  # 定义函数 _relevant：self 相当于 Java 的 this，必须写在第一个参数
    if not prompt or len(text) <= max_chars:  # 条件判断：条件成立才执行下面缩进的代码
        return text[:max_chars]  # 返回结果并结束当前函数；没有值就返回 None
    words = {  # 给变量 words 赋值；冒号后面是类型提示，不强制检查
        w.lower() for w in re.findall(r"[A-Za-z0-9_\u4e00-\u9fff]{3,}", prompt)  # 执行一行 Python 代码
    }  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    if not words:  # 条件判断：条件成立才执行下面缩进的代码
        return text[:max_chars]  # 返回结果并结束当前函数；没有值就返回 None
    chunks = re.split(r"\n\s*\n", text)  # 给变量 chunks 赋值；冒号后面是类型提示，不强制检查
    scored: list[tuple[int, int, str]] = []  # 给变量 scored 赋值；冒号后面是类型提示，不强制检查
    for index, chunk in enumerate(chunks):  # 循环遍历：依次取出序列里的每个元素
        lowered = chunk.lower()  # 给变量 lowered 赋值；冒号后面是类型提示，不强制检查
        score = sum(lowered.count(word) for word in words)  # 给变量 score 赋值；冒号后面是类型提示，不强制检查
        if score:  # 条件判断：条件成立才执行下面缩进的代码
            scored.append((score, index, chunk))  # 往列表末尾追加一个元素
    scored.sort(key=lambda item: (-item[0], item[1]))  # 执行一行 Python 代码
    picked: list[tuple[int, str]] = []  # 给变量 picked 赋值；冒号后面是类型提示，不强制检查
    total = 0  # 给变量 total 赋值；冒号后面是类型提示，不强制检查
    for score, index, chunk in scored:  # 循环遍历：依次取出序列里的每个元素
        if total + len(chunk) > max_chars and picked:  # 条件判断：条件成立才执行下面缩进的代码
            break  # 跳出当前循环，不再继续
        picked.append((index, chunk))  # 往列表末尾追加一个元素
        total += len(chunk)  # 执行一行 Python 代码
    if not picked:  # 条件判断：条件成立才执行下面缩进的代码
        return text[:max_chars]  # 返回结果并结束当前函数；没有值就返回 None
    picked.sort(key=lambda item: item[0])  # 执行一行 Python 代码
    return "\n\n".join(chunk for _, chunk in picked)[:max_chars]  # 返回结果并结束当前函数；没有值就返回 None


class WebFetchTool(Tool):  # 定义类 WebFetchTool，继承 Tool
    name = "WebFetch"  # 给变量 name 赋值；冒号后面是类型提示，不强制检查
    read_only = True  # 给变量 read_only 赋值；冒号后面是类型提示，不强制检查
    description = (  # 给变量 description 赋值；冒号后面是类型提示，不强制检查
        "Fetches a URL and returns its content converted to readable text (HTML is "  # 执行一行 Python 代码
        "stripped of markup). Use it to read documentation or pages the user links. "  # 执行一行 Python 代码
        "The URL must be fully formed (https://...). Include a short prompt describing "  # 执行一行 Python 代码
        "what information you need so the excerpt can focus on it."  # 执行一行 Python 代码
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    input_schema = {  # 给变量 input_schema 赋值；冒号后面是类型提示，不强制检查
        "type": "object",  # 执行一行 Python 代码
        "properties": {  # 执行一行 Python 代码
            "url": {"type": "string", "description": "Fully formed URL, including https://."},  # 执行一行 Python 代码
            "prompt": {"type": "string", "description": "What to extract from the page."},  # 执行一行 Python 代码
        },  # 执行一行 Python 代码
        "required": ["url"],  # 执行一行 Python 代码
    }  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

    def summary(self, data: dict[str, Any]) -> str:  # 定义函数 summary：self 相当于 Java 的 this，必须写在第一个参数
        return str(data.get("url") or "")  # 返回结果并结束当前函数；没有值就返回 None

    async def run(self, data: dict[str, Any], ctx: ToolContext) -> ToolResult:  # 定义异步函数 run：调用时要 await，不会卡住整个程序
        url = str(data.get("url") or "").strip()  # 安全读取字典的值：键不存在时返回默认值而不报错
        if not url:  # 条件判断：条件成立才执行下面缩进的代码
            return self.error("url is required")  # 返回结果并结束当前函数；没有值就返回 None
        if not re.match(r"^https?://", url, re.I):  # 条件判断：条件成立才执行下面缩进的代码
            if url.startswith("//"):  # 条件判断：条件成立才执行下面缩进的代码
                url = "https:" + url  # 给变量 url 赋值；冒号后面是类型提示，不强制检查
            else:  # 否则：上面条件都不成立时执行这里
                url = "https://" + url  # 给变量 url 赋值；冒号后面是类型提示，不强制检查
        cache: dict[str, Any] = ctx.state.setdefault("web_cache", {})  # 给变量 cache 赋值；冒号后面是类型提示，不强制检查
        if url in cache:  # 条件判断：条件成立才执行下面缩进的代码
            payload = cache[url]  # 给变量 payload 赋值；冒号后面是类型提示，不强制检查
        else:  # 否则：上面条件都不成立时执行这里
            try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
                async with httpx.AsyncClient(  # 异步上下文管理器：离开时自动释放异步资源
                    timeout=httpx.Timeout(30.0, connect=15.0),  # 给变量 timeout 赋值；冒号后面是类型提示，不强制检查
                    follow_redirects=True,  # 给变量 follow_redirects 赋值；冒号后面是类型提示，不强制检查
                    headers={"user-agent": USER_AGENT, "accept-language": "en,zh-CN;q=0.8"},  # 给变量 headers 赋值；冒号后面是类型提示，不强制检查
                ) as client:  # 执行一行 Python 代码
                    async with client.stream("GET", url) as response:  # 异步上下文管理器：离开时自动释放异步资源
                        if response.status_code >= 400:  # 条件判断：条件成立才执行下面缩进的代码
                            return self.error(  # 返回结果并结束当前函数；没有值就返回 None
                                f"Request failed with HTTP {response.status_code} for {url}"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
                            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
                        chunks: list[bytes] = []  # 给变量 chunks 赋值；冒号后面是类型提示，不强制检查
                        size = 0  # 给变量 size 赋值；冒号后面是类型提示，不强制检查
                        async for chunk in response.aiter_bytes():  # 异步循环：逐个获取异步迭代器产出的值
                            chunks.append(chunk)  # 往列表末尾追加一个元素
                            size += len(chunk)  # 执行一行 Python 代码
                            if size > MAX_BYTES:  # 条件判断：条件成立才执行下面缩进的代码
                                break  # 跳出当前循环，不再继续
                        raw = b"".join(chunks)  # 给变量 raw 赋值；冒号后面是类型提示，不强制检查
                        content_type = response.headers.get("content-type", "")  # 安全读取字典的值：键不存在时返回默认值而不报错
                        payload = {  # 给变量 payload 赋值；冒号后面是类型提示，不强制检查
                            "content_type": content_type,  # 执行一行 Python 代码
                            "final_url": str(response.url),  # 执行一行 Python 代码
                            "raw": raw,  # 执行一行 Python 代码
                        }  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
                        cache[url] = payload  # 执行一行 Python 代码
            except httpx.HTTPError as exc:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
                return self.error(f"Could not fetch {url}: {exc}")  # 返回结果并结束当前函数；没有值就返回 None

        content_type = payload["content_type"]  # 给变量 content_type 赋值；冒号后面是类型提示，不强制检查
        raw: bytes = payload["raw"]  # 给变量 raw 赋值；冒号后面是类型提示，不强制检查
        final_url = payload["final_url"]  # 给变量 final_url 赋值；冒号后面是类型提示，不强制检查
        if any(k in content_type for k in ("text/", "json", "xml", "javascript")):  # 条件判断：条件成立才执行下面缩进的代码
            body = raw.decode("utf-8", errors="replace")  # 给变量 body 赋值；冒号后面是类型提示，不强制检查
        else:  # 否则：上面条件都不成立时执行这里
            return self.error(  # 返回结果并结束当前函数；没有值就返回 None
                f"Unsupported content type '{content_type or 'unknown'}' at {url}. "  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
                "WebFetch only handles text/HTML/JSON."  # 执行一行 Python 代码
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

        if "html" in content_type or body.lstrip().lower().startswith(("<!doctype", "<html")):  # 条件判断：条件成立才执行下面缩进的代码
            title, text, links = html_to_text(body, final_url)  # 执行一行 Python 代码
            excerpt = _relevant(text, str(data.get("prompt") or ""))  # 安全读取字典的值：键不存在时返回默认值而不报错
            parts = [f"# {title or final_url}", f"URL: {final_url}"]  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
            if final_url != url:  # 条件判断：条件成立才执行下面缩进的代码
                parts.append(f"(redirected from {url})")  # 往列表末尾追加一个元素
            parts.append("")  # 往列表末尾追加一个元素
            parts.append(excerpt)  # 往列表末尾追加一个元素
            if links:  # 条件判断：条件成立才执行下面缩进的代码
                parts.append("\n## Links")  # 往列表末尾追加一个元素
                parts.extend(f"- [{label}]({href})" for label, href in links[:30])  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
            out = "\n".join(parts)  # 给变量 out 赋值；冒号后面是类型提示，不强制检查
        else:  # 否则：上面条件都不成立时执行这里
            out = f"URL: {final_url}\n\n{body}"  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接

        out, truncated = truncate_middle(out, 40_000)  # 执行一行 Python 代码
        if truncated:  # 条件判断：条件成立才执行下面缩进的代码
            out += "\n\n... (content truncated)"  # 执行一行 Python 代码
        return self.ok(out, url=final_url, bytes=len(raw))  # 返回结果并结束当前函数；没有值就返回 None


class WebSearchTool(Tool):  # 定义类 WebSearchTool，继承 Tool
    name = "WebSearch"  # 给变量 name 赋值；冒号后面是类型提示，不强制检查
    read_only = True  # 给变量 read_only 赋值；冒号后面是类型提示，不强制检查
    description = (  # 给变量 description 赋值；冒号后面是类型提示，不强制检查
        "Search the web and return titles, URLs and snippets. Use for current "  # 执行一行 Python 代码
        "information beyond your knowledge cutoff. After searching, use WebFetch to "  # 执行一行 Python 代码
        "read the most relevant result. Results come from DuckDuckGo by default; set "  # 执行一行 Python 代码
        "BRAVE_API_KEY or TAVILY_API_KEY for better quality."  # 执行一行 Python 代码
    )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
    input_schema = {  # 给变量 input_schema 赋值；冒号后面是类型提示，不强制检查
        "type": "object",  # 执行一行 Python 代码
        "properties": {  # 执行一行 Python 代码
            "query": {"type": "string", "description": "Search query."},  # 执行一行 Python 代码
            "allowed_domains": {  # 执行一行 Python 代码
                "type": "array", "items": {"type": "string"},  # 执行一行 Python 代码
                "description": "Only include results from these domains.",  # 执行一行 Python 代码
            },  # 执行一行 Python 代码
            "blocked_domains": {  # 执行一行 Python 代码
                "type": "array", "items": {"type": "string"},  # 执行一行 Python 代码
                "description": "Exclude results from these domains.",  # 执行一行 Python 代码
            },  # 执行一行 Python 代码
            "max_results": {"type": "integer", "description": "1-10, default 8."},  # 执行一行 Python 代码
        },  # 执行一行 Python 代码
        "required": ["query"],  # 执行一行 Python 代码
    }  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

    def summary(self, data: dict[str, Any]) -> str:  # 定义函数 summary：self 相当于 Java 的 this，必须写在第一个参数
        return str(data.get("query") or "")  # 返回结果并结束当前函数；没有值就返回 None

    async def run(self, data: dict[str, Any], ctx: ToolContext) -> ToolResult:  # 定义异步函数 run：调用时要 await，不会卡住整个程序
        query = str(data.get("query") or "").strip()  # 安全读取字典的值：键不存在时返回默认值而不报错
        if not query:  # 条件判断：条件成立才执行下面缩进的代码
            return self.error("query is required")  # 返回结果并结束当前函数；没有值就返回 None
        limit = max(1, min(int(data.get("max_results") or 8), 10))  # 安全读取字典的值：键不存在时返回默认值而不报错
        allowed = [str(d).lower() for d in (data.get("allowed_domains") or [])]  # 安全读取字典的值：键不存在时返回默认值而不报错
        blocked = [str(d).lower() for d in (data.get("blocked_domains") or [])]  # 安全读取字典的值：键不存在时返回默认值而不报错

        provider = ctx.config.web_search_provider  # 给变量 provider 赋值；冒号后面是类型提示，不强制检查
        env = {**os.environ, **(ctx.config.env or {})}  # 给变量 env 赋值；冒号后面是类型提示，不强制检查
        results: list[dict[str, str]] = []  # 给变量 results 赋值；冒号后面是类型提示，不强制检查
        errors: list[str] = []  # 给变量 errors 赋值；冒号后面是类型提示，不强制检查
        tavily = env.get("TAVILY_API_KEY")  # 安全读取字典的值：键不存在时返回默认值而不报错
        brave = env.get("BRAVE_API_KEY")  # 安全读取字典的值：键不存在时返回默认值而不报错

        try:  # try 块：下面代码如果抛异常，会被后面的 except 接住
            if provider == "tavily" or (not provider and tavily):  # 条件判断：条件成立才执行下面缩进的代码
                results = await self._tavily(query, limit, tavily or "")  # 给变量 results 赋值；冒号后面是类型提示，不强制检查
            elif provider == "brave" or (not provider and brave):  # 否则如果：前面条件都不成立时，再判断这个条件
                results = await self._brave(query, limit, brave or "")  # 给变量 results 赋值；冒号后面是类型提示，不强制检查
            else:  # 否则：上面条件都不成立时执行这里
                results = await self._duckduckgo(query, limit)  # 给变量 results 赋值；冒号后面是类型提示，不强制检查
        except Exception as exc:  # except 块：捕获到异常时执行；as 后面的变量保存异常对象
            errors.append(str(exc))  # 往列表末尾追加一个元素

        if not results and not errors:  # 条件判断：条件成立才执行下面缩进的代码
            errors.append("no results returned")  # 往列表末尾追加一个元素

        def domain_ok(url: str) -> bool:  # 定义函数 domain_ok：self 相当于 Java 的 this，必须写在第一个参数
            host = (urlparse(url).hostname or "").lower()  # 给变量 host 赋值；冒号后面是类型提示，不强制检查
            if blocked and any(host == d or host.endswith("." + d) for d in blocked):  # 条件判断：条件成立才执行下面缩进的代码
                return False  # 返回结果并结束当前函数；没有值就返回 None
            if allowed and not any(host == d or host.endswith("." + d) for d in allowed):  # 条件判断：条件成立才执行下面缩进的代码
                return False  # 返回结果并结束当前函数；没有值就返回 None
            return True  # 返回结果并结束当前函数；没有值就返回 None

        results = [r for r in results if domain_ok(r.get("url", ""))]  # 安全读取字典的值：键不存在时返回默认值而不报错
        if not results:  # 条件判断：条件成立才执行下面缩进的代码
            return self.error(  # 返回结果并结束当前函数；没有值就返回 None
                "Web search returned no results"  # 执行一行 Python 代码
                + (f" ({'; '.join(errors)})" if errors else "")  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
                + ". Try WebFetch on a known URL instead."  # 执行一行 Python 代码
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        lines = [f"Search results for: {query}", ""]  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
        for index, result in enumerate(results[:limit], 1):  # 循环遍历：依次取出序列里的每个元素
            lines.append(f"{index}. {result.get('title', 'Untitled')}")  # 往列表末尾追加一个元素
            lines.append(f"   {result.get('url', '')}")  # 往列表末尾追加一个元素
            snippet = re.sub(r"\s+", " ", result.get("snippet") or "").strip()  # 安全读取字典的值：键不存在时返回默认值而不报错
            if snippet:  # 条件判断：条件成立才执行下面缩进的代码
                lines.append(f"   {snippet[:400]}")  # 往列表末尾追加一个元素
            lines.append("")  # 往列表末尾追加一个元素
        return self.ok("\n".join(lines), count=len(results))  # 返回结果并结束当前函数；没有值就返回 None

    async def _tavily(self, query: str, limit: int, key: str) -> list[dict[str, str]]:  # 定义异步函数 _tavily：调用时要 await，不会卡住整个程序
        if not key:  # 条件判断：条件成立才执行下面缩进的代码
            raise RuntimeError("TAVILY_API_KEY is not set")  # 主动抛出异常，交给上层 except 处理
        async with httpx.AsyncClient(timeout=30) as client:  # 异步上下文管理器：离开时自动释放异步资源
            response = await client.post(  # 给变量 response 赋值；冒号后面是类型提示，不强制检查
                "https://api.tavily.com/search",  # 执行一行 Python 代码
                json={"api_key": key, "query": query, "max_results": limit,  # 给变量 json 赋值；冒号后面是类型提示，不强制检查
                      "search_depth": "advanced", "include_answer": False},  # 执行一行 Python 代码
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
            response.raise_for_status()  # 执行一行 Python 代码
            payload = response.json()  # 给变量 payload 赋值；冒号后面是类型提示，不强制检查
        return [  # 返回结果并结束当前函数；没有值就返回 None
            {"title": item.get("title", ""), "url": item.get("url", ""),  # 安全读取字典的值：键不存在时返回默认值而不报错
             "snippet": item.get("content", "")}  # 安全读取字典的值：键不存在时返回默认值而不报错
            for item in payload.get("results") or []  # 循环遍历：依次取出序列里的每个元素
        ]  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束

    async def _brave(self, query: str, limit: int, key: str) -> list[dict[str, str]]:  # 定义异步函数 _brave：调用时要 await，不会卡住整个程序
        if not key:  # 条件判断：条件成立才执行下面缩进的代码
            raise RuntimeError("BRAVE_API_KEY is not set")  # 主动抛出异常，交给上层 except 处理
        async with httpx.AsyncClient(timeout=30) as client:  # 异步上下文管理器：离开时自动释放异步资源
            response = await client.get(  # 安全读取字典的值：键不存在时返回默认值而不报错
                "https://api.search.brave.com/res/v1/web/search",  # 执行一行 Python 代码
                params={"q": query, "count": limit},  # 给变量 params 赋值；冒号后面是类型提示，不强制检查
                headers={"X-Subscription-Token": key, "Accept": "application/json"},  # 给变量 headers 赋值；冒号后面是类型提示，不强制检查
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
            response.raise_for_status()  # 执行一行 Python 代码
            payload = response.json()  # 给变量 payload 赋值；冒号后面是类型提示，不强制检查
        out = []  # 给变量 out 赋值；冒号后面是类型提示，不强制检查
        for item in (payload.get("web") or {}).get("results") or []:  # 循环遍历：依次取出序列里的每个元素
            out.append({  # 往列表末尾追加一个元素
                "title": item.get("title", ""),  # 安全读取字典的值：键不存在时返回默认值而不报错
                "url": item.get("url", ""),  # 安全读取字典的值：键不存在时返回默认值而不报错
                "snippet": item.get("description", ""),  # 安全读取字典的值：键不存在时返回默认值而不报错
            })  # 执行一行 Python 代码
        return out  # 返回结果并结束当前函数；没有值就返回 None

    async def _duckduckgo(self, query: str, limit: int) -> list[dict[str, str]]:  # 定义异步函数 _duckduckgo：调用时要 await，不会卡住整个程序
        async with httpx.AsyncClient(  # 异步上下文管理器：离开时自动释放异步资源
            timeout=httpx.Timeout(25.0, connect=12.0),  # 给变量 timeout 赋值；冒号后面是类型提示，不强制检查
            follow_redirects=True,  # 给变量 follow_redirects 赋值；冒号后面是类型提示，不强制检查
            headers={"user-agent": USER_AGENT},  # 给变量 headers 赋值；冒号后面是类型提示，不强制检查
        ) as client:  # 执行一行 Python 代码
            response = await client.post(  # 给变量 response 赋值；冒号后面是类型提示，不强制检查
                "https://html.duckduckgo.com/html/",  # 执行一行 Python 代码
                data={"q": query, "kl": "wt-wt"},  # 给变量 data 赋值；冒号后面是类型提示，不强制检查
            )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
            if response.status_code >= 400:  # 条件判断：条件成立才执行下面缩进的代码
                raise RuntimeError(f"DuckDuckGo HTTP {response.status_code}")  # 主动抛出异常，交给上层 except 处理
            page = response.text  # 给变量 page 赋值；冒号后面是类型提示，不强制检查

        pattern = re.compile(  # 给变量 pattern 赋值；冒号后面是类型提示，不强制检查
            r'<a[^>]+class="result__a"[^>]+href="(?P<href>[^"]+)"[^>]*>(?P<title>.*?)</a>',  # 执行一行 Python 代码
            re.S,  # 执行一行 Python 代码
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        snippet_re = re.compile(  # 给变量 snippet_re 赋值；冒号后面是类型提示，不强制检查
            r'class="result__snippet"[^>]*>(?P<snippet>.*?)</a>', re.S  # 执行一行 Python 代码
        )  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        snippets = [  # 给变量 snippets 赋值；冒号后面是类型提示，不强制检查
            _clean_html(m.group("snippet")) for m in snippet_re.finditer(page)  # 下划线开头表示约定上的内部变量/函数，不建议外部直接使用
        ]  # 多行语句的结束括号，表示前面的参数/元素列表到这里结束
        results: list[dict[str, str]] = []  # 给变量 results 赋值；冒号后面是类型提示，不强制检查
        for index, match in enumerate(pattern.finditer(page)):  # 循环遍历：依次取出序列里的每个元素
            href = html_lib.unescape(match.group("href"))  # f-string：把 {变量} 的值嵌进字符串，等价于 Java 字符串拼接
            if href.startswith("//"):  # 条件判断：条件成立才执行下面缩进的代码
                href = "https:" + href  # 给变量 href 赋值；冒号后面是类型提示，不强制检查
            if "duckduckgo.com/l/" in href:  # 条件判断：条件成立才执行下面缩进的代码
                query_params = parse_qs(urlparse(href).query)  # 给变量 query_params 赋值；冒号后面是类型提示，不强制检查
                href = (query_params.get("uddg") or [href])[0]  # 安全读取字典的值：键不存在时返回默认值而不报错
            title = _clean_html(match.group("title"))  # 给变量 title 赋值；冒号后面是类型提示，不强制检查
            if not title or not href.startswith("http"):  # 条件判断：条件成立才执行下面缩进的代码
                continue  # 跳过本轮循环剩下的代码，直接进入下一轮
            results.append({  # 往列表末尾追加一个元素
                "title": title,  # 执行一行 Python 代码
                "url": href,  # 执行一行 Python 代码
                "snippet": snippets[index] if index < len(snippets) else "",  # 执行一行 Python 代码
            })  # 执行一行 Python 代码
            if len(results) >= limit:  # 条件判断：条件成立才执行下面缩进的代码
                break  # 跳出当前循环，不再继续
        return results  # 返回结果并结束当前函数；没有值就返回 None


def _clean_html(raw: str) -> str:  # 定义函数 _clean_html：self 相当于 Java 的 this，必须写在第一个参数
    text = re.sub(r"<[^>]+>", "", raw)  # 给变量 text 赋值；冒号后面是类型提示，不强制检查
    return re.sub(r"\s+", " ", html_lib.unescape(text)).strip()  # 返回结果并结束当前函数；没有值就返回 None
