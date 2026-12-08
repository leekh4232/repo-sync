"""자동화 설정(자동 새로 고침, 예약 동기화)과 실행할 때가 됐는지 판단하는 규칙."""
from __future__ import annotations

from dataclasses import asdict, dataclass, fields
from datetime import datetime, timedelta

from . import settings

SYNC_MODES = {"off": "끔", "interval": "일정 간격마다", "daily": "매일 정한 시각에"}


@dataclass
class Automation:
    refresh_on_focus: bool = True  # 창이 다시 앞으로 올 때 로컬 상태를 다시 읽는다
    remote_minutes: int = 10  # 이 간격마다 원격(fetch)을 확인한다. 0 이면 끔
    sync_mode: str = "off"  # 예약 동기화는 커밋·push 를 스스로 하므로 직접 켜야만 동작한다
    sync_minutes: int = 60
    sync_time: str = "09:00"


def load() -> Automation:
    saved = settings.load().get("automation")
    if not isinstance(saved, dict):
        return Automation()
    known = {f.name: f.type for f in fields(Automation)}
    try:
        a = Automation(**{k: v for k, v in saved.items() if k in known})
        datetime.strptime(a.sync_time, "%H:%M")
        if a.sync_mode not in SYNC_MODES or int(a.remote_minutes) < 0 or int(a.sync_minutes) < 1:
            raise ValueError
    except (TypeError, ValueError):
        return Automation()  # 손으로 고쳐 망가진 설정은 기본값으로
    return a


def save(a: Automation) -> None:
    data = settings.load()
    data["automation"] = asdict(a)
    settings.save(data)


def remote_due(a: Automation, last: datetime, now: datetime) -> bool:
    return a.remote_minutes > 0 and now - last >= timedelta(minutes=a.remote_minutes)


def sync_due(a: Automation, prev: datetime, now: datetime) -> bool:
    """예약 동기화를 할 때가 됐는지. prev 는 마지막으로 확인(또는 실행)한 시각.

    매일 정한 시각 방식은 프로그램이 켜져 있는 동안 그 시각을 지날 때만 실행한다.
    늦게 켰다고 지나간 예약을 몰아서 하지 않는다.
    """
    if a.sync_mode == "interval":
        return now - prev >= timedelta(minutes=a.sync_minutes)
    if a.sync_mode == "daily":
        at = datetime.strptime(a.sync_time, "%H:%M").time()
        due = datetime.combine(now.date(), at)
        return prev < due <= now
    return False
