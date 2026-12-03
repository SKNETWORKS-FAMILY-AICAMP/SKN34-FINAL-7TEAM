import json
import os
import re
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

router = APIRouter()


def menu_data_file() -> Path:
    default = Path(__file__).resolve().parents[2] / "data" / "menus" / "mega" / "mega_menu.json"
    return Path(os.environ.get("CAIFE_MENU_DATA_FILE", str(default)))


# CAIFE initial common option policy, using prices from the supplied reference image.
# It is a project configuration, not a verified per-menu franchise option list.
DRINK_OPTION_GROUPS = [
    {"id": "tumbler", "label": "텀블러 선택", "choices": [
        {"id": "tumbler", "label": "텀블러 사용", "price": 0},
    ]},
    {"id": "shot", "label": "샷 선택", "choices": [
        {"id": "shot_light", "label": "연하게", "price": 0},
        {"id": "shot_1", "label": "샷 1개 추가", "price": 600},
        {"id": "shot_2", "label": "샷 2개 추가", "price": 1200},
    ]},
    {"id": "sweet", "label": "당도 선택", "choices": [
        {"id": "stevia", "label": "저당 스테비아 추가", "price": 600},
        {"id": "condensed_milk", "label": "연유 추가", "price": 700},
    ]},
    {"id": "topping", "label": "토핑 선택", "choices": [
        {"id": "whipped_cream", "label": "휘핑 추가", "price": 500},
    ]},
]


# Seven current products identified as canned drinks by their product photographs.
# The source metadata does not record packaging, so do not infer it from volume,
# temperature, or a partial name; changing the catalog requires updating this list.
CANNED_DRINK_IDS = frozenset({
    "8853a28ec06e1954e465", "2e6b54579f37b9c096f5",
    "db7a60ef5ca79661e13e", "0acead61b4f25392fe42",
    "e03f9ecdc7158033b271", "7ff23889065e4b89636d",
    "6e2fe719f1f23be77d0e",
})


def option_groups_for(item: dict) -> list:
    if item.get("group") != "음료" or item.get("id") in CANNED_DRINK_IDS:
        return []
    # The kiosk's common choice set, including shots, is offered for all
    # non-canned drinks. It is project policy, not verified franchise data.
    return DRINK_OPTION_GROUPS


def public_menu_item(item: dict) -> dict:
    # Do not trust option definitions embedded in a separately supplied menu file.
    result = {key: value for key, value in item.items() if key != "option_groups"}
    groups = option_groups_for(item)
    if groups or item.get("group") in ("푸드", "음료"):
        result["option_groups"] = groups
    return result


@router.get("/api/menus")
def get_menus() -> dict:
    """Return locally collected menu data; never substitute demonstration data."""
    data_file = menu_data_file()
    try:
        with data_file.open(encoding="utf-8") as source_file:
            items = json.load(source_file)
        if not isinstance(items, list) or not items or any(
            not isinstance(item, dict) or not item.get("id") or not item.get("name")
            for item in items
        ):
            raise ValueError("invalid menu data")
    except (OSError, UnicodeError, ValueError):
        raise HTTPException(
            status_code=503,
            detail="메뉴 데이터를 불러오지 못했어요. 데이터 파일을 확인해 주세요.",
        ) from None

    return {
        "items": [public_menu_item(item) for item in items],
        "collected_at": items[0].get("collected_at"),
        "source": items[0].get("source_url"),
    }


@router.get("/api/menu-images/{menu_id}")
def get_menu_image(menu_id: str, size: Literal["original", "card"] = "original") -> FileResponse:
    """Serve only locally downloaded images listed under a known menu ID."""
    missing = HTTPException(status_code=404, detail="이미지 정보가 없어요.")
    if not re.fullmatch(r"[0-9a-f]{20}", menu_id):
        raise missing
    images = menu_data_file().parent / "images"
    try:
        with (images / "index.json").open(encoding="utf-8") as index_file:
            index = json.load(index_file)
        filename = index.get(menu_id) if isinstance(index, dict) else None
        if not isinstance(filename, str) or filename not in {
            f"{menu_id}.png", f"{menu_id}.jpg", f"{menu_id}.webp", f"{menu_id}.gif"
        }:
            raise missing
        image = images / filename
        if size == "card":
            thumbnail = images / "cards" / f"{menu_id}.webp"
            if not thumbnail.parent.is_symlink() and thumbnail.is_file() and not thumbnail.is_symlink():
                image = thumbnail
        if not image.is_file() or image.is_symlink():
            raise missing
    except (OSError, UnicodeError, ValueError):
        raise missing from None
    media_type = {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".webp": "image/webp",
        ".gif": "image/gif",
    }[image.suffix]
    return FileResponse(
        image,
        media_type=media_type,
        headers={"Cache-Control": "public, max-age=3600", "X-Content-Type-Options": "nosniff"},
    )
