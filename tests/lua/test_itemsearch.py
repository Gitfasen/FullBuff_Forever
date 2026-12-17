"""Shift+click a consumable: auction house search / chat link."""
import re

SETUP = """
ns.Buffs = {[1]={name='One', items={100}, fx={STR=5}, excl='s1'},
            [2]={name='Two', items={}, excl='s2'}}
__calls = {}
__names = {[100] = 'Elixir of Might'}
C_Item = {GetItemNameByID = function(id) return __names[id] end,
          RequestLoadItemDataByID = function(id) __calls[#__calls + 1] = 'req' .. id end}
GetItemInfo = function(id) local n = __names[id]; return n, n and ('|Hitem:' .. id .. '|h[' .. n .. ']|h') end
"""


def loaded(addon, extra=""):
    a = addon()
    a.load_addon()
    a.run(SETUP + extra)
    return a


def calls(a):
    return [v for v in a.eval("__calls").values()]


MODERN = """
AuctionHouseFrame = CreateFrame('Frame', 'AuctionHouseFrame')
AuctionHouseFrame:Show()
AuctionHouseFrame.SearchBar = CreateFrame('Frame')
AuctionHouseFrame.SearchBar.SearchBox = CreateFrame('Frame')
AuctionHouseFrame.SearchBar.SearchBox.SetText = function(_, t) __calls[#__calls + 1] = 'text:' .. t end
AuctionHouseFrame.SearchBar.StartSearch = function() __calls[#__calls + 1] = 'search' end
"""

CLASSIC = """
AuctionFrame = CreateFrame('Frame', 'AuctionFrame')
AuctionFrame:Show()
BrowseName = CreateFrame('Frame', 'BrowseName')
BrowseName.SetText = function(_, t) __calls[#__calls + 1] = 'bn:' .. t end
AuctionFrameBrowse_Search = function() __calls[#__calls + 1] = 'bsearch' end
"""

CHAT = """
ChatEdit_GetActiveWindow = function() return {} end
ChatEdit_InsertLink = function(l) __calls[#__calls + 1] = 'link:' .. l end
"""


def test_modern_ah(addon):
    a = loaded(addon, MODERN + CHAT)
    a.run("ns.ItemSearch:SearchBuff(1)")
    assert calls(a) == ["text:Elixir of Might", "search"]
    assert a.errors() == []


def test_classic_ah(addon):
    a = loaded(addon, CLASSIC + CHAT)
    a.run("ns.ItemSearch:SearchBuff(1)")
    assert calls(a) == ["bn:Elixir of Might", "bsearch"]


def test_auctionator_shopping(addon):
    a = loaded(addon, MODERN + """
AuctionatorShoppingFrame = CreateFrame('Frame'); AuctionatorShoppingFrame:Show()
Auctionator = {API = {v1 = {MultiSearch = function(who, t) __calls[#__calls + 1] = who .. ':' .. t[1] end}}}
""")
    a.run("ns.ItemSearch:SearchBuff(1)")
    assert calls(a) == ["FullBuff:Elixir of Might"]


def test_chat_insert(addon):
    a = loaded(addon, CHAT)
    a.run("ns.ItemSearch:SearchBuff(1)")
    assert calls(a) == ["link:|Hitem:100|h[Elixir of Might]|h"]


def test_closed_ah_is_not_used(addon):
    a = loaded(addon, MODERN + CLASSIC + CHAT)
    a.run("AuctionHouseFrame:Hide(); AuctionFrame:Hide()")
    a.run("ns.ItemSearch:SearchBuff(1)")
    assert calls(a) == ["link:|Hitem:100|h[Elixir of Might]|h"]


def test_nothing_open_is_noop(addon):
    a = loaded(addon)
    a.run("ns.ItemSearch:SearchBuff(1)")
    assert calls(a) == []
    assert a.errors() == []


def test_non_item_buff_noop(addon):
    a = loaded(addon, MODERN)
    a.run("ns.ItemSearch:SearchBuff(2); ns.ItemSearch:SearchBuff(99)")
    assert calls(a) == []


def test_uncached_item_retried_once(addon):
    a = loaded(addon, MODERN)
    a.run("__names[100] = nil; ns.ItemSearch:SearchBuff(1)")
    assert calls(a) == ["req100"]
    a.run("__names[100] = 'Elixir of Might'")
    a.fire_event("GET_ITEM_INFO_RECEIVED", 555, True)
    assert calls(a) == ["req100"]
    a.fire_event("GET_ITEM_INFO_RECEIVED", 100, True)
    assert calls(a) == ["req100", "text:Elixir of Might", "search"]
    a.fire_event("GET_ITEM_INFO_RECEIVED", 100, True)
    assert len(calls(a)) == 3


POP = """
ns.Weights = {WARRIOR = {{AP=1}}}
local st = {class="WARRIOR", spec=1, level=60, stale=false, active={}, stats={},
  unknownAuras={}, ratios={apPerStr=2, hpPerSta=10, manaPerInt=15}}
ns.PlayerState.Get = function() return st end
ns.Catalog.Build = function() return {order={"ELIXIR"},
  ELIXIR={{id=1, cat="ELIXIR", name="One", excl="s1", fx={STR=5}, status="CAN_ADD"}}} end
ns.Slots = {s1={name={en='S1',uk='S1'}, order=1}}
ns.ViewModel.IconFor = function(sp) return 'icon' end
ns.CharDB.sets = {[1] = {name="Main", picks={s1=1}, burst={}}}
ns.CharDB.activeSet = 1
ns.ViewModel:Invalidate()
__opened = {}
ns.UI.OpenDetail = function(id) __opened[#__opened + 1] = id end
ns.UI.Popover:Toggle()
"""


def first_item(a):
    a.run("""
      local ls, used = ns.UI.Popover:GetLines()
      for i = 1, used do if ls[i].fbKind == 'item' and ls[i].fbId then __row = ls[i] break end end
    """)


def test_row_click_shift_vs_plain(addon):
    a = loaded(addon, MODERN)
    a.run(POP)
    first_item(a)
    assert a.eval("__row ~= nil")
    a.run("IsShiftKeyDown = function() return false end; __row:GetScript('OnClick')(__row)")
    assert [v for v in a.eval("__opened").values()] == [1]
    assert calls(a) == []
    a.run("IsShiftKeyDown = function() return true end; __row:GetScript('OnClick')(__row)")
    assert [v for v in a.eval("__opened").values()] == [1]
    assert calls(a) == ["text:Elixir of Might", "search"]
    a.run("__row:GetScript('OnEnter')(__row)")
    assert a.eval("GameTooltip.__lines[#GameTooltip.__lines]") == "Shift-click: search the auction house"
    assert a.errors() == []


def test_strings_parity_and_cyrillic(addon):
    a = addon()
    a.load_addon()
    assert a.eval("ns.Locales.enUS.SHIFT_SEARCH")
    assert re.search("[Ѐ-ӿ]", a.eval("ns.Locales.ukUA.SHIFT_SEARCH"))


def test_hidden_searchbar_falls_to_chat(addon):
    a = loaded(addon, MODERN + CHAT)
    a.run("AuctionHouseFrame.SearchBar:Hide()")
    a.run("ns.ItemSearch:SearchBuff(1)")
    assert calls(a) == ["link:|Hitem:100|h[Elixir of Might]|h"]


def test_hidden_searchbar_switches_to_buy_tab(addon):
    a = loaded(addon, MODERN + CHAT)
    a.run("""AuctionHouseFrame.SearchBar:Hide()
      AuctionHouseFrameDisplayMode = {Buy = 'buy'}
      AuctionHouseFrame.SetDisplayMode = function(_, m) __calls[#__calls + 1] = 'mode:' .. m
        AuctionHouseFrame.SearchBar:Show() end""")
    a.run("ns.ItemSearch:SearchBuff(1)")
    assert calls(a) == ["mode:buy", "text:Elixir of Might", "search"]


def test_hidden_searchbar_clicks_real_buy_tab(addon):
    a = loaded(addon, MODERN + CHAT)
    a.run("""AuctionHouseFrame.SearchBar:Hide()
      AuctionHouseFrameDisplayMode = {Buy = 'buy'}
      AuctionHouseFrame.SetDisplayMode = function(_, m) __calls[#__calls + 1] = 'mode:' .. m end
      AuctionHouseFrame.BuyTab = {Click = function() __calls[#__calls + 1] = 'tabclick'
        AuctionHouseFrame.SearchBar:Show() end}""")
    a.run("ns.ItemSearch:SearchBuff(1)")
    assert calls(a) == ["tabclick", "text:Elixir of Might", "search"]


def test_global_buy_tab_used_when_no_field(addon):
    a = loaded(addon, MODERN + CHAT)
    a.run("""AuctionHouseFrame.SearchBar:Hide()
      AuctionHouseFrameBuyTab = {Click = function() __calls[#__calls + 1] = 'gclick'
        AuctionHouseFrame.SearchBar:Show() end}""")
    a.run("ns.ItemSearch:SearchBuff(1)")
    assert calls(a) == ["gclick", "text:Elixir of Might", "search"]


def test_buy_tab_click_that_does_not_show_bar_falls_to_chat(addon):
    a = loaded(addon, MODERN + CHAT)
    a.run("""AuctionHouseFrame.SearchBar:Hide()
      AuctionHouseFrame.BuyTab = {Click = function() __calls[#__calls + 1] = 'tabclick' end}""")
    a.run("ns.ItemSearch:SearchBuff(1)")
    assert calls(a) == ["tabclick", "link:|Hitem:100|h[Elixir of Might]|h"]


def test_hidden_browsename_falls_to_chat(addon):
    a = loaded(addon, CLASSIC + CHAT)
    a.run("BrowseName:Hide()")
    a.run("ns.ItemSearch:SearchBuff(1)")
    assert calls(a) == ["link:|Hitem:100|h[Elixir of Might]|h"]


def test_second_shift_click_while_pending_does_not_re_request(addon):
    a = loaded(addon, MODERN)
    a.run("__names[100] = nil; ns.ItemSearch:SearchBuff(1); ns.ItemSearch:SearchBuff(1)")
    assert calls(a) == ["req100"]


def test_item_name_requests_each_item_once(addon):
    a = loaded(addon)
    a.run("__names[100] = nil; ns.ItemSearch:ItemName(1); ns.ItemSearch:ItemName(1); ns.ItemSearch:ItemName(1)")
    assert calls(a) == ["req100"]


def test_item_name_request_shared_with_shift_click(addon):
    a = loaded(addon, MODERN)
    a.run("__names[100] = nil; ns.ItemSearch:ItemName(1); ns.ItemSearch:SearchBuff(1)")
    assert calls(a) == ["req100"]
    # the shift-click still routes once when the data arrives
    a.run("__names[100] = 'Elixir of Might'")
    a.fire_event("GET_ITEM_INFO_RECEIVED", 100, True)
    assert calls(a) == ["req100", "text:Elixir of Might", "search"]


def test_failed_item_info_does_not_re_request(addon):
    a = loaded(addon)
    a.run("__names[100] = nil; ns.ItemSearch:ItemName(1)")
    a.fire_event("GET_ITEM_INFO_RECEIVED", 100, False)
    a.run("ns.ItemSearch:ItemName(1)")
    assert calls(a) == ["req100"]
