"""Popover member view: ViewModel member build, View dropdown, watch/unwatch, fallbacks."""
import re

SETUP = """
ns.Weights = {WARRIOR = {{AP=1}}}
local st = {class="WARRIOR", spec=1, level=60, stale=false, active={}, stats={},
  unknownAuras={}, ratios={apPerStr=2, hpPerSta=10, manaPerInt=15}}
ns.PlayerState.Get = function() return st end
ns.Catalog.Build = function() return {order={}} end
ns.Buffs = {[1]={name='One', items={100}, fx={STR=5}, excl='s1', ranks={{spell=11}}},
  [2]={name='Two', items={}, excl='s2'}, [5]={name='Five', items={200}, excl='s1'}}
ns.Slots = {s1={name={en='S1',uk='S1'}, order=1}, s2={name={en='S2',uk='S2'}, order=2}}
ns.ViewModel.IconFor = function(sp) return 'icon' .. tostring(sp) end
ns.CharDB.sets = {[1] = {name="Main", picks={}, burst={}}}
ns.CharDB.activeSet = 1
ns.GroupSets.Rand = function() return 0 end
LOCALIZED_CLASS_NAMES_MALE = {WARRIOR = "Warrior"}
"""


def loaded(addon, names=("Bob", "Cid")):
    a = addon()
    a.load_addon()
    a.run(SETUP)
    a.run("__grp = {%s}" % ",".join("'%s'" % n for n in names))
    a.mock("IsInGroup", "function(c) return #__grp > 0 and c ~= 2 end")
    a.mock("IsInRaid", "function() return false end")
    a.mock("GetNumGroupMembers", "function() return #__grp + 1 end")
    a.mock("UnitName", """function(u)
      if u == 'player' then return 'Tester' end
      local i = tonumber(u:match('^party(%d+)$'))
      return i and __grp[i] or nil
    end""")
    a.fire_event("GROUP_ROSTER_UPDATE")
    a.run("__sent = {}; ns.Comm.Send = function(_, t, p) __sent[#__sent + 1] = t .. '|' .. tostring(p) return true end")
    return a


def msg(a, typ, sender, payload):
    a.fire_event("CHAT_MSG_ADDON", "FullBuff", "v1|%s|%s" % (typ, payload), "PARTY", sender)


def hello(a, who):
    msg(a, "HELLO", who, "1.1.0")


def give_set(a, who, rows="1:A:3,2:M:0,999:A:1", burst="5:2"):
    msg(a, "SET", who, "WARRIOR,2,60,Raid;%s;%s" % (rows, burst))


def lines(a):
    a.run("""
      local ls, used = ns.UI.Popover:GetLines()
      local out = {}
      for i = 1, used do
        local b = ls[i]
        out[#out + 1] = {kind = b.fbKind, id = b.fbId, name = b.name:GetText(), sub = b.sub:GetText()}
      end
      __ns.__lines = out
    """)
    return list(a.eval("__ns.__lines").values())


def test_build_member_header_and_rows(addon):
    a = loaded(addon)
    hello(a, "Bob")
    give_set(a, "Bob")
    a.run("__ns.vm = ns.ViewModel:BuildMember('Bob')")
    assert a.eval("__ns.vm.member") == "Bob"
    assert a.eval("__ns.vm.header.class") == "Warrior"
    assert a.eval("__ns.vm.header.specName") == "Specialization 2"
    assert a.eval("__ns.vm.header.level") == 60
    assert a.eval("__ns.vm.header.setName") == "Raid"
    assert a.eval("#__ns.vm.header.rows") == 0
    assert a.eval("__ns.vm.header.updated") == "updated just now"
    assert a.eval("__ns.vm.waiting") is False
    assert a.eval("#__ns.vm.list") == 3 and a.eval("#__ns.vm.burst") == 1
    a.advance(180)
    assert a.eval("ns.ViewModel:BuildMember('Bob').header.updated") == "updated 3 min ago"


def test_build_member_waiting_and_unknown(addon):
    a = loaded(addon)
    hello(a, "Bob")
    assert a.eval("ns.ViewModel:BuildMember('Bob').waiting") is True
    assert a.eval("ns.ViewModel:BuildMember('Nobody')") is None
    assert a.eval("ns.ViewModel:Get('Nobody').member") is None  # falls back to own


def test_get_cache_keys_on_member_and_group_event(addon):
    a = loaded(addon)
    hello(a, "Bob")
    hello(a, "Cid")
    give_set(a, "Bob")
    assert a.eval("ns.ViewModel:Get('Bob') == ns.ViewModel:Get('Bob')") is True
    assert a.eval("ns.ViewModel:Get('Bob') ~= ns.ViewModel:Get('Cid')") is True
    assert a.eval("ns.ViewModel:Get('Bob').member") == "Bob"
    assert a.eval("ns.ViewModel:Get().member") is None
    a.run("__ns.old = ns.ViewModel:Get('Bob')")
    give_set(a, "Bob", rows="1:A:3")
    assert a.eval("ns.ViewModel:Get('Bob') ~= __ns.old") is True
    assert a.eval("#ns.ViewModel:Get('Bob').list") == 1


def test_views_lists_greyed_non_fullbuff(addon):
    a = loaded(addon)
    hello(a, "Bob")
    v = list(a.eval("ns.ViewModel:Views()").values())
    assert [(x["name"], x["enabled"]) for x in v] == [("Bob", True), ("Cid", False)]
    assert v[1]["text"] == "Cid (no FullBuff)"


def test_dropdown_entries_and_select_watches(addon):
    a = loaded(addon)
    hello(a, "Bob")
    give_set(a, "Bob")
    a.run("ns.UI.Popover:Toggle()")
    dd = "ns.UI.Popover:GetViewDropdown()"
    es = list(a.eval(dd + ":__entries()").values())
    assert [e["text"] for e in es] == ["My set", "Bob", "Cid (no FullBuff)"]
    assert es[0]["selected"] is True
    assert es[2]["disabled"] is True and not es[1]["disabled"]
    a.run(dd + ":__select(2)")
    assert a.eval("ns.UI.Popover:GetViewing()") == "Bob"
    assert any(m == "REQ|Bob" for m in a.eval("__sent").values())
    assert a.eval("ns.GroupSets.watching") == "Bob"
    names = [l["name"] for l in lines(a)]
    assert "Raid" in names                       # set name instead of stat rows
    assert not any(l["kind"] == "stat" for l in lines(a))
    assert any(l["kind"] == "item" for l in lines(a))
    assert any(l["kind"] == "burst" for l in lines(a))
    assert a.eval("ns.UI.Popover:GetSetDropdown():IsShown()") is False
    a.run(dd + ":__select(1)")
    assert a.eval("ns.UI.Popover:GetViewing()") is None
    assert a.eval("ns.GroupSets.watching") is None
    assert any(l["kind"] == "stat" for l in lines(a))
    assert a.eval("ns.UI.Popover:GetSetDropdown():IsShown()") is True
    assert a.errors() == []


def test_waiting_state_and_refresh_on_group_event(addon):
    a = loaded(addon)
    hello(a, "Bob")
    a.run("ns.UI.Popover:Toggle(); ns.UI.Popover:SetView('Bob')")
    assert [l["name"] for l in lines(a)][0] == "waiting for data…"
    assert not any(l["kind"] == "item" for l in lines(a))
    give_set(a, "Bob")
    assert any(l["kind"] == "item" for l in lines(a))


def test_close_unwatches_and_resets(addon):
    a = loaded(addon)
    hello(a, "Bob")
    a.run("ns.UI.Popover:Toggle(); ns.UI.Popover:SetView('Bob'); ns.UI.Popover:Toggle()")
    assert a.eval("ns.GroupSets.watching") is None
    assert a.eval("ns.UI.Popover:GetViewing()") is None


def test_member_leaving_falls_back_to_own(addon):
    a = loaded(addon)
    hello(a, "Bob")
    give_set(a, "Bob")
    a.run("ns.UI.Popover:Toggle(); ns.UI.Popover:SetView('Bob')")
    a.run("__grp = {'Cid'}")
    a.fire_event("GROUP_ROSTER_UPDATE")
    assert a.eval("ns.UI.Popover:GetViewing()") is None
    assert a.eval("ns.GroupSets.watching") is None
    assert any(l["kind"] == "stat" for l in lines(a))
    assert a.errors() == []


def test_own_badge_unaffected_while_viewing(addon):
    a = loaded(addon)
    hello(a, "Bob")
    give_set(a, "Bob")
    a.run("ns.UI.Popover:Toggle(); ns.UI.Popover:SetView('Bob')")
    assert a.eval("ns.ViewModel:Get().badge") == 0
    assert a.eval("ns.ViewModel:Get().member") is None


def test_view_button_fallback_without_dropdown(addon):
    a = loaded(addon)
    a.run("__dropdown.available = false")
    hello(a, "Bob")
    a.run("ns.UI.Popover:Toggle()")
    btn = "ns.UI.Popover:GetViewButton()"
    assert a.eval("ns.UI.Popover:GetViewDropdown()") is None
    a.run("%s:GetScript('OnClick')(%s)" % (btn, btn))
    assert a.eval("ns.UI.Popover:GetViewing()") == "Bob"
    a.run("%s:GetScript('OnClick')(%s)" % (btn, btn))
    assert a.eval("ns.UI.Popover:GetViewing()") is None
    assert a.errors() == []


def test_view_strings_parity_and_cyrillic(addon):
    a = addon()
    a.load_addon()
    keys = ["VIEW_LABEL", "VIEW_MY_SET", "GROUP_NO_FULLBUFF", "GROUP_WAITING",
            "GROUP_UPDATED_NOW", "GROUP_UPDATED_FMT", "GROUP_EMPTY"]
    for k in keys:
        assert a.eval("ns.Locales.enUS.%s" % k)
        assert re.search("[Ѐ-ӿ]", a.eval("ns.Locales.ukUA.%s" % k))


def test_hostile_spec_never_reaches_header(addon):
    a = loaded(addon)
    hello(a, "Bob")
    msg(a, "SET", "Bob", "WARRIOR,|cffff0000X|r,60,Raid;1:A:3;")
    a.run("ns.UI.Popover:Toggle(); ns.UI.Popover:SetView('Bob')")
    assert a.eval("ns.ViewModel:Get('Bob').header.specName") is None
    a.run("__ns.h = ns.UI.Popover")
    assert "|c" not in (a.eval("ns.GroupSets:Get('Bob').spec") or "")
    assert not any("|c" in (l["name"] or "") for l in lines(a))


def test_disabled_entry_does_not_watch(addon):
    a = loaded(addon)
    hello(a, "Bob")
    a.run("ns.UI.Popover:Toggle()")
    a.run("ns.UI.Popover:SetView('Cid')")
    assert a.eval("ns.UI.Popover:GetViewing()") is None
    assert a.eval("ns.GroupSets.watching") is None


def test_fallback_unwatches(addon):
    a = loaded(addon)
    hello(a, "Bob")
    a.run("ns.UI.Popover:Toggle(); ns.UI.Popover:SetView('Bob')")
    a.run("ns.GroupSets.users.Bob = nil; ns.ViewModel:Invalidate(); ns.UI.Popover:Refresh()")
    assert a.eval("ns.UI.Popover:GetViewing()") is None
    assert a.eval("ns.GroupSets.watching") is None


def test_popover_shows_no_active_set_text(addon):
    a = loaded(addon)
    hello(a, "Bob")
    msg(a, "SET", "Bob", "WARRIOR,2,60,;;")
    a.run("ns.UI.Popover:Toggle(); ns.UI.Popover:SetView('Bob')")
    a.run("""__txt = {}
      local ls, used = ns.UI.Popover:GetLines()
      for i = 1, used do if ls[i].name and ls[i].name.GetText then __txt[#__txt + 1] = ls[i].name:GetText() end end""")
    assert "No active set" in list(a.eval("__txt").values())
