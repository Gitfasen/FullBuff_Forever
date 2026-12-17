local _, ns = ...

-- FullBuff's own settings window: a plain movable frame with a left navigation
-- (Sets, Stat weights, General, Language) and a scrolling content pane on the right.
-- The section widgets are built by ns.Options:BuildSections(sections); this file only
-- owns the frame, navigation, position and scrolling. The frame is insecure: it can be
-- opened in combat. Position: ns.DB.settingsWindow = { point, relPoint, x, y }.
ns.UI = ns.UI or {}
local SW = {}
ns.UI.SettingsWindow = SW

local WIDTH, HEIGHT = 720, 520
local NAV_W = 130
local CONTENT_W = 520
local SECTIONS = {
  { key = "sets", label = "NAV_SETS" },
  { key = "weights", label = "OPT_WEIGHTS" },
  { key = "general", label = "NAV_GENERAL" },
  { key = "language", label = "OPT_LANGUAGE" },
}
SW.SECTIONS = SECTIONS

local frame, scroll, content
local sections = {}
local navButtons = {}
local titleText
local current = "sets"
SW.sections, SW.navButtons = sections, navButtons

local function db()
  ns.DB = ns.DB or {}
  return ns.DB
end

local function savePosition()
  local point, _, relPoint, x, y = frame:GetPoint()
  db().settingsWindow = { point = point, relPoint = relPoint, x = x, y = y }
end

-- A saved position that no longer fits the screen (resolution change) is dropped.
local function applyPosition()
  local pos = db().settingsWindow
  local sw, sh = GetScreenWidth and GetScreenWidth() or 1920, GetScreenHeight and GetScreenHeight() or 1080
  if type(pos) == "table" and type(pos.x) == "number" and type(pos.y) == "number"
      and math.abs(pos.x) < sw and math.abs(pos.y) < sh then
    frame:ClearAllPoints()
    frame:SetPoint(pos.point or "CENTER", UIParent, pos.relPoint or pos.point or "CENTER", pos.x, pos.y)
  else
    if pos ~= nil then db().settingsWindow = nil end
    frame:ClearAllPoints()
    frame:SetPoint("CENTER", UIParent, "CENTER", 0, 0)
  end
end

local function refreshNav()
  for i, s in ipairs(SECTIONS) do
    local b = navButtons[i]
    b:SetText(ns.L[s.label])
    b:SetEnabled(s.key ~= current)
  end
  if titleText then titleText:SetText(ns.L.TITLE) end
end

-- The scroll child is as tall as the visible section.
function SW:SyncHeight()
  if not content then return end
  local sec = sections[current]
  content:SetHeight(math.max(1, sec and sec:GetHeight() or 1))
end

function SW:SelectSection(key)
  if not sections[key] then return end
  current = key
  for k, sec in pairs(sections) do sec:SetShown(k == key) end
  refreshNav()
  self:SyncHeight()
  if scroll and scroll.SetVerticalScroll then scroll:SetVerticalScroll(0) end
  if ns.Options and ns.Options.Refresh then ns.Options:Refresh() end
end

function SW:Refresh()
  if frame then refreshNav() end
end

local function build()
  frame = CreateFrame("Frame", "FullBuffSettingsWindow", UIParent, "BackdropTemplate")
  frame:Hide()
  frame:SetSize(WIDTH, HEIGHT)
  frame:SetFrameStrata("DIALOG")
  frame:SetToplevel(true)
  frame:SetMovable(true)
  frame:SetClampedToScreen(true)
  frame:EnableMouse(true)
  frame:RegisterForDrag("LeftButton")
  if frame.SetBackdrop then
    frame:SetBackdrop({
      bgFile = "Interface\\DialogFrame\\UI-DialogBox-Background",
      edgeFile = "Interface\\DialogFrame\\UI-DialogBox-Border",
      tile = true, tileSize = 32, edgeSize = 32,
      insets = { left = 11, right = 12, top = 12, bottom = 11 },
    })
  end
  frame:SetScript("OnDragStart", function(self) self:StartMoving() end)
  frame:SetScript("OnDragStop", function(self)
    self:StopMovingOrSizing()
    savePosition()
  end)
  applyPosition()

  titleText = frame:CreateFontString(nil, "ARTWORK", "GameFontNormalLarge")
  titleText:SetPoint("TOP", frame, "TOP", 0, -16)

  local close = CreateFrame("Button", nil, frame, "UIPanelCloseButton")
  close:SetPoint("TOPRIGHT", frame, "TOPRIGHT", -6, -6)

  for i, s in ipairs(SECTIONS) do
    local b = CreateFrame("Button", nil, frame, "UIPanelButtonTemplate")
    b:SetSize(NAV_W, 26)
    b:SetPoint("TOPLEFT", frame, "TOPLEFT", 18, -48 - (i - 1) * 30)
    b.fbKey = s.key
    b:SetScript("OnClick", function(self) SW:SelectSection(self.fbKey) end)
    navButtons[i] = b
  end

  scroll = CreateFrame("ScrollFrame", "FullBuffSettingsScroll", frame, "UIPanelScrollFrameTemplate")
  scroll:SetPoint("TOPLEFT", frame, "TOPLEFT", NAV_W + 28, -48)
  scroll:SetPoint("BOTTOMRIGHT", frame, "BOTTOMRIGHT", -36, 18)
  content = CreateFrame("Frame", nil, scroll)
  content:SetSize(CONTENT_W, 100)
  scroll:SetScrollChild(content)
  for _, s in ipairs(SECTIONS) do
    local sec = CreateFrame("Frame", nil, content)
    sec:SetPoint("TOPLEFT", content, "TOPLEFT", 0, 0)
    sec:SetSize(CONTENT_W, 100)
    sec:Hide()
    sections[s.key] = sec
  end

  ns.Options:BuildSections(sections)

  frame:SetScript("OnShow", function()
    refreshNav()
    SW:SyncHeight()
    ns.Options:Refresh()
  end)
  -- Esc closes the window (inserted once, after the build succeeded)
  UISpecialFrames = UISpecialFrames or {}
  local present = false
  for _, n in ipairs(UISpecialFrames) do
    if n == "FullBuffSettingsWindow" then present = true end
  end
  if not present then table.insert(UISpecialFrames, "FullBuffSettingsWindow") end
  current = "sets"
  sections.sets:Show()
  refreshNav()
  SW:SyncHeight()
end

-- Build once; on failure the half-built state is dropped and the error re-raised.
function SW:Create()
  if frame then return frame end
  local ok, err = pcall(build)
  if not ok then
    if frame and frame.Hide then pcall(frame.Hide, frame) end
    frame, scroll, content, titleText = nil, nil, nil, nil
    for k in pairs(sections) do sections[k] = nil end
    for k in pairs(navButtons) do navButtons[k] = nil end
    error(err, 0)
  end
  return frame
end

function SW:GetFrame()
  return frame
end

function SW:IsOpen()
  return frame ~= nil and frame:IsShown() == true
end

function SW:Open(key)
  self:Create()
  if key then self:SelectSection(key) end
  frame:Show()
  frame:Raise()
  return frame
end

function SW:Close()
  if frame then frame:Hide() end
end

function SW:Toggle()
  if self:IsOpen() then self:Close() else self:Open() end
end

ns.Events:On("FULLBUFF_LANGUAGE", function() SW:Refresh() end)
