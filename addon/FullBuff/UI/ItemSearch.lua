local _, ns = ...

-- Shift+click on a consumable: search the auction house for it, or link it into an
-- open chat edit box. Item data that is not cached yet is requested and retried once.
local ItemSearch = {}
ns.ItemSearch = ItemSearch

local pending = {}   -- itemId -> true while a shift-click waits for GET_ITEM_INFO_RECEIVED
local requested = {} -- itemId -> true once item data was requested (at most once per session)

local function itemIdFor(buffId)
  local b = ns.Buffs and buffId and ns.Buffs[buffId]
  return b and b.items and b.items[1] or nil
end

local function requestOnce(itemId)
  if requested[itemId] then return end
  requested[itemId] = true
  if C_Item and C_Item.RequestLoadItemDataByID then pcall(C_Item.RequestLoadItemDataByID, itemId) end
end

local function nameAndLink(itemId)
  local name, link
  if C_Item and C_Item.GetItemNameByID then name = C_Item.GetItemNameByID(itemId) end
  if GetItemInfo then
    local n, l = GetItemInfo(itemId)
    name = name or n
    link = l
  end
  if not link and C_Item and C_Item.GetItemLinkByID then link = C_Item.GetItemLinkByID(itemId) end
  return name, link
end

local function shown(f)
  return f and f.IsShown and f:IsShown()
end

local function searchAuctionator(name)
  local api = Auctionator and Auctionator.API and Auctionator.API.v1
  if not (api and api.MultiSearch) then return false end
  -- only when Auctionator's shopping tab is what the player is looking at
  local tab = AuctionatorShoppingFrame
  if not shown(tab) then return false end
  return (pcall(api.MultiSearch, "FullBuff", { name }))
end

local function searchModern(name)
  local ahf = AuctionHouseFrame
  if not shown(ahf) then return false end
  local bar = ahf.SearchBar
  if not bar then return false end
  if not shown(bar) then
    -- e.g. on the Sell tab: switch to Buy when that is possible, else fall through
    -- click the real tab so the tab strip stays in sync; SetDisplayMode only as a fallback
    local t = ahf.BuyTab
    if type(t) ~= "table" then t = _G.AuctionHouseFrameBuyTab end
    if type(t) == "table" and t.Click then
      pcall(t.Click, t)
    else
      local modes = AuctionHouseFrameDisplayMode
      if ahf.SetDisplayMode and modes and modes.Buy then pcall(ahf.SetDisplayMode, ahf, modes.Buy) end
    end
    if not shown(bar) then return false end
  end
  if bar.SearchBox and bar.SearchBox.SetText then pcall(bar.SearchBox.SetText, bar.SearchBox, name) end
  if bar.StartSearch then pcall(bar.StartSearch, bar) end
  return true
end

local function searchClassic(name)
  if not (shown(BrowseName) and shown(AuctionFrame)) then return false end
  pcall(BrowseName.SetText, BrowseName, name)
  if AuctionFrameBrowse_Search then pcall(AuctionFrameBrowse_Search) end
  return true
end

local function route(name, link)
  if searchAuctionator(name) or searchModern(name) or searchClassic(name) then return true end
  if link and ChatEdit_GetActiveWindow and ChatEdit_InsertLink and ChatEdit_GetActiveWindow() then
    pcall(ChatEdit_InsertLink, link)
    return true
  end
  return false
end

function ItemSearch:SearchBuff(buffId)
  local itemId = itemIdFor(buffId)
  if not itemId then return false end
  local name, link = nameAndLink(itemId)
  if not name then
    -- not cached: ask the client and retry once when it arrives
    pending[itemId] = true
    requestOnce(itemId)
    return false
  end
  return route(name, link)
end

-- Cached item name of the buff's first item, or nil (a load is requested when uncached).
function ItemSearch:ItemName(buffId)
  local itemId = itemIdFor(buffId)
  if not itemId then return nil end
  local name = nameAndLink(itemId)
  if not name then requestOnce(itemId) end
  return name
end

-- The item id of the buff's first item (nil for buffs without one).
function ItemSearch:ItemId(buffId)
  return itemIdFor(buffId)
end

function ItemSearch:HasItem(buffId)
  return itemIdFor(buffId) ~= nil
end

ns.Events:On("GET_ITEM_INFO_RECEIVED", function(itemId, success)
  if not pending[itemId] then return end
  pending[itemId] = nil
  if success == false then return end
  local name, link = nameAndLink(itemId)
  if name then route(name, link) end
end)
