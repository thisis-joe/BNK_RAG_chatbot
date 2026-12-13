"""Public BNK deposit disclosure catalogs. No login or browser session required."""
import re
import time
from dataclasses import dataclass
from urllib.parse import urlencode

import requests
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

BUSAN = "https://www.busanbank.co.kr"
KN = "https://www.knbank.co.kr/ib20"
CATEGORIES = {
    "319002001": "적립식예금",
    "320002002": "거치식예금",
    "321002003": "입출금자유예금",
    "322002004": "주택청약관련예금",
    "323002005": "외화예금",
}
STOPPED = re.compile(r"판매(종료|중단|중지|정지)|신규취급중단")


@dataclass(frozen=True)
class Document:
    bank: str
    category: str
    name: str
    url: str

    @property
    def product(self):
        return re.sub(r"\s*(상품설명서|특약|약관)$", "", self.name).strip() or self.name


def download(session, url):
    time.sleep(0.4)
    with session.get(url, timeout=(10, 40), allow_redirects=False, stream=True) as response:
        if response.status_code != 200:
            raise ValueError(f"HTTP {response.status_code}: {url}")
        body = bytearray()
        for block in response.iter_content(65536):
            body.extend(block)
            if len(body) > 32 * 1024 * 1024:
                raise ValueError(f"Oversized response: {url}")
        return bytes(body)


def busan_docs(soup, category):
    docs = {}
    rows = soup.select("tr:has(td.txt-l)")
    if not rows:
        raise ValueError(f"Missing Busan catalog: {category}")
    active_rows = 0
    for row in rows:
        cell = row.select_one("td.txt-l")
        if not cell or STOPPED.search(re.sub(r"\s+", "", cell.text)):
            continue
        active_rows += 1
        for link in row.select("a[filename]"):
            path = link["filename"].strip()
            if not path.startswith("/vupload/") or not path.lower().endswith(".pdf"):
                continue
            name = re.sub(r"(?:\.pdf)?\s*다운로드$", "", link["title"], flags=re.I).strip()
            docs[path] = Document("BNK부산은행", category, name, BUSAN + path)
    if not docs and (active_rows or category != "주택청약관련예금"):
        raise ValueError(f"Empty Busan catalog: {category}")
    return list(docs.values())


def kn_page(soup):
    rows = []
    for cell in soup.select("td.tal"):
        number = int(cell.find_previous_sibling("td").get_text(strip=True))
        link = cell.select_one("a[onclick*=fncFileDown]")
        if not link:
            raise ValueError(f"Missing KN link: {number}")
        detail, serial = re.findall(r"'(\d+)'", link["onclick"])
        name = " ".join(link.text.split())
        params = urlencode(dict(AGRM_FOM_SRC_DIS_CD="05", AGRM_FOM_SRC_DTL_NO=detail,
                                ANEX_FIL_SRNO=serial, BHP_ACTION_TYPE="F",
                                ib20_cur_mnu_file="BHPCSC030205000"))
        url = f"{KN}/fil/BHPCSCR10LSTA07M?{params}"
        rows.append((number, Document("BNK경남은행", "예금", name, url)))
    if not rows:
        raise ValueError("Empty KN catalog")
    return rows


def catalog(session):
    def page(url):
        return BeautifulSoup(download(session, url).decode("utf-8"), "html.parser")

    docs = []
    for code, category in CATEGORIES.items():
        docs.extend(busan_docs(page(f"{BUSAN}/ib20/mnu/BHPCSC{code}"), category))
    expected = None
    for index in range(1, 101):
        rows = kn_page(page(f"{KN}/mnu/BHPCSC030205000?currPage={index}"))
        if expected is None:
            expected = rows[0][0]
        for number, doc in rows:
            if number != expected:
                raise ValueError("KN pagination changed during crawl")
            expected -= 1
            if not STOPPED.search(doc.name.replace(" ", "")):
                docs.append(doc)
        if expected == 0:
            break
    if expected or not any(d.bank == "BNK경남은행" for d in docs):
        raise ValueError("Incomplete KN catalog")
    return list(dict.fromkeys(docs))


def client():
    session = requests.Session()
    retries = Retry(total=2, backoff_factor=1, status_forcelist=(429, 500, 502, 503, 504))
    session.mount("https://", HTTPAdapter(max_retries=retries))
    return session
