#!/usr/bin/env python3
"""Cue가 보낸 경품·설문 JSON을 이벤트 보드(events.json)에 멱등 병합한다.

이 보드는 데이터를 event-board.html 안에 두지 않는다.
  · event-board.html = 껍데기(레이아웃·스크립트)만
  · events.json      = 이벤트 배열 (유일한 데이터 출처)
그래서 병합은 "HTML에 카드를 덧붙이는 일"이 아니라 "JSON을 갱신하는 일"이고,
같은 입력을 몇 번 넣어도 결과가 같다(멱등). 화면은 JSON을 다시 읽어 그린다.

표준 값(화면이 이 값으로만 집계한다)
  · kind : lottery(추첨) | fast(선착순) | contest(공모)
  · res  : done(완료) | direct(직접 참여) | todo(확인 필요)   *빈 값이면 미확인
위에 없는 kind는 lottery로, 위에 없는 res는 빈 값으로 정규화하고,
res에 섞여 들어온 안내 문구는 note로 옮겨 보존한다(정보 손실 없이 집계만 고친다).

사용:
  python3 merge_events.py --json new.json          # 병합해서 저장
  python3 merge_events.py --json new.json --dry-run  # 무엇이 추가될지·어떻게 정규화되는지만 확인
  cat new.json | python3 merge_events.py           # 표준입력
  python3 merge_events.py --json new.json --file /path/events.json
"""
import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_FILE = HERE / "events.json"

REQUIRED = ("id", "title", "end", "url")
TEXT_FIELDS = (
    "id", "title", "org", "prize", "end", "found", "kind", "url",
    "why", "note", "quiz", "blocker", "notice_url", "handler",
)
BOOL_FIELDS = ("big",)

# 화면(stats.html)이 집계하는 표준 분류
KINDS = ("lottery", "fast", "contest")
KIND_ALIASES = {
    "lottery": "lottery", "추첨": "lottery", "추첨식": "lottery", "응모": "lottery",
    "이벤트": "lottery", "경품": "lottery",
    "fast": "fast", "선착순": "fast", "선착": "fast",
    "contest": "contest", "공모": "contest", "공모전": "contest",
    # 설문·조사는 추첨 응모 방식이므로 lottery로 모은다
    "설문": "lottery", "설문조사": "lottery", "설문 조사": "lottery",
    "조사": "lottery", "survey": "lottery", "quiz": "lottery", "퀴즈": "lottery",
}
RES_VALUES = ("done", "direct", "todo")
RES_ALIASES = {
    "done": "done", "완료": "done", "제출완료": "done", "제출 완료": "done",
    "direct": "direct", "직접": "direct", "직접참여": "direct", "직접 참여": "direct",
    "todo": "todo", "대기": "todo", "확인": "todo", "확인필요": "todo", "확인 필요": "todo",
}


def _text(value):
    return "" if value is None else str(value).strip()


def norm_kind(value):
    """kind를 lottery | fast | contest 중 하나로 정규화한다(모르면 lottery)."""
    raw = _text(value).lower()
    if not raw:
        return "lottery"
    if raw in KINDS:
        return raw
    return KIND_ALIASES.get(raw) or KIND_ALIASES.get(raw.replace(" ", "")) or "lottery"


def norm_res(value):
    """res를 done | direct | todo 중 하나로 정규화한다.

    돌려주는 값: (표준값, note로 옮길 잔여 문구)
    표준 값이 아닌 긴 안내 문구는 버리지 않고 두 번째 값으로 돌려준다.
    """
    raw = _text(value)
    if not raw:
        return "", ""
    key = raw.lower().replace(" ", "")
    if key in RES_ALIASES:
        return RES_ALIASES[key], ""
    if raw in RES_VALUES:
        return raw, ""
    # "2026-12-22 웹사이트 공지", "과학기술 분야 재직자 대상"처럼 안내 문구가 들어온 경우
    return "", raw


def _merge_note(note, extra):
    """잔여 문구를 note 뒤에 붙이되 같은 문구를 두 번 넣지 않는다."""
    note, extra = _text(note), _text(extra)
    if not extra or extra in note:
        return note
    return (note + " · " + extra).strip(" ·") if note else extra


def _int(value):
    if value in ("", None):
        return None
    m = re.search(r"\d+", str(value).replace(",", ""))
    return int(m.group(0)) if m else None


def normalize(item):
    """들어온 항목을 보드 스키마로 정리한다. 필수 키가 없으면 None."""
    if not isinstance(item, dict):
        return None
    out = {}
    for key in TEXT_FIELDS:
        out[key] = _text(item.get(key))
    if not all(out[k] for k in REQUIRED):
        return None

    out["kind"] = norm_kind(out["kind"])
    res, leftover = norm_res(item.get("res"))
    out["res"] = res
    out["note"] = _merge_note(out["note"], leftover)

    out["capacity"] = _int(item.get("capacity"))
    out["mins"] = _int(item.get("mins"))
    out["big"] = bool(item.get("big"))
    out["ownerfix"] = _text(item.get("ownerfix")) or "미확인"

    # 빈 선택 필드는 파일에 남기지 않는다(기존 events.json과 같은 모양 유지)
    for key in ("org", "prize", "found", "why", "note", "quiz", "blocker", "notice_url", "handler"):
        if not out.get(key):
            out.pop(key, None)
    if out.get("mins") is None:
        out.pop("mins", None)
    return out


def load(path=DEFAULT_FILE):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError("events.json 최상위가 배열이 아닙니다.")
    return data


def dumps(data):
    return json.dumps(data, ensure_ascii=False, indent=1) + "\n"


def merge(data, incoming):
    """id 기준 멱등 병합. 같은 입력을 반복해도 결과가 같다."""
    report = {"added": [], "skipped": [], "fixed": []}
    by_id = {item.get("id"): item for item in data}

    for raw in incoming:
        item = normalize(raw)
        if item is None:
            rid = _text(raw.get("id")) if isinstance(raw, dict) else ""
            report["skipped"].append({"id": rid, "reason": "필수 키(id/title/end/url) 누락"})
            continue
        if item["id"] in by_id:
            report["skipped"].append({"id": item["id"], "reason": "이미 있는 id"})
            continue
        data.append(item)
        by_id[item["id"]] = item
        report["added"].append(item["id"])

    # 기존 항목의 kind·res도 표준 값으로 맞춘다(과거 병합분의 잘못된 값 교정)
    for item in data:
        kind, res = item.get("kind"), item.get("res")
        new_kind = norm_kind(kind)
        new_res, leftover = norm_res(res)
        if new_kind != kind:
            report["fixed"].append({"id": item.get("id"), "field": "kind", "from": kind, "to": new_kind})
            item["kind"] = new_kind
        if new_res != res:
            report["fixed"].append({"id": item.get("id"), "field": "res", "from": res, "to": new_res})
            item["res"] = new_res
            if leftover:
                item["note"] = _merge_note(item.get("note"), leftover)

    # 파일 순서를 결정적으로 만든다 → 같은 입력이면 바이트까지 같은 결과
    data.sort(key=lambda e: (e.get("end") or "", e.get("id") or ""))
    report["total"] = len(data)
    return report


def save(data, path=DEFAULT_FILE):
    Path(path).write_text(dumps(data), encoding="utf-8")


def merge_file(incoming_path, board_path=DEFAULT_FILE, dry_run=False):
    data = load(board_path)
    before = len(data)
    incoming = json.loads(Path(incoming_path).read_text(encoding="utf-8"))
    if isinstance(incoming, dict):
        incoming = [incoming]
    report = merge(data, incoming)
    report["before"] = before
    report["changed"] = bool(report["added"] or report["fixed"])
    if report["changed"] and not dry_run:
        save(data, board_path)
    return report


def main(argv=None):
    ap = argparse.ArgumentParser(description="Cue 이벤트 JSON → events.json 멱등 병합")
    ap.add_argument("--json", help="병합할 JSON 파일 (없으면 표준입력)")
    ap.add_argument("--file", default=str(DEFAULT_FILE), help="대상 events.json 경로")
    ap.add_argument("--dry-run", action="store_true", help="저장하지 않고 결과만 출력")
    args = ap.parse_args(argv)

    if args.json:
        raw = Path(args.json).read_text(encoding="utf-8")
    else:
        raw = sys.stdin.read()
    incoming = json.loads(raw)
    if isinstance(incoming, dict):
        incoming = [incoming]

    data = load(args.file)
    before = len(data)
    report = merge(data, incoming)
    report["before"] = before
    report["changed"] = bool(report["added"] or report["fixed"])
    if report["changed"] and not args.dry_run:
        save(data, args.file)
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
