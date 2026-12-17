"""Group addon-message protocol: framing, chunking, channels, receive filtering."""
import pytest


def loaded(addon, **kw):
    a = addon(**kw)
    a.load_addon()
    return a


def sent(a):
    return [(t["prefix"], t["msg"], t["channel"]) for t in a.eval("__sent").values()]


def party(a):
    a.mock("IsInGroup", "function(c) return c ~= 2 end")


def recv(a, fn_body="function(s, p) __got[#__got + 1] = { s, p } end", typ="HELLO"):
    a.run("__got = {}")
    a.run("ns.Comm:On(%r, %s)" % (typ, fn_body))


def got(a):
    return [(r[1], r[2]) for r in a.eval("__got").values()]


def test_prefix_registered_on_load(addon):
    a = addon()
    assert list(a.eval("__prefixes").values()) == ["FullBuff"]


def test_send_single_message_party(addon):
    a = loaded(addon)
    party(a)
    assert a.eval("ns.Comm:Send('HELLO', '1')") is True
    assert sent(a) == [("FullBuff", "v1|HELLO|1", "PARTY")]


def test_channel_choice(addon):
    a = loaded(addon)
    cases = [
        ("function(c) return false end", "function(c) return c ~= 2 end", "PARTY"),
        ("function(c) return true end", "function(c) return c ~= 2 end", "RAID"),
        ("function(c) return false end", "function(c) return c == 2 end", "INSTANCE_CHAT"),
        ("function(c) return false end", "function(c) return true end", "INSTANCE_CHAT"),  # home + instance
        ("function(c) return true end", "function(c) return true end", "INSTANCE_CHAT"),  # instance raid
    ]
    for raid, group, _ in cases:
        a.mock("IsInRaid", raid)
        a.mock("IsInGroup", group)
        a.eval("ns.Comm:Send('HELLO', 'x')")
    assert [c for _, _, c in sent(a)] == [c for _, _, c in cases]


def test_no_group_sends_nothing(addon):
    a = loaded(addon)
    assert a.eval("ns.Comm:Send('HELLO', 'x')") is False
    assert sent(a) == []


def test_chunk_roundtrip_600_bytes(addon):
    a = loaded(addon)
    party(a)
    payload = "".join(chr(97 + i % 26) for i in range(600))
    a.run("ns.Comm:Send('SET', %r)" % payload)
    msgs = sent(a)
    assert len(msgs) >= 3
    for _, m, _ in msgs:
        assert len(m.encode()) <= 255
    assert msgs[0][1].startswith("v1|SET|1:1/%d|" % len(msgs))
    recv(a, typ="SET")
    for _, m, _ in msgs:
        a.fire_event("CHAT_MSG_ADDON", "FullBuff", m, "PARTY", "Bob")
    assert got(a) == [("Bob", payload)]
    assert a.errors() == []


def test_out_of_order_chunks(addon):
    a = loaded(addon)
    party(a)
    payload = "z" * 600
    a.run("ns.Comm:Send('SET', %r)" % payload)
    msgs = sent(a)
    recv(a, typ="SET")
    for _, m, _ in reversed(msgs):
        a.fire_event("CHAT_MSG_ADDON", "FullBuff", m, "PARTY", "Bob")
    assert got(a) == [("Bob", payload)]


def test_chunks_from_two_senders_do_not_mix(addon):
    a = loaded(addon)
    recv(a, typ="SET")
    a.fire_event("CHAT_MSG_ADDON", "FullBuff", "v1|SET|1:1/2|aa", "PARTY", "Bob")
    a.fire_event("CHAT_MSG_ADDON", "FullBuff", "v1|SET|1:1/2|xx", "PARTY", "Cid")
    a.fire_event("CHAT_MSG_ADDON", "FullBuff", "v1|SET|1:2/2|bb", "PARTY", "Bob")
    a.fire_event("CHAT_MSG_ADDON", "FullBuff", "v1|SET|1:2/2|yy", "PARTY", "Cid")
    assert got(a) == [("Bob", "aabb"), ("Cid", "xxyy")]


@pytest.mark.parametrize("text", [
    "v2|HELLO|1", "HELLO|1", "", "v1|", "v1||x", "v1|HELLO",
    "v1|SET|1:0/2|a", "v1|SET|1:3/2|a", "v1|SET|1:1/0|a", "v1|SET|1:1/1000|a",
])
def test_wrong_version_and_malformed_ignored(addon, text):
    a = loaded(addon)
    recv(a, typ="SET")
    recv(a, typ="HELLO")
    a.fire_event("CHAT_MSG_ADDON", "FullBuff", text, "PARTY", "Bob")
    assert got(a) == []
    assert a.errors() == []


def test_other_prefix_and_self_ignored(addon):
    a = loaded(addon)
    recv(a)
    a.fire_event("CHAT_MSG_ADDON", "Other", "v1|HELLO|1", "PARTY", "Bob")
    a.fire_event("CHAT_MSG_ADDON", "FullBuff", "v1|HELLO|1", "PARTY", "Tester")
    a.fire_event("CHAT_MSG_ADDON", "FullBuff", "v1|HELLO|1", "PARTY", "Tester-Realm")
    assert got(a) == []


def test_sender_realm_stripped(addon):
    a = loaded(addon)
    recv(a)
    a.fire_event("CHAT_MSG_ADDON", "FullBuff", "v1|HELLO|1", "PARTY", "Bob-Realm")
    assert got(a) == [("Bob", "1")]


def test_secret_values_dropped(addon):
    a = loaded(addon, mocks={"issecretvalue": "function(v) return v == 'SECRET' end"})
    a.load_addon()
    recv(a)
    a.fire_event("CHAT_MSG_ADDON", "FullBuff", "SECRET", "PARTY", "Bob")
    a.fire_event("CHAT_MSG_ADDON", "FullBuff", "v1|HELLO|1", "PARTY", "SECRET")
    assert got(a) == []
    assert a.errors() == []


def test_send_failure_records_last_error_without_raising(addon):
    a = loaded(addon)
    party(a)
    a.mock("C_ChatInfo.SendAddonMessage", "function() error('boom') end")
    assert a.eval("ns.Comm:Send('HELLO', 'x')") is False
    assert "boom" in a.eval("ns.Comm.lastError")
    assert a.errors() == []


def test_throttled_result_records_last_error(addon):
    a = loaded(addon)
    party(a)
    a.mock("C_ChatInfo.SendAddonMessage", "function() return 3 end")
    assert a.eval("ns.Comm:Send('HELLO', 'x')") is False
    assert a.eval("ns.Comm.lastError") is not None


def test_handler_error_isolated(addon):
    a = loaded(addon)
    recv(a)
    a.run("ns.Comm:On('HELLO', function() error('bad') end)")
    a.fire_event("CHAT_MSG_ADDON", "FullBuff", "v1|HELLO|1", "PARTY", "Bob")
    assert got(a) == [("Bob", "1")]
    assert len(a.errors()) == 1


SET = ("{class='WARRIOR', spec='Arms', level=60, name='Fury; |one, two',"
       " rows={{id=1234, status='A', bag=2}, {id=5, status='M', bag=0}, {id=77, status='U', bag=10}},"
       " burst={{id=99, bag=3}, {id=100, bag=1}}}")


def test_set_encode_decode_roundtrip(addon):
    a = loaded(addon)
    a.run("local s = ns.Comm.Encode(%s); __enc = s; __dec = ns.Comm.Decode(s)" % SET)
    enc = a.eval("__enc")
    assert "|" not in enc
    assert enc.count(";") == 2  # header;rows;burst (name escaped)
    assert a.eval("__dec.class") == "WARRIOR"
    assert a.eval("__dec.spec") == "Arms"
    assert a.eval("__dec.level") == 60
    assert a.eval("__dec.name") == "Fury; |one, two"
    assert a.eval("#__dec.rows") == 3
    assert a.eval("__dec.rows[1].id") == 1234 and a.eval("__dec.rows[1].status") == "A"
    assert a.eval("__dec.rows[3].bag") == 10 and a.eval("__dec.rows[3].status") == "U"
    assert a.eval("#__dec.burst") == 2 and a.eval("__dec.burst[2].id") == 100


def test_set_encode_empty_lists(addon):
    a = loaded(addon)
    a.run("__dec = ns.Comm.Decode(ns.Comm.Encode({class='MAGE', spec='Fire', level=1, name='', rows={}, burst={}}))")
    assert a.eval("#__dec.rows") == 0 and a.eval("#__dec.burst") == 0
    assert a.eval("__dec.name") == ""


@pytest.mark.parametrize("bad", [
    "", "WARRIOR,Arms,60,x", "WARRIOR,Arms,xx,n;;", "WARRIOR,Arms,60,n;1:Q:2;",
    "WARRIOR,Arms,60,n;abc:A:2;", "WARRIOR,Arms,60,n;1:A;", "WARRIOR,Arms,60,n;;1",
])
def test_set_decode_malformed_returns_nil(addon, bad):
    a = loaded(addon)
    assert a.eval("ns.Comm.Decode(%r)" % bad) is None


def test_large_set_survives_chunking(addon):
    a = loaded(addon)
    party(a)
    a.run("local rows = {} for i = 1, 80 do rows[i] = {id = 10000 + i, status = 'A', bag = i} end "
          "__big = {class='PRIEST', spec='Holy', level=60, name='Big', rows=rows, burst={}}; "
          "ns.Comm:Send('SET', ns.Comm.Encode(__big))")
    assert len(sent(a)) >= 2
    recv(a, typ="SET")
    for _, m, _ in sent(a):
        a.fire_event("CHAT_MSG_ADDON", "FullBuff", m, "PARTY", "Bob")
    a.run("__dec = ns.Comm.Decode(__got[1][2])")
    assert a.eval("#__dec.rows") == 80
    assert a.eval("__dec.rows[80].id") == 10080


def test_dropped_chunk_then_new_send_same_total(addon):
    a = loaded(addon)
    recv(a, typ="SET")
    fire = lambda m: a.fire_event("CHAT_MSG_ADDON", "FullBuff", m, "PARTY", "Bob")
    fire("v1|SET|1:1/2|OLD1")          # send A, chunk 2 lost
    fire("v1|SET|2:1/2|new1")          # send B
    fire("v1|SET|2:2/2|new2")
    assert got(a) == [("Bob", "new1new2")]


def test_stale_partial_expires(addon):
    a = loaded(addon)
    recv(a, typ="SET")
    fire = lambda m: a.fire_event("CHAT_MSG_ADDON", "FullBuff", m, "PARTY", "Bob")
    fire("v1|SET|1:1/2|aa")
    a.advance(31)
    fire("v1|SET|1:2/2|bb")            # same id, but the first part expired
    assert got(a) == []
    assert a.eval("(function() local n = 0 for _ in pairs(ns.Comm.partials) do n = n + 1 end return n end)()") == 1


def test_single_payload_may_contain_pipe(addon):
    a = loaded(addon)
    recv(a)
    a.fire_event("CHAT_MSG_ADDON", "FullBuff", "v1|HELLO|a|b|c", "PARTY", "Bob")
    assert got(a) == [("Bob", "a|b|c")]


def test_chunk_like_payload_is_sent_chunked_and_roundtrips(addon):
    a = loaded(addon)
    party(a)
    a.run("ns.Comm:Send('HELLO', '1:1/1|tricky')")
    assert sent(a)[0][1].startswith("v1|HELLO|1:1/1|1:1/1|tricky")
    recv(a)
    for _, m, _ in sent(a):
        a.fire_event("CHAT_MSG_ADDON", "FullBuff", m, "PARTY", "Bob")
    assert got(a) == [("Bob", "1:1/1|tricky")]


def test_message_ids_increment(addon):
    a = loaded(addon)
    party(a)
    a.run("ns.Comm:Send('SET', ('x'):rep(300)); ns.Comm:Send('SET', ('y'):rep(300))")
    heads = [m.split("|")[2] for _, m, _ in sent(a)]
    assert heads[0].startswith("1:") and heads[-1].startswith("2:")


def test_only_group_channels_accepted(addon):
    a = loaded(addon)
    recv(a)
    for ch in ("WHISPER", "GUILD", "SAY", None):
        a.fire_event("CHAT_MSG_ADDON", "FullBuff", "v1|HELLO|1", ch, "Bob")
    assert got(a) == []
    for ch in ("PARTY", "RAID", "INSTANCE_CHAT"):
        a.fire_event("CHAT_MSG_ADDON", "FullBuff", "v1|HELLO|1", ch, "Bob")
    assert len(got(a)) == 3


def test_no_partials_for_unregistered_types(addon):
    a = loaded(addon)
    a.fire_event("CHAT_MSG_ADDON", "FullBuff", "v1|NOPE|1:1/2|aa", "PARTY", "Bob")
    assert a.eval("next(ns.Comm.partials)") is None


def test_partials_capped_per_sender(addon):
    a = loaded(addon)
    recv(a, typ="SET")
    for i in range(1, 21):
        a.fire_event("CHAT_MSG_ADDON", "FullBuff", "v1|SET|%d:1/2|aa" % i, "PARTY", "Bob")
        a.advance(0.1)
    n = a.eval("(function() local n = 0 for _ in pairs(ns.Comm.partials) do n = n + 1 end return n end)()")
    assert n == 8


def test_normalize(addon):
    a = loaded(addon)
    assert a.eval("ns.Comm.Normalize('Bob-Realm')") == "Bob"
    assert a.eval("ns.Comm.Normalize('Bob')") == "Bob"


def test_send_validates_arguments(addon):
    a = loaded(addon)
    party(a)
    assert a.eval("ns.Comm:Send('A|B', 'x')") is False
    assert a.eval("ns.Comm.lastError") is not None
    a.run("ns.Comm.lastError = nil")
    assert a.eval("ns.Comm:Send('HELLO', nil)") is False
    assert a.eval("ns.Comm:Send('HELLO', 5)") is False
    assert a.eval("ns.Comm.lastError") is not None
    assert sent(a) == []


def test_prefix_registration_failure_recorded(addon):
    a = addon(mocks={"C_ChatInfo.RegisterAddonMessagePrefix": "function() error('nope') end"})
    assert "nope" in a.eval("ns.Comm.lastError")
