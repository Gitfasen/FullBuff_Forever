"""Share consumables window (UI/ShareWindow.lua)."""

SETUP = """
ns.Buffs = {[1]={name='One', items={100}}, [2]={name='Two', items={}}, [3]={name='Three', items={300}},
            [4]={name='Four', items={400}}}
__names = {[100] = 'Elixir of Might', [400] = 'Flask of Four'}
C_Item = {GetItemNameByID = function(id) return __names[id] end,
          RequestLoadItemDataByID = function(id) __reqs = (__reqs or '') .. id .. ',' end}
GetItemInfo = function(id) return __names[id] end
VM = {
  header = {rows = {}}, sets = {}, list = {
    {buffId = 1, name = 'One', status = 'MISSING', bagCount = 0},
    {buffId = 2, name = 'Two', status = 'MISSING', bagCount = 0},
    {buffId = 3, name = 'Three', status = 'ACTIVE', bagCount = 1},
  },
  burst = { {buffId = 4, name = 'Four', bagCount = 0}, },
}
ns.ViewModel.Get = function(_, v) VM.member = v; return VM end
"""


def loaded(addon):
    a = addon()
    a.load_addon()
    a.run(SETUP)
    return a


def text(a):
    return a.eval("ns.UI.ShareWindow:GetText()")


def test_lists_item_rows_and_burst(addon):
    a = loaded(addon)
    a.run("ns.UI.ShareWindow:Open()")
    assert a.eval("ns.UI.ShareWindow:IsOpen()") is True
    ents = a.eval("(function() local t = {} for i, e in ipairs(ns.UI.ShareWindow:GetEntries()) do "
                  "t[i] = e.buffId .. ':' .. tostring(e.checked) end return t end)()")
    # buff 2 has no item: excluded; missing checked, active not
    assert list(ents.values()) == ["1:true", "3:false", "4:true"]
    assert a.errors() == []


def test_text_format_and_uncached_fallback(addon):
    a = loaded(addon)
    a.run("ns.UI.ShareWindow:Open()")
    # buff 3's item is not cached -> buff name; unchecked so not listed
    assert text(a) == "FullBuff — Tester's consumables:\nElixir of Might x1\nFlask of Four x1"
    a.run("ns.UI.ShareWindow:SetChecked(3, true)")
    assert text(a).split("\n") == ["FullBuff \u2014 Tester's consumables:", "Elixir of Might x1", "Three x1", "Flask of Four x1"]
    assert "300," in a.eval("__reqs")
    # item data arrives
    a.run("__names[300] = 'Potion of Three'")
    a.fire_event("GET_ITEM_INFO_RECEIVED", 300, True)
    assert "Potion of Three x1" in text(a).split("\n")


def test_member_name_in_header(addon):
    a = loaded(addon)
    a.run("ns.UI.ShareWindow:Open('Tank')")
    assert text(a).startswith("FullBuff — Tank's consumables:\n")
    a.run("ns.SetLanguage('uk'); ns.UI.ShareWindow:Open('Tank')")
    assert text(a).startswith("FullBuff — витратні матеріали Tank:\n")


def test_select_all_none_and_checkbox_click(addon):
    a = loaded(addon)
    a.run("ns.UI.ShareWindow:Open()")
    a.run("local b = ns.UI.ShareWindow:GetButton('all'); b.__scripts.OnClick(b)")
    assert text(a).count(" x1") == 3
    a.run("local b = ns.UI.ShareWindow:GetButton('none'); b.__scripts.OnClick(b)")
    assert text(a) == "FullBuff — Tester's consumables:"
    a.run("local c = ns.UI.ShareWindow:GetChecks()[1]; c:SetChecked(true); c.__scripts.OnClick(c)")
    assert text(a).endswith("\nElixir of Might x1")


def test_highlight_on_focus_and_show(addon):
    a = loaded(addon)
    a.run("ns.UI.ShareWindow:Open(); __hl = 0; local e = ns.UI.ShareWindow:GetEditBox(); "
          "e.HighlightText = function() __hl = __hl + 1 end; "
          "e.__scripts.OnEditFocusGained(e)")
    assert a.eval("__hl") == 1
    a.run("ns.UI.ShareWindow:Close(); ns.UI.ShareWindow:Open()")
    assert a.eval("__hl") == 2


def test_edit_box_text_is_readonly(addon):
    a = loaded(addon)
    a.run("ns.UI.ShareWindow:Open()")
    before = text(a)
    a.run("local e = ns.UI.ShareWindow:GetEditBox(); e:SetText('junk'); e.__scripts.OnTextChanged(e, true)")
    assert a.eval("ns.UI.ShareWindow:GetEditBox():GetText()") == before


def test_escape_closes_and_hint(addon):
    a = loaded(addon)
    a.run("ns.UI.ShareWindow:Open()")
    assert "FullBuffShareWindow" in list(a.eval("UISpecialFrames").values())
    assert a.eval("ns.UI.ShareWindow:GetHint():GetText()") == "Press Ctrl+C to copy"
    a.run("ns.SetLanguage('uk')")
    assert a.eval("ns.UI.ShareWindow:GetHint():GetText()") == "Натисніть Ctrl+C, щоб скопіювати"


def test_popover_button_opens_window_for_shown_view(addon):
    a = loaded(addon)
    a.run("ns.UI.Popover:Toggle()")
    a.run("local b = ns.UI.Popover:GetShareButton(); b.__scripts.OnClick(b)")
    assert a.eval("ns.UI.ShareWindow:IsOpen()") is True
    assert a.eval("ns.UI.ShareWindow:GetView()") is None
    assert a.errors() == []


def test_escape_in_edit_box_closes_window(addon):
    a = loaded(addon)
    a.run("ns.UI.ShareWindow:Open(); local e = ns.UI.ShareWindow:GetEditBox(); e.__scripts.OnEscapePressed(e)")
    assert a.eval("ns.UI.ShareWindow:IsOpen()") is False


def test_text_not_reset_when_unchanged_and_rehighlight_on_click(addon):
    a = loaded(addon)
    a.run("ns.UI.ShareWindow:Open(); __st = 0; __hl = 0; local e = ns.UI.ShareWindow:GetEditBox(); "
          "local st = e.SetText; e.SetText = function(s, t) __st = __st + 1; st(s, t) end; "
          "e.HasFocus = function() return true end; e.HighlightText = function() __hl = __hl + 1 end")
    a.run("ns.UI.ShareWindow:SetChecked(1, true)")  # already checked: same text
    assert a.eval("__st") == 0
    a.run("local c = ns.UI.ShareWindow:GetChecks()[2]; c:SetChecked(true); c.__scripts.OnClick(c)")
    assert a.eval("__st") == 1 and a.eval("__hl") == 1


def test_edit_box_height_follows_lines(addon):
    a = loaded(addon)
    a.run("ns.UI.ShareWindow:Open()")
    h = a.eval("ns.UI.ShareWindow:GetEditBox():GetHeight()")
    assert h == 60  # header + 2 lines: still the minimum
    a.run("ns.UI.ShareWindow:SetChecked(3, true)")  # header + 3 lines: past the minimum
    h4 = a.eval("ns.UI.ShareWindow:GetEditBox():GetHeight()")
    assert h4 > h
    a.run("ns.UI.ShareWindow:SetChecked(3, false)")
    assert a.eval("ns.UI.ShareWindow:GetEditBox():GetHeight()") == h


def test_open_window_follows_popover_view(addon):
    a = loaded(addon)
    a.run("ns.ViewModel.Views = function() return {{name='Tank', enabled=true}} end; "
          "ns.GroupSets.Watch = function() end; ns.GroupSets.Unwatch = function() end; "
          "ns.UI.Popover:Toggle(); ns.UI.ShareWindow:Open()")
    assert text(a).startswith("FullBuff — Tester's")
    a.run("ns.UI.Popover:SetView('Tank')")
    assert a.eval("ns.UI.ShareWindow:GetView()") == "Tank"
    assert "Tank's consumables" in text(a)
    assert a.errors() == []


def test_unrelated_item_info_does_not_rebuild(addon):
    a = loaded(addon)
    a.run("ns.UI.ShareWindow:Open(); __n = 0; local e = ns.UI.ShareWindow:GetEditBox(); "
          "local st = e.SetText; e.SetText = function(s, t) __n = __n + 1; st(s, t) end")
    a.run("__names[100] = 'Renamed'")
    a.fire_event("GET_ITEM_INFO_RECEIVED", 9999, True)
    assert a.eval("__n") == 0
    a.fire_event("GET_ITEM_INFO_RECEIVED", 100, True)
    assert a.eval("__n") == 1


def ents(a):
    t = a.eval("(function() local t = {} for i, e in ipairs(ns.UI.ShareWindow:GetEntries()) do "
               "t[i] = e.buffId .. ':' .. tostring(e.checked) end return t end)()")
    return list(t.values())


def test_open_window_refreshes_on_events_keeping_choices(addon):
    a = loaded(addon)
    a.run("ns.UI.ShareWindow:Open(); ns.UI.ShareWindow:SetChecked(1, false)")
    assert ents(a) == ["1:false", "3:false", "4:true"]
    # buff 3 now missing (new default would be true but the user choice stays false for 1);
    # a new missing buff 5 appears, buff 4 disappears
    a.run("""ns.Buffs[5] = {name='Five', items={500}}
      VM.list[#VM.list + 1] = {buffId = 5, name = 'Five', status = 'MISSING', bagCount = 0}
      VM.burst = {}""")
    a.run("ns.Events:Fire('FULLBUFF_SET')")
    assert ents(a) == ["1:false", "3:false", "5:true"]
    for ev in ("FULLBUFF_GROUP", "FULLBUFF_STATE", "FULLBUFF_BAGS"):
        a.run("VM.list[1].status = 'ACTIVE'")
        a.run("ns.Events:Fire('%s')" % ev)
        assert ents(a) == ["1:false", "3:false", "5:true"]


def test_closed_window_ignores_group_events(addon):
    a = loaded(addon)
    a.run("ns.UI.ShareWindow:Open(); ns.UI.ShareWindow:Close(); VM.list[1].buffId = 4")
    a.run("ns.Events:Fire('FULLBUFF_SET'); ns.Events:Fire('FULLBUFF_GROUP')")
    assert ents(a) == ["1:true", "3:false", "4:true"]


def test_select_all_none_rehighlights_when_focused(addon):
    a = loaded(addon)
    a.run("ns.UI.ShareWindow:Open(); __hl = 0; local e = ns.UI.ShareWindow:GetEditBox(); "
          "e.HasFocus = function() return true end; e.HighlightText = function() __hl = __hl + 1 end")
    a.run("local b = ns.UI.ShareWindow:GetButton('none'); b.__scripts.OnClick(b)")
    assert a.eval("__hl") == 1
    a.run("VM.list[1].name = 'x'; ns.UI.ShareWindow:SetChecked(3, true); __hl = 0")
    a.run("ns.Buffs[3].items = {300}; __names[300] = 'Potion'")
    a.fire_event("GET_ITEM_INFO_RECEIVED", 300, True)
    assert a.eval("__hl") == 1  # refresh changed the text while focused


def test_window_is_anchored_and_position_remembered(addon):
    # Regression: the window was shown without any anchor, so the real client drew nothing.
    a = loaded(addon)
    a.run("ns.UI.ShareWindow:Open(nil)")
    assert a.eval("ns.UI.ShareWindow:GetFrame():GetNumPoints()") >= 1
    a.run("""
      local f = ns.UI.ShareWindow:GetFrame()
      f:ClearAllPoints(); f:SetPoint('TOPLEFT', UIParent, 'TOPLEFT', 40, -50)
      f:GetScript('OnDragStop')(f)
      ns.UI.ShareWindow:Close(); ns.UI.ShareWindow:Open(nil)
    """)
    assert a.eval("ns.UI.ShareWindow:GetFrame():GetNumPoints()") >= 1
    assert a.eval("(select(4, ns.UI.ShareWindow:GetFrame():GetPoint()))") == 40
    assert a.eval("ns.DB.shareWindow.y") == -50
