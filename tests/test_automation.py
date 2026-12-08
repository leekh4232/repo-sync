from datetime import datetime

from conftest import g, remote_change, write

from repo_sync.core import git as G
from repo_sync.core import journal, schedule, settings
from repo_sync.core import sync as S


def test_journal_records_actions_newest_first(world):
    assert journal.load() == []
    write(world.mine, "n.txt", "n\n")
    S.run_action(world.mine, "commit", "기록 테스트")
    S.run_action(world.mine, "push", "")
    journal.record("Pull", S.SyncResult(world.mine, S.Outcome.FAILED, "fetch 실패: 연결 끊김"), auto=True)
    entries = journal.load()
    assert [(e.action, e.outcome, e.auto) for e in entries] == [
        ("Pull", "실패", True), ("Push 만", "성공", False), ("커밋만", "성공", False)]
    assert entries[0].repo == str(world.mine) and entries[0].detail == "fetch 실패: 연결 끊김"
    with (settings.config_dir() / "journal.jsonl").open("a", encoding="utf-8") as f:
        f.write("깨진 줄\n")
    assert len(journal.load()) == 3
    journal.clear()
    assert journal.load() == []


def test_automation_settings_roundtrip_and_bad_values():
    assert schedule.load() == schedule.Automation()
    assert schedule.Automation().sync_mode == "off"  # 예약 동기화는 직접 켜야 한다
    a = schedule.Automation(False, 0, "daily", 30, "18:30")
    schedule.save(a)
    assert schedule.load() == a and settings.load()["automation"]["sync_time"] == "18:30"
    for bad in ({"sync_mode": "weekly"}, {"sync_time": "25:99"}, {"sync_minutes": 0}, "nonsense"):
        settings.save({"automation": bad})
        assert schedule.load() == schedule.Automation()


def test_schedule_rules():
    t = lambda h, m=0: datetime(2026, 12, 8, h, m)
    off = schedule.Automation()
    assert not schedule.sync_due(off, t(8), t(23))
    assert schedule.remote_due(off, t(9), t(9, 10)) and not schedule.remote_due(off, t(9), t(9, 9))
    assert not schedule.remote_due(schedule.Automation(remote_minutes=0), t(1), t(23))
    every = schedule.Automation(sync_mode="interval", sync_minutes=60)
    assert schedule.sync_due(every, t(9), t(10)) and not schedule.sync_due(every, t(9), t(9, 59))
    daily = schedule.Automation(sync_mode="daily", sync_time="09:00")
    assert schedule.sync_due(daily, t(8, 59), t(9))  # 그 시각을 지나는 순간
    assert not schedule.sync_due(daily, t(9), t(9, 1))  # 한 번만
    assert not schedule.sync_due(daily, t(10), t(23))  # 늦게 켰다고 몰아서 하지 않는다


def test_sync_all_syncs_every_repo_and_marks_auto(world):
    remote_change(world, "r.txt", "r\n")
    write(world.mine, "local.txt", "l\n")
    results = S.sync_all(world.home)
    assert [r.outcome for r in results] == [S.Outcome.SUCCESS] and (world.mine / "r.txt").exists()
    assert g(world.remote, "log", "-1", "--format=%s", "main").startswith("auto commit")
    assert [(e.action, e.auto) for e in journal.load()] == [("동기화 (pull → 커밋 → push)", True)]


def test_gitignore_choices_and_add(world):
    assert G.ignore_choices("build/out.log") == [
        ("이 파일 무시 (build/out.log)", "/build/out.log"),
        ("이 확장자 모두 무시 (*.log)", "*.log"),
        ("이 폴더 무시 (build/)", "/build/")]
    assert G.ignore_choices(".env") == [("이 파일 무시 (.env)", "/.env")]
    write(world.mine, "build/out.log", "x\n")
    write(world.mine, ".gitignore", "node_modules")  # 줄바꿈 없이 끝나는 기존 파일
    G.add_ignore(world.mine, "/build/")
    G.add_ignore(world.mine, "/build/")  # 두 번 적지 않는다
    assert (world.mine / ".gitignore").read_text() == "node_modules\n/build/\n"
    assert [c.path for c in G.get_status(world.mine).unstaged] == [".gitignore"]
