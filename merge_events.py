#!/usr/bin/env python3
"""Cue가 보낸 경품·설문 JSON을 이벤트 보드(events.json)에 멱등 병합한다.

이 보드는 데이터를 event-board.html 안에 두지 않는다.
  · event-board.html = 껍데기(레이아웃·스크립트)만
  · events.json      = 이벤트 20건 배열 (유일한 데이터 출처)
그래서 병합은 "HTML에 카드를 덧붙이는 일"이 아니라 "JSON을 갱신하는 일"이고,
같은 입력을 몇 번 넣어도 결과가 같다(멱등). 화면은 JSON을 다시 읽어 그린다.

사용:
  python3 merge_events.py --json new.json          # 병합해서 저장
  python3 merge_events.py --json new.json --dry-run  # 무엇이 추가될지만 확인
  cat new.json | python3 merge_events.py           # 표준입력
  python3 merge_events.py --json new.json --file /path/events.json
"""
import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_FILE = HERE / "events.json"

REQUIRED = ("id", "title", "end", "url")
TEXT_FIELDS = ("id", "title", "org", "prize", "end", "found", "kind", "url", "why", "note", "quiz")
BOOL_FIELDS = ("big",)


def _text(value):
    return "" if value is None else str(value).strip()


def normalize(item):
    """들어온 항목을 보드 스키마로 정리한다. 필수 키가 없으면 None."""
    if not isinstance(item, dict):
        return None
    out = {}
    for key in TEXT_FIELDS:
        out[key] = _text(item.get(key))
    if not all(out[k] for k in REQUIRED):
        return None
    capacity = item.get("capacity")
    if capacity in ("", None):
        out["capacity"] = None
    else:
        try:
            out["capacity"] = int(str(capacity).replace(",", "").replace("명", "").strip())
        except ValueError:
            out["capacity"] = None
    out["big"] = bool(item.get("big"))
    out["ownerfix"] = _text(item.get("ownerfix")) or "미확인"
    out["res"] = _text(item.get("res"))
    out["kind"] = out["kind"] or "lottery"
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
    report = {"added": [], "updated": [], "skipped": []}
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
    report["changed"] = len(report["added"]) > 0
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
    report["changed"] = len(report["added"]) > 0
    if report["changed"] and not args.dry_run:
        save(data, args.file)
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
