"""GroupSets engine: roster, HELLO/SET/REQ handling, debounced push, rows from ids."""
import re

SETUP = """
ns.Buffs = {[1]={name='One', items={100}, fx={STR=5}, excl='s1', ranks={{spell=11}}},
  [2]={name='Two', items={}, excl='s2'}, [5]={name='Five', items={200}, excl='s1'}}
ns.Slots = {s1={name={en='S1',uk='S1'}, order=1}, s2={name={en='S2',uk='S2'}, order=2}}
ns.Bags.CountBuff = function(_, b) return b.items[1] == 100 and 7 or 0 end
ns.ViewModel.FormatFx = function(fx) return fx and 'fx' or '' end
ns.ViewModel.IconFor = function(sp) return 'icon' .. tostring(sp) end
"""


def loaded(addon):
    a = addon()
    a.load_addon()
    a.run(SETUP)
    a.run("ns.GroupSets.Rand = function() return 0 end")  # no jitter
    return a


def group(a, names, raid=False):
    """Make `names` the other members of the group (party1.., raid1..)."""
    a.run("__grp = %s" % ("{" + ",".join("'%s'" % n for n in names) + "}"))
    a.mock("IsInGroup", "function(c) return #__grp > 0 and c ~= 2 end")
    a.mock("IsInRaid", "function() return %s end" % ("true" if raid else "false"))
    a.mock("GetNumGroupMembers", "function() return #__grp + 1 end")
    a.mock("UnitName", """function(u)
      if u == 'player' then return 'Tester' end
      local p, i = u:match('^(%a+)(%d+)$')
      i = tonumber(i)
      if p == 'party' and i and __grp[i] then return __grp[i] end
      if p == 'raid' and i then
        if i == 1 then return 'Tester' end
        return __grp[i - 1]
      end
    end""")
    a.fire_event("GROUP_ROSTER_UPDATE")


def msg(a, typ, sender, payload, ch="PARTY"):
    a.fire_event("CHAT_MSG_ADDON", "FullBuff", "v1|%s|%s" % (typ, payload), ch, sender)


def sent(a):
    return [t["msg"] for t in a.eval("__sent").values()]


def sets_sent(a):
    """SET transmissions (a chunked one counts once: its first part)."""
    return [m for m in sent(a) if "|SET|" in m and not re.match(r"v1\|SET\|\d+:(?!1/)\d+/", m)]


def set_payload(a, rows="1:A:3,2:M:0,999:A:1", burst="5:2"):
    return "WARRIOR,2,60,Raid;%s;%s" % (rows, burst)


def test_hello_registers_member(addon):
    a = loaded(addon)
    group(a, ["Bob"])
    msg(a, "HELLO", "Bob-Realm", "1.1.0")
    m = list(a.eval("ns.GroupSets:Members()").values())
    assert len(m) == 1 and m[0]["name"] == "Bob" and m[0]["version"] == "1.1.0"
    assert m[0]["hasData"] is False
    assert a.errors() == []


def test_non_group_sender_ignored(addon):
    a = loaded(addon)
    group(a, ["Bob"])
    msg(a, "HELLO", "Mallory", "1.1.0")
    msg(a, "SET", "Mallory", set_payload(a))
    assert len(a.eval("ns.GroupSets:Members()")) == 0
    assert a.eval("ns.GroupSets:Get('Mallory')") is None


def test_set_builds_rows(addon):
    a = loaded(addon)
    group(a, ["Bob"])
    msg(a, "SET", "Bob", set_payload(a))
    g = a.eval("ns.GroupSets:Get('Bob')")
    assert g["class"] == "WARRIOR" and g["spec"] == 2 and g["level"] == 60
    assert g["setName"] == "Raid"
    rows = {r["buffId"]: r for r in g["rows"].values()}
    assert rows[1]["status"] == "ACTIVE" and rows[1]["bagCount"] == 3
    assert rows[1]["name"] == "One" and rows[1]["icon"] == "icon11" and rows[1]["valueText"] == "fx"
    assert rows[1]["slot"] == "s1" and rows[1]["slotName"] == "S1"
    assert rows[2]["status"] == "MISSING"
    assert rows[999]["status"] == "UNAVAILABLE" and rows[999]["name"] == "#999"
    assert g["missingCount"] == 1  # row 2; burst 5 has bags
    b = list(g["burst"].values())
    assert len(b) == 1 and b[0]["buffId"] == 5 and b[0]["bagCount"] == 2 and b[0]["name"] == "Five"
    assert a.eval("ns.GroupSets:Members()")[1]["hasData"] is True
    assert a.errors() == []


def test_malformed_set_ignored(addon):
    a = loaded(addon)
    group(a, ["Bob"])
    msg(a, "SET", "Bob", "garbage")
    assert a.eval("ns.GroupSets:Get('Bob')") is None
    assert a.errors() == []


def test_req_answered_only_by_named_player(addon):
    a = loaded(addon)
    group(a, ["Bob"])
    msg(a, "HELLO", "Bob", "1.1.0")
    a.advance(30)
    a.run("__sent = {}")
    msg(a, "REQ", "Bob", "Someone")
    a.advance(20)
    assert sets_sent(a) == []
    msg(a, "REQ", "Bob", "Tester")
    assert len(sets_sent(a)) == 1  # immediate


def test_req_respects_rate_cap(addon):
    a = loaded(addon)
    group(a, ["Bob"])
    msg(a, "HELLO", "Bob", "1.1.0")
    a.advance(30)
    a.run("__sent = {}")
    msg(a, "REQ", "Bob", "Tester")
    msg(a, "REQ", "Bob", "Tester")  # within 10 s: pending, not a second send
    assert len(sets_sent(a)) == 1
    a.advance(11)
    assert len(sets_sent(a)) == 2


def test_request_broadcasts_target(addon):
    a = loaded(addon)
    group(a, ["Bob"])
    a.run("__sent = {}")
    a.run("ns.GroupSets:Request('Bob')")
    assert sent(a) == ["v1|REQ|Bob"]


def hellos(a):
    return [m for m in sent(a) if "|HELLO|" in m]


def test_hello_debounced_and_only_on_roster_change(addon):
    a = loaded(addon)
    a.mock("GetAddOnMetadata", "function(n, k) return n == 'FullBuff' and k == 'Version' and '9.9.9' or nil end")
    group(a, ["Bob"])
    a.run("__sent = {}")
    a.fire_event("GROUP_ROSTER_UPDATE")  # same members
    assert sent(a) == []
    group(a, ["Bob", "Cy"])
    group(a, ["Bob", "Cy", "Di"])
    assert sent(a) == []
    a.advance(2.1)
    assert hellos(a) == ["v1|HELLO|9.9.9"]
    a.run("__sent = {}")
    a.fire_event("GROUP_ROSTER_UPDATE")
    a.fire_event("PLAYER_ENTERING_WORLD")
    a.advance(10)
    assert sent(a) == []


def test_hello_jitter(addon):
    a = loaded(addon)
    a.run("ns.GroupSets.Rand = function(max) return max end")
    group(a, ["Bob"])
    a.run("__sent = {}")
    a.advance(2.5)
    assert sent(a) == []
    a.advance(3)
    assert len(hellos(a)) == 1


def test_no_hello_when_solo(addon):
    a = loaded(addon)
    a.run("__sent = {}")
    a.fire_event("GROUP_ROSTER_UPDATE")
    a.advance(5)
    assert sent(a) == []


def test_hello_reply_only_if_none_sent_recently(addon):
    a = loaded(addon)
    group(a, ["Bob", "Cy"])
    a.advance(5)  # our own roster HELLO went out
    a.run("__sent = {}")
    msg(a, "HELLO", "Bob", "1.1.0")  # unknown member, but we announced < 30 s ago
    a.advance(5)
    assert hellos(a) == []
    a.advance(40)
    msg(a, "HELLO", "Cy", "1.1.0")  # unknown, last HELLO > 30 s ago
    a.advance(5)
    assert len(hellos(a)) == 1
    assert sets_sent(a) == []  # a HELLO never makes us push a SET


def test_push_debounce_and_rate_limit_for_watcher(addon):
    a = loaded(addon)
    group(a, ["Bob"])
    msg(a, "REQ", "Bob", "Tester")  # Bob watches us; answered at once
    a.advance(30)
    a.run("__sent = {}")
    a.run("ns.Events:Fire('FULLBUFF_BAGS'); ns.Events:Fire('FULLBUFF_BAGS')")
    a.advance(4.9)
    assert sets_sent(a) == []
    a.advance(0.2)
    assert len(sets_sent(a)) == 1
    a.run("ns.Events:Fire('FULLBUFF_STATE')")
    a.advance(5.1)  # debounce passed but only 5 s since last send
    assert len(sets_sent(a)) == 1
    a.advance(5)
    assert len(sets_sent(a)) == 2
    a.advance(60)
    assert len(sets_sent(a)) == 2
    assert a.errors() == []


def test_push_jitter(addon):
    a = loaded(addon)
    group(a, ["Bob"])
    msg(a, "REQ", "Bob", "Tester")
    a.advance(30)
    a.run("__sent = {}; ns.GroupSets.Rand = function(max) return max end")
    a.run("ns.Events:Fire('FULLBUFF_SET')")
    a.advance(6)
    assert sets_sent(a) == []
    a.advance(1.5)
    assert len(sets_sent(a)) == 1


def test_no_push_without_watcher_or_after_ttl(addon):
    a = loaded(addon)
    group(a, ["Bob"])
    msg(a, "HELLO", "Bob", "1.1.0")  # known user, but never asked for our set
    a.run("__sent = {}")
    a.run("ns.Events:Fire('FULLBUFF_SET')")
    a.advance(30)
    assert sets_sent(a) == []
    msg(a, "REQ", "Bob", "Tester")
    a.advance(301)  # watcher expired
    a.run("__sent = {}")
    a.run("ns.Events:Fire('FULLBUFF_SET')")
    a.advance(30)
    assert sets_sent(a) == []
    msg(a, "REQ", "Bob", "Someone")  # for somebody else: not a watcher of ours
    a.run("ns.Events:Fire('FULLBUFF_SET')")
    a.advance(30)
    assert sets_sent(a) == []


def test_no_push_when_solo(addon):
    a = loaded(addon)
    group(a, ["Bob"])
    msg(a, "REQ", "Bob", "Tester")
    group(a, [])
    a.run("__sent = {}")
    a.run("ns.Events:Fire('FULLBUFF_SET')")
    a.advance(30)
    assert sent(a) == []


def test_req_from_unknown_registers_member(addon):
    a = loaded(addon)
    group(a, ["Bob"])
    a.run("__n = 0; ns.Events:On('FULLBUFF_GROUP', function() __n = __n + 1 end)")
    msg(a, "REQ", "Bob", "Someone")
    assert [m["name"] for m in a.eval("ns.GroupSets:Members()").values()] == ["Bob"]
    assert a.eval("__n") == 1


def test_big_raid_join_traffic_is_small(addon):
    a = loaded(addon)
    names = ["P%02d" % i for i in range(1, 40)]
    group(a, names, raid=True)
    a.advance(5)
    a.run("__sent = {}")
    group(a, names + ["Newbie"], raid=True)  # one join
    for n in names + ["Newbie"]:
        msg(a, "HELLO", n, "1.1.0", "RAID")
    a.advance(60)
    assert len(hellos(a)) <= 2
    assert sets_sent(a) == []


def test_set_data_has_unavailable_count_and_sanitized(addon):
    a = loaded(addon)
    group(a, ["Bob"])
    a.run("ns.GroupSets.__t = 1")
    msg(a, "SET", "Bob", "WARRIOR,2,60,%7Cc11223344Evil%7Cr%7CHitem:1%7H[x]%7Ch;1:U:0,999:A:1;")
    g = a.eval("ns.GroupSets:Get('Bob')")
    assert "|" not in g["setName"] and g["setName"].startswith("Evil")
    assert g["unavailableCount"] == 2 or g["unavailableCount"] == 1
    msg(a, "SET", "Bob", "NOTACLASS,2,60,Raid;;")
    g = a.eval("ns.GroupSets:Get('Bob')")
    assert g["class"] is None and g["setName"] == "Raid"


def test_rows_and_burst_capped(addon):
    a = loaded(addon)
    group(a, ["Bob"])
    rows = ",".join("%d:M:0" % i for i in range(1, 101))
    burst = ",".join("%d:0" % i for i in range(1, 51))
    msg(a, "SET", "Bob", "WARRIOR,1,60,Big;%s;%s" % (rows, burst))
    g = a.eval("ns.GroupSets:Get('Bob')")
    assert len(g["rows"]) == 64 and len(g["burst"]) == 32


def test_request_rate_limited_per_target(addon):
    a = loaded(addon)
    group(a, ["Bob", "Cy"])
    a.advance(5)
    a.run("__sent = {}")
    a.run("ns.GroupSets:Request('Bob'); ns.GroupSets:Request('Bob'); ns.GroupSets:Request('Cy')")
    assert sent(a) == ["v1|REQ|Bob", "v1|REQ|Cy"]
    a.advance(10.1)
    a.run("ns.GroupSets:Request('Bob')")
    assert sent(a)[-1] == "v1|REQ|Bob" and len(sent(a)) == 3


def test_watch_rerequests_until_unwatch(addon):
    a = loaded(addon)
    group(a, ["Bob"])
    a.advance(5)
    a.run("__sent = {}")
    a.run("ns.GroupSets:Watch('Bob')")
    assert sent(a) == ["v1|REQ|Bob"]
    a.advance(60.1)
    assert len(sent(a)) == 2
    a.advance(60)
    assert len(sent(a)) == 3
    a.run("ns.GroupSets:Unwatch()")
    a.advance(300)
    assert len(sent(a)) == 3
    # switching target cancels the old timer
    a.run("ns.GroupSets:Watch('Bob'); ns.GroupSets:Watch('Cy')")
    a.run("__sent = {}")
    a.advance(61)
    assert sent(a) == ["v1|REQ|Cy"]
    assert a.errors() == []


def test_departed_member_pruned_and_event_fired(addon):
    a = loaded(addon)
    group(a, ["Bob", "Cy"])
    a.run("__n = 0; ns.Events:On('FULLBUFF_GROUP', function() __n = __n + 1 end)")
    msg(a, "SET", "Bob", set_payload(a))
    msg(a, "HELLO", "Cy", "1.1.0")
    assert a.eval("__n") >= 2
    a.run("__n = 0")
    group(a, ["Cy"])
    assert [m["name"] for m in a.eval("ns.GroupSets:Members()").values()] == ["Cy"]
    assert a.eval("ns.GroupSets:Get('Bob')") is None
    assert a.eval("__n") == 1
    group(a, [])
    a.fire_event("GROUP_ROSTER_UPDATE")
    assert len(a.eval("ns.GroupSets:Members()")) == 0


def test_raid_roster(addon):
    a = loaded(addon)
    group(a, ["Bob", "Cy"], raid=True)
    msg(a, "HELLO", "Cy-Realm", "1.1.0", "RAID")
    assert [m["name"] for m in a.eval("ns.GroupSets:Members()").values()] == ["Cy"]


def test_members_sorted_by_name(addon):
    a = loaded(addon)
    group(a, ["Zed", "Amy"])
    msg(a, "HELLO", "Zed", "1")
    msg(a, "HELLO", "Amy", "1")
    assert [m["name"] for m in a.eval("ns.GroupSets:Members()").values()] == ["Amy", "Zed"]


def test_own_encode_decode_roundtrip_equals_settracker(addon):
    a = loaded(addon)
    a.run('''
      CAT = {order={'FOOD'}, FOOD={
        {id=1, excl='s1', status='CAN_ADD', fx={}, rankSpell=11},
        {id=2, excl='s2', status='ACTIVE', fx={}, rankSpell=12},
      }}
      ns.Catalog.Build = function() return CAT end
      local id, set = ns.Sets:Active()
      set.picks = {s1=1, s2=2, s3=777}
      set.burst = {5}
    ''')
    a.run("__own = ns.GroupSets:BuildOwn()")
    a.run("__dec = ns.Comm.Decode(__own)")
    a.run("__ev = ns.SetTracker:Evaluate({}, CAT, select(2, ns.Sets:Active()))")
    dec = a.eval("__dec")
    ev = a.eval("__ev")
    want = {r["buffId"]: (r["status"][0], r["bagCount"]) for r in ev["rows"].values()}
    got = {r["id"]: (r["status"], r["bag"]) for r in dec["rows"].values()}
    assert got == want
    assert {b["id"]: b["bag"] for b in dec["burst"].values()} == {5: 0}
    assert dec["class"] == "WARRIOR" and dec["level"] == 60
    assert a.errors() == []


def test_debug_lists_users_and_last_error(addon):
    a = loaded(addon)
    group(a, ["Bob"])
    msg(a, "HELLO", "Bob", "1.1.0")
    a.advance(42)
    a.run("ns.Comm.lastError = 'boom'; DEFAULT_CHAT_FRAME.__messages = {}; SlashCmdList.FULLBUFF('debug')")
    out = "\n".join(a.eval("DEFAULT_CHAT_FRAME.__messages").values())
    assert "Bob" in out and "v1.1.0" in out and "42s ago" in out
    assert "boom" in out and "users in group: 1" in out
    assert a.errors() == []


def test_unknown_sender_triggers_one_roster_reread(addon):
    a = loaded(addon)
    group(a, ["Bob"])
    a.run("__grp = {'Bob', 'Cy'}")  # Cy joined; GROUP_ROSTER_UPDATE not processed yet
    msg(a, "HELLO", "Cy", "1.1.0")
    assert [m["name"] for m in a.eval("ns.GroupSets:Members()").values()] == ["Cy"]
    msg(a, "HELLO", "Mallory", "1.1.0")
    assert [m["name"] for m in a.eval("ns.GroupSets:Members()").values()] == ["Cy"]


def test_roster_skips_nil_and_unknown_names(addon):
    a = loaded(addon)
    group(a, ["Bob"])
    a.run("UNKNOWNOBJECT = 'Unknown'")
    group(a, ["Bob", "Unknown", "Cy"])
    a.mock("GetNumGroupMembers", "function() return 5 end")  # party4 is nil
    a.fire_event("GROUP_ROSTER_UPDATE")
    assert sorted(a.eval("ns.GroupSets:Roster()").keys()) == ["Bob", "Cy"]


def test_cross_realm_roster_matches_sender(addon):
    a = loaded(addon)
    group(a, ["Bob"])
    a.run("__grp = {'Bob-Other'}")
    a.mock("Ambiguate", "function(n) return (tostring(n):gsub('%-Home$', '')) end")
    a.mock("GetUnitName", "function(u, full) local i = tonumber(u:match('^party(%d+)$')); return i and __grp[i] or nil end")
    a.mock("UnitName", "function(u) if u == 'player' then return 'Tester' end local i = tonumber(u:match('^party(%d+)$')); local n = i and __grp[i]; if n then return n:match('^[^%-]+'), n:match('%-(.+)$') end end")
    a.fire_event("GROUP_ROSTER_UPDATE")
    assert list(a.eval("ns.GroupSets:Roster()").keys()) == ["Bob-Other"]
    msg(a, "HELLO", "Bob-Other", "1.1.0")
    assert [m["name"] for m in a.eval("ns.GroupSets:Members()").values()] == ["Bob-Other"]
    msg(a, "SET", "Bob-Other", set_payload(a))
    assert a.eval("ns.GroupSets:Get('Bob-Other')")["class"] == "WARRIOR"
    assert a.errors() == []


def test_hello_version_is_cleaned_and_capped(addon):
    a = loaded(addon)
    group(a, ["Bob"])
    msg(a, "HELLO", "Bob", "|cffff0000" + "x" * 40 + "|r")
    v = a.eval("ns.GroupSets:Members()")[1]["version"]
    assert "|" not in v and len(v) == 16 and v == "x" * 16


def test_level_and_bag_counts_are_clamped(addon):
    a = loaded(addon)
    group(a, ["Bob"])
    msg(a, "SET", "Bob", "WARRIOR,2,99999,Raid;1:A:123456,2:M:0;5:70000")
    g = a.eval("ns.GroupSets:Get('Bob')")
    assert g["level"] == 255
    assert [r["bagCount"] for r in g["rows"].values() if r["buffId"] == 1] == [9999]
    assert list(g["burst"].values())[0]["bagCount"] == 9999


def test_group_event_fires_when_roster_changes_without_fullbuff(addon):
    a = loaded(addon)
    group(a, ["Bob"])
    a.run("__n = 0; ns.Events:On('FULLBUFF_GROUP', function() __n = __n + 1 end)")
    group(a, ["Bob", "Cy"])
    assert a.eval("__n") == 1
    a.fire_event("GROUP_ROSTER_UPDATE")  # unchanged
    assert a.eval("__n") == 1
    group(a, ["Bob"])
    assert a.eval("__n") == 2


def test_req_without_active_set_answers_with_empty_set(addon):
    a = loaded(addon)
    group(a, ["Bob"])
    msg(a, "HELLO", "Bob", "1.1.0")
    a.advance(30)
    a.run("ns.Sets.Active = function() return nil end; __sent = {}")
    msg(a, "REQ", "Bob", "Tester")
    s = sets_sent(a)
    assert len(s) == 1
    dec = a.eval("ns.Comm.Decode(%r)" % s[0].split("|SET|", 1)[1])
    assert dec["name"] == "" and len(dec["rows"]) == 0 and len(dec["burst"]) == 0


def test_received_empty_set_is_marked_no_set(addon):
    a = loaded(addon)
    group(a, ["Bob"])
    msg(a, "SET", "Bob", "WARRIOR,2,60,;;")
    assert a.eval("ns.GroupSets:Get('Bob').noSet") is True
    assert a.eval("ns.ViewModel:Get('Bob').noSet") is True
    msg(a, "SET", "Bob", "WARRIOR,2,60,Raid;;")
    assert a.eval("ns.GroupSets:Get('Bob').noSet") is not True


def test_no_set_string_localized(addon):
    a = addon()
    a.load_addon()
    assert a.eval("ns.Locales.enUS.GROUP_NO_SET")
    assert re.search("[Ѐ-ӿ]", a.eval("ns.Locales.ukUA.GROUP_NO_SET"))
