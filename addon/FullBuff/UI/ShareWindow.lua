local _, ns = ...

-- "Share consumables": a small movable window listing the consumables of the set that
-- the popover shows (own set or a group member), with a checkbox per item and a
-- read-only multi-line edit box holding the text to copy (Ctrl+C). Nothing is sent
-- anywhere. Insecure frame, event driven only.
ns.UI = ns.UI or {}
local SW = {}
ns.UI.ShareWindow = SW

local FRAME_NAME = "FullBuffShareWindow"
local WIDTH, HEIGHT = 380, 470
local ROW_H = 24

local frame, titleText, hint, listContent, editBox, emptyText
local buttons = {}
local checks = {}
local entries = {}
local view -- nil = own set

local function db()
  ns.DB = ns.DB or {}
  return ns.DB
end

local function itemName(e)
  return (ns.ItemSearch and ns.ItemSearch:ItemName(e.buffId)) or e.name
end

local function collect(viewName)
  local list, seen = {}, {}
  local vm = ns.ViewModel:Get(viewName)
  local function add(buffId, name, checked)
    if not buffId or seen[buffId] then return end
    if not (ns.ItemSearch and ns.ItemSearch:HasItem(buffId)) then return end
    seen[buffId] = true
    list[#list + 1] = { buffId = buffId, name = name or "", checked = checked }
  end
  for _, r in ipairs(vm.list or {}) do
    if r.status ~= "UNAVAILABLE" then add(r.buffId, r.name, r.status == "MISSING") end
  end
  for _, b in ipairs(vm.burst or {}) do
    if not b.unavailable then add(b.buffId, b.name, (b.bagCount or 0) == 0) end
  end
  return list, vm
end

local function ownerName()
  if view then return view end
  return (UnitName and UnitName("player")) or ""
end

function SW:GetText()
  local lines = { string.format(ns.L.SHARE_HEADER_FMT, ownerName()) }
  for _, e in ipairs(entries) do
    if e.checked then lines[#lines + 1] = itemName(e) .. " x1" end
  end
  return table.concat(lines, "\n")
end

-- The edit box is the scroll child of its own scroll frame, so it needs an explicit
-- height: one chat-font line is about LINE_H, with a minimum of a few lines.
local LINE_H, MIN_EDIT_H = 14, 60
local function refreshText()
  if not editBox then return end
  local text = SW:GetText()
  if editBox:GetText() ~= text then
    editBox:SetText(text)
    -- SetText drops the selection: keep the text ready for Ctrl+C while the box has focus
    if editBox:HasFocus() then editBox:HighlightText() end
  end
  local _, lines = text:gsub("\n", "\n")
  editBox:SetHeight(math.max(MIN_EDIT_H, (lines + 1) * LINE_H + 8))
end

local function highlight()
  if editBox then
    editBox:SetFocus()
    editBox:HighlightText()
  end
end

local function applyLabels()
  if not frame then return end
  local L = ns.L
  titleText:SetText(L.SHARE_TITLE)
  hint:SetText(L.SHARE_COPY_HINT)
  buttons.all:SetText(L.SHARE_SELECT_ALL)
  buttons.none:SetText(L.SHARE_SELECT_NONE)
  emptyText:SetText(L.SHARE_EMPTY)
end

local function layoutList()
  for i, e in ipairs(entries) do
    local c = checks[i]
    if not c then
      c = CreateFrame("CheckButton", nil, listContent, "UICheckButtonTemplate")
      c:SetSize(24, 24)
      c.label = c:CreateFontString(nil, "OVERLAY", "GameFontHighlight")
      c.label:SetPoint("LEFT", c, "RIGHT", 2, 0)
      c.label:SetJustifyH("LEFT")
      c:SetScript("OnClick", function(self)
        local ent = entries[self.fbIndex]
        if ent then ent.checked = self:GetChecked() and true or false end
        refreshText()
      end)
      checks[i] = c
    end
    c.fbIndex = i
    c:ClearAllPoints()
    c:SetPoint("TOPLEFT", listContent, "TOPLEFT", 0, -(i - 1) * ROW_H)
    c:SetChecked(e.checked)
    c.label:SetText(itemName(e))
    c:Show()
  end
  for i = #entries + 1, #checks do checks[i]:Hide() end
  emptyText:SetShown(#entries == 0)
  listContent:SetHeight(math.max(1, #entries * ROW_H))
end

local function refreshAll()
  layoutList()
  refreshText()
end

local function setAll(v)
  for _, e in ipairs(entries) do e.checked = v end
  refreshAll()
end

-- Re-read the entries of the current view (the data changed while the window is open),
-- keeping the user's checkbox choice for entries that still exist.
local function recollect()
  local old = {}
  for _, e in ipairs(entries) do old[e.buffId] = e.checked end
  local list = collect(view)
  for _, e in ipairs(list) do
    if old[e.buffId] ~= nil then e.checked = old[e.buffId] end
  end
  entries = list
  refreshAll()
end

function SW:SetChecked(buffId, v)
  for _, e in ipairs(entries) do
    if e.buffId == buffId then e.checked = v and true or false end
  end
  refreshAll()
end

local function create()
  frame = CreateFrame("Frame", FRAME_NAME, UIParent, "BackdropTemplate")
  frame:SetSize(WIDTH, HEIGHT)
  frame:SetFrameStrata("DIALOG")
  frame:SetClampedToScreen(true)
  frame:SetMovable(true)
  frame:EnableMouse(true)
  frame:RegisterForDrag("LeftButton")
  frame:SetBackdrop({
    bgFile = "Interface\\DialogFrame\\UI-DialogBox-Background",
    edgeFile = "Interface\\DialogFrame\\UI-DialogBox-Border",
    tile = true, tileSize = 32, edgeSize = 24,
    insets = { left = 6, right = 6, top = 6, bottom = 6 },
  })
  frame:SetScript("OnDragStart", function(self) self:StartMoving() end)
  frame:SetScript("OnDragStop", function(self)
    self:StopMovingOrSizing()
    local point, _, relPoint, x, y = self:GetPoint()
    db().shareWindow = { point = point, relPoint = relPoint, x = x, y = y }
  end)
  -- a frame needs an anchor to be drawn: saved position, else screen centre
  local pos = db().shareWindow
  frame:ClearAllPoints()
  if type(pos) == "table" and type(pos.x) == "number" and type(pos.y) == "number" then
    frame:SetPoint(pos.point or "CENTER", UIParent, pos.relPoint or pos.point or "CENTER", pos.x, pos.y)
  else
    frame:SetPoint("CENTER", UIParent, "CENTER", 0, 0)
  end
  frame:Hide()

  titleText = frame:CreateFontString(nil, "OVERLAY", "GameFontNormalLarge")
  titleText:SetPoint("TOPLEFT", 16, -14)
  local close = CreateFrame("Button", nil, frame, "UIPanelCloseButton")
  close:SetPoint("TOPRIGHT", -2, -2)
  close:SetScript("OnClick", function() frame:Hide() end)

  buttons.all = CreateFrame("Button", nil, frame, "UIPanelButtonTemplate")
  buttons.all:SetSize(120, 22)
  buttons.all:SetPoint("TOPLEFT", 16, -44)
  buttons.all:SetScript("OnClick", function() setAll(true) end)
  buttons.none = CreateFrame("Button", nil, frame, "UIPanelButtonTemplate")
  buttons.none:SetSize(120, 22)
  buttons.none:SetPoint("LEFT", buttons.all, "RIGHT", 6, 0)
  buttons.none:SetScript("OnClick", function() setAll(false) end)

  local scroll = CreateFrame("ScrollFrame", nil, frame, "UIPanelScrollFrameTemplate")
  scroll:SetPoint("TOPLEFT", 16, -74)
  scroll:SetPoint("TOPRIGHT", -34, -74)
  scroll:SetHeight(190)
  listContent = CreateFrame("Frame", nil, scroll)
  listContent:SetSize(WIDTH - 60, 1)
  scroll:SetScrollChild(listContent)
  emptyText = listContent:CreateFontString(nil, "OVERLAY", "GameFontDisable")
  emptyText:SetPoint("TOPLEFT", 4, -4)

  hint = frame:CreateFontString(nil, "OVERLAY", "GameFontNormalSmall")
  hint:SetPoint("TOPLEFT", scroll, "BOTTOMLEFT", 0, -10)

  local tscroll = CreateFrame("ScrollFrame", nil, frame, "UIPanelScrollFrameTemplate")
  tscroll:SetPoint("TOPLEFT", scroll, "BOTTOMLEFT", 0, -30)
  tscroll:SetPoint("BOTTOMRIGHT", -34, 16)
  editBox = CreateFrame("EditBox", nil, tscroll)
  editBox:SetMultiLine(true)
  editBox:SetAutoFocus(false)
  editBox:SetFontObject("ChatFontNormal")
  editBox:SetWidth(WIDTH - 70)
  editBox:SetScript("OnEscapePressed", function(self)
    self:ClearFocus()
    frame:Hide()
  end)
  editBox:SetScript("OnEditFocusGained", function(self) self:HighlightText() end)
  -- the text is only for copying: typed changes are reverted
  editBox:SetScript("OnTextChanged", function(self, userInput)
    if userInput then self:SetText(SW:GetText()) end
  end)
  tscroll:SetScrollChild(editBox)

  frame:SetScript("OnShow", function()
    refreshAll()
    highlight()
  end)

  local registered = false
  for _, n in ipairs(UISpecialFrames) do
    if n == FRAME_NAME then registered = true end
  end
  if not registered then table.insert(UISpecialFrames, FRAME_NAME) end
  applyLabels()
end

-- Open for the set the popover shows: nil = own set, else a group member's name.
function SW:Open(viewName)
  if not frame then create() end
  view = viewName
  entries = collect(viewName)
  applyLabels()
  if frame:IsShown() then
    refreshAll()
    highlight()
  else
    frame:Show() -- OnShow lays out and highlights
  end
end

function SW:Close() if frame then frame:Hide() end end
function SW:IsOpen() return frame ~= nil and frame:IsShown() end
function SW:GetFrame() return frame end
function SW:GetEditBox() return editBox end
function SW:GetHint() return hint end
function SW:GetEntries() return entries end
function SW:GetChecks() return checks end
function SW:GetButton(k) return buttons[k] end
function SW:GetView() return view end

ns.Events:On("GET_ITEM_INFO_RECEIVED", function(itemId)
  if not SW:IsOpen() then return end
  for _, e in ipairs(entries) do
    if ns.ItemSearch and ns.ItemSearch:ItemId(e.buffId) == itemId then
      refreshAll()
      return
    end
  end
end)
for _, ev in ipairs({ "FULLBUFF_GROUP", "FULLBUFF_SET", "FULLBUFF_STATE", "FULLBUFF_BAGS" }) do
  ns.Events:On(ev, function()
    if SW:IsOpen() then recollect() end
  end)
end
ns.Events:On("FULLBUFF_LANGUAGE", function()
  if frame then
    applyLabels()
    if frame:IsShown() then refreshAll() end
  end
end)
