"""Private service client and source revision checks for approved feedback."""

import hashlib
import json
import os
import re
from urllib.request import Request, urlopen


def feedback_revision(row):
    packed = json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(packed.encode("utf-8")).hexdigest()


def embedding_text(text):
    # Keep the store's common abbreviation unambiguous in both queries and cases.
    return re.sub(r"(?<![가-힣])아아(?:메)?(?=$|\s|[0-9]|[한두세네잔개])",
                  "아이스 아메리카노", text)


def request_json(url, *, body=None, method=None, timeout=3):
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    request = Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    with urlopen(request, timeout=timeout) as response:
        return json.load(response)


def feedback_scores(text, rows):
    url = os.environ.get("CAIFE_VECTOR_SEARCH_URL", "").rstrip("/")
    if not url or not rows:
        return {}
    hits = request_json(url + "/search", body={"text": text}, timeout=1.5)["hits"]
    source = {row["id"]: row for row in rows}
    return {
        hit["id"]: hit["score"] for hit in hits
        if hit["id"] in source and hit["revision"] == feedback_revision(source[hit["id"]])
    }
