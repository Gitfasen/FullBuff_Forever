"""FullBuff settings window (UI/SettingsWindow.lua)."""
import re


def loaded(addon, **kw):
    a = addon(**kw)
    a.load_addon()
    return a


def shown(a, expr):
    return a.eval("(%s):IsShown()" % expr)


def test_window_not_built_until_opened(addon):
    a = loaded(addon)
    assert a.eval("ns.UI.SettingsWindow:GetFrame()") is None
    a.run("ns.UI.OpenOptions()")
    assert a.eval("ns.UI.SettingsWindow:IsOpen()") is True
    assert a.eval("ns.UI.SettingsWindow:GetFrame():GetWidth()") == 720
    assert a.eval("ns.UI.SettingsWindow:GetFrame():GetHeight()") == 520
    assert a.errors() == []


def test_open_paths(addon):
    a = loaded(addon)
    a.run("ns.UI.Launcher:Create()")
    a.run("SlashCmdList.FULLBUFF('options')")
    assert a.eval("ns.UI.SettingsWindow:IsOpen()") is True
    a.run("SlashCmdList.FULLBUFF('options')")
    assert a.eval("ns.UI.SettingsWindow:IsOpen()") is False
    a.run("local b = ns.UI.Launcher:GetFrame(); b.__scripts.OnClick(b, 'RightButton')")
    assert a.eval("ns.UI.SettingsWindow:IsOpen()") is True
    a.run("ns.UI.SettingsWindow:Close()")
    a.run("FullBuff_OnCompartmentClick('FullBuff', 'RightButton')")
    assert a.eval("ns.UI.SettingsWindow:IsOpen()") is True
    a.run("ns.UI.SettingsWindow:Close()")
    # the Settings category button
    a.run("local f = __settings.categories[1].frame; f.__scripts.OnShow(f); local b = ns.Options.catButton; b.__scripts.OnClick(b)")
    assert a.eval("ns.UI.SettingsWindow:IsOpen()") is True
    assert a.errors() == []


def test_sections_switch(addon):
    a = loaded(addon)
    a.run("ns.UI.OpenOptions()")
    secs = "ns.UI.SettingsWindow.sections"
    assert [shown(a, secs + "." + k) for k in ("sets", "weights", "general", "language")] == [True, False, False, False]
    labels = [a.eval("ns.UI.SettingsWindow.navButtons[%d]:GetText()" % i) for i in range(1, 5)]
    assert labels == ["Sets", "Stat weights", "General", "Language"]
    for i, key in enumerate(("sets", "weights", "general", "language"), 1):
        a.run("local b = ns.UI.SettingsWindow.navButtons[%d]; b.__scripts.OnClick(b)" % i)
        assert [shown(a, secs + "." + k) for k in ("sets", "weights", "general", "language")] == \
            [k == key for k in ("sets", "weights", "general", "language")]
    assert a.errors() == []


def test_nav_labels_localized(addon):
    a = loaded(addon)
    a.run("ns.UI.OpenOptions(); ns.SetLanguage('uk')")
    for i in range(1, 5):
        assert re.search("[Ѐ-ӿ]", a.eval("ns.UI.SettingsWindow.navButtons[%d]:GetText()" % i))
    assert a.errors() == []


def test_settings_actions_work_in_panes(addon):
    a = loaded(addon)
    a.run("ns.UI.OpenOptions(); ns.UI.SettingsWindow:SelectSection('general')")
    a.run("ns.Options:SetShowAllStats(true)")
    assert a.eval("ns.DB.showAllStats") is True
    a.run("ns.UI.SettingsWindow:SelectSection('language')")
    assert a.errors() == []


def test_position_saved_and_restored(addon):
    a = loaded(addon)
    a.run("ns.UI.OpenOptions()")
    a.run("""
      local f = ns.UI.SettingsWindow:GetFrame()
      f:ClearAllPoints(); f:SetPoint('TOPLEFT', UIParent, 'TOPLEFT', 40, -50)
      f.__scripts.OnDragStop(f)
    """)
    assert dict(a.eval("ns.DB.settingsWindow")) == {"point": "TOPLEFT", "relPoint": "TOPLEFT", "x": 40, "y": -50}
    # a fresh session reads it back
    b = addon()
    b.load_addon()
    b.run("ns.DB.settingsWindow = {point='TOPLEFT', relPoint='TOPLEFT', x=40, y=-50}; ns.UI.OpenOptions()")
    assert list(b.eval("{ns.UI.SettingsWindow:GetFrame():GetPoint()}").values())[3:5] == [40, -50]


def test_offscreen_saved_position_reset(addon):
    a = loaded(addon)
    a.run("ns.DB.settingsWindow = {point='CENTER', relPoint='CENTER', x=99999, y=0}; ns.UI.OpenOptions()")
    assert a.eval("ns.DB.settingsWindow") is None
    assert a.eval("({ns.UI.SettingsWindow:GetFrame():GetPoint()})[1]") == "CENTER"


def test_escape_closes_via_special_frames(addon):
    a = loaded(addon)
    assert a.eval("(function() for _, n in ipairs(UISpecialFrames) do if n == 'FullBuffSettingsWindow' then return true end end end)()") is None
    a.run("ns.UI.OpenOptions()")
    assert a.eval("(function() for _, n in ipairs(UISpecialFrames) do if n == 'FullBuffSettingsWindow' then return true end end end)()") is True
    assert a.eval("FullBuffSettingsWindow == ns.UI.SettingsWindow:GetFrame()") is True
    a.run("ns.UI.OpenOptions()")  # still one entry
    assert a.eval("(function() local n = 0 for _, v in ipairs(UISpecialFrames) do if v == 'FullBuffSettingsWindow' then n = n + 1 end end return n end)()") == 1


def test_opens_in_combat(addon):
    a = loaded(addon, mocks={"InCombatLockdown": lambda: True})
    a.run("ns.UI.OpenOptions()")
    assert a.eval("ns.UI.SettingsWindow:IsOpen()") is True
    assert a.errors() == []


def test_strings_parity_and_cyrillic(addon):
    a = addon()
    for k in ("NAV_SETS", "NAV_GENERAL", "OPT_OPEN", "OPT_CATEGORY_TEXT"):
        assert a.eval("ns.Locales.enUS.%s" % k)
        assert re.search("[Ѐ-ӿ]", a.eval("ns.Locales.ukUA.%s" % k))


def test_texture_paths_use_doubled_backslashes():
    from harness import ADDON_DIR
    src = (ADDON_DIR / "UI" / "SettingsWindow.lua").read_text(encoding="utf-8")
    for m in re.finditer(r'"(Interface[^"]*)"', src):
        assert "\\\\" in m.group(1) and not re.search(r"(?<!\\)\\(?!\\)", m.group(1)), m.group(1)
    assert "OnUpdate" not in src and "SecureActionButton" not in src


def click_cat(a):
    a.run("local f = __settings.categories[1].frame; f.__scripts.OnShow(f); local b = ns.Options.catButton; b.__scripts.OnClick(b)")


def test_category_button_closes_settings_with_hideuipanel(addon):
    a = loaded(addon)
    a.run("__c = {}; SettingsPanel = {Hide = function() __c[#__c + 1] = 'hide' end, "
          "Close = function() __c[#__c + 1] = 'close' end}; "
          "HideUIPanel = function(f) __c[#__c + 1] = 'hideui' end")
    click_cat(a)
    assert list(a.eval("__c").values()) == ["hideui"]
    assert a.eval("ns.UI.SettingsWindow:IsOpen()") is True


def test_category_button_falls_back_to_close_then_hide(addon):
    a = loaded(addon)
    a.run("__c = {}; HideUIPanel = nil; SettingsPanel = {Hide = function() __c[#__c + 1] = 'hide' end, "
          "Close = function() __c[#__c + 1] = 'close' end}")
    click_cat(a)
    assert list(a.eval("__c").values()) == ["close"]
    a.run("__c = {}; SettingsPanel = {Hide = function() __c[#__c + 1] = 'hide' end}")
    click_cat(a)
    assert list(a.eval("__c").values()) == ["hide"]


def test_category_button_does_not_close_settings_in_combat(addon):
    a = loaded(addon)
    a.run("__c = {}; InCombatLockdown = function() return true end; "
          "SettingsPanel = {Hide = function() __c[#__c + 1] = 'hide' end}; "
          "HideUIPanel = function() __c[#__c + 1] = 'hideui' end")
    click_cat(a)
    assert list(a.eval("__c").values()) == []
