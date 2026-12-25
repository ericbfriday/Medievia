import pytest

from medievia_admin import net
from conftest import FakeGame


@pytest.mark.parametrize("host", ["127.0.0.1", "127.8.9.10", "::1", "::ffff:127.0.0.1", " 127.0.0.1 "])
def test_loopback_accepted(host):
    assert net.validate_target(host, 4000)[1] == 4000


@pytest.mark.parametrize("host", ["localhost", "medievia.com", "10.0.0.1", "0.0.0.0", "::", "192.168.1.5",
                                  "::ffff:8.8.8.8", "2001:db8::1", "127.0.0.1:4000", "", "http://127.0.0.1"])
def test_remote_or_name_refused(host):
    with pytest.raises(net.NetError):
        net.validate_target(host, 4000)


def test_port_allowlist_and_range():
    with pytest.raises(net.NetError):
        net.validate_target("127.0.0.1", 22, {4000})
    with pytest.raises(net.NetError):
        net.validate_target("127.0.0.1", 70000)


def test_strip_telnet_and_ansi():
    raw = b"\xff\xfb\x01hi\xff\xff\xff\xfa\x18\x01\xff\xf0 \x1b[1;31mred\x1b[0m"
    assert net.strip_telnet(raw) == b"hi\xff red"


async def test_bot_login_send_redact_and_close():
    async with FakeGame("sekrit99") as g:
        mgr = net.SessionManager({g.port})
        s, text = await mgr.open("127.0.0.1", g.port, "Tester", "sekrit99")
        assert "known on Medievia" in text and "Welcome back, Tester" in text
        assert "sekrit99" not in text and "[REDACTED]" in text
        await s.send("look")
        out = await s.read(1.0, until="> ")
        assert "You said: look" in out
        assert b"sekrit99" not in bytes(s.transcript)
        assert g.received[:3] == ["Tester", "sekrit99", "look"]
        with pytest.raises(net.NetError):
            await s.send("look\nquit")
        with pytest.raises(net.NetError):
            await s.send("x" * 300)
        await mgr.close(s.id)
        assert mgr.sessions == {}


async def test_session_limit_and_disallowed_port():
    async with FakeGame("pw1234") as g:
        mgr = net.SessionManager({g.port}, max_sessions=1)
        await mgr.open("127.0.0.1", g.port)
        with pytest.raises(net.NetError):
            await mgr.open("127.0.0.1", g.port)
        with pytest.raises(net.NetError):
            await net.SessionManager({4000}).open("127.0.0.1", g.port)
        await mgr.close_all()


async def test_port_open():
    async with FakeGame("x") as g:
        assert await net.port_open("127.0.0.1", g.port)
    assert not await net.port_open("127.0.0.1", g.port)


def test_transcript_bounded():
    s = net.BotSession("id", None, None, "127.0.0.1", 1, ["pw"])
    s._log(b"a" * (net.MAX_TRANSCRIPT + 500))
    assert len(s.transcript) == net.MAX_TRANSCRIPT


async def test_stream_redaction_and_split_telnet():
    import asyncio
    reader = asyncio.StreamReader()
    s = net.BotSession('id', reader, None, '127.0.0.1', 1, ['secret'])
    reader.feed_data(b'hello sec\xff')
    assert await s.read(0.01) == 'hello '
    reader.feed_data(b'\xfb\x01ret!')
    assert await s.read(0.01) == '[REDACTED]!'
    assert b'secret' not in s.transcript


async def test_read_cap_does_not_discard_bytes():
    import asyncio
    reader = asyncio.StreamReader()
    s = net.BotSession('id', reader, None, '127.0.0.1', 1, [])
    reader.feed_data(b'abcdefgh')
    assert await s.read(0.1, max_bytes=3) == 'abc'
    assert await s.read(0.1, max_bytes=5) == 'defgh'


async def test_failed_login_cleans_up():
    async with FakeGame('pw1234') as g:
        mgr = net.SessionManager({g.port})
        with pytest.raises(net.NetError):
            await mgr.open('127.0.0.1', g.port, 'bad\nname', 'pw1234')
        assert not mgr.sessions


async def test_closed_sessions_are_evicted():
    async with FakeGame('pw1234') as g:
        mgr = net.SessionManager({g.port}, max_sessions=1)
        s, _ = await mgr.open('127.0.0.1', g.port)
        s.closed = True
        await mgr.open('127.0.0.1', g.port)
        assert len(mgr.sessions) == 1 and s.id not in mgr.sessions
        await mgr.close_all()
