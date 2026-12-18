"""只读获取官方大乐透入口与规则候选链接，不加载项目配置或密钥。"""

from html.parser import HTMLParser
from urllib.request import Request, urlopen
from urllib.parse import urljoin
import json
import sys


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links, self.href, self.parts = [], None, []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.href, self.parts = dict(attrs).get("href"), []

    def handle_data(self, text):
        if self.href is not None:
            self.parts.append(text)

    def handle_endtag(self, tag):
        if tag == "a" and self.href is not None:
            self.links.append((self.href, "".join(self.parts).strip()))
            self.href = None


if __name__ == "__main__":
    url = sys.argv[1] if len(sys.argv) > 1 else "https://www.lottery.gov.cn/dlt/"
    with urlopen(Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=20) as response:
        body = response.read(2_000_000)
        charset = response.headers.get_content_charset() or "utf-8"
        text = body.decode(charset, errors="replace").replace(chr(92) + chr(34), chr(34))
        parser = Links()
        parser.feed(text)
        print(json.dumps({"url": response.url, "status": response.status,
                          "links": [{"url": urljoin(response.url, href), "text": label}
                                    for href, label in parser.links if any(s in label for s in ("规则", "大乐透", "一等奖", "二等奖"))],
                          "text": " ".join(text.split())[:80000] if len(sys.argv) > 2 else None}, ensure_ascii=False, indent=2))
