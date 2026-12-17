local addonName, ns = ...

-- Group sets: who in the group runs FullBuff and what their buff set looks like.
-- Talks through ns.Comm (HELLO / REQ / SET). Members are read-only views; their rows
-- are rebuilt locally from the received buff ids in the shape SetTracker produces.
-- Pull model (no O(N^2) traffic in a raid): HELLO only when the roster changes (jittered),
-- SET only when a viewer asked (REQ), plus change-pushes while a viewer is "watching" us
-- (a REQ within the last WATCH_TTL seconds).
local GroupSets = { users = {}, watchers = {}, lastSent = nil, pushPending = false,
                    lastHello = nil, lastReq = {}, rosterKey = nil, rosterSet = nil }
ns.GroupSets = GroupSets

-- Random jitter in [0, max]; replace in tests for determinism.
function GroupSets.Rand(max) return math.random() * max end

local HELLO_DELAY = 2
local PUSH_DELAY = 5
local HELLO_JITTER, PUSH_JITTER = 3, 2
local HELLO_REPLY_GAP = 30
local WATCH_TTL = 300
local REQ_GAP = 10
local REWATCH = 60
local MAX_ROWS, MAX_BURST = 64, 32
local CLASSES = { WARRIOR = true, PALADIN = true, HUNTER = true, ROGUE = true, PRIEST = true,
  SHAMAN = true, MAGE = true, WARLOCK = true, DRUID = true, DEATHKNIGHT = true, MONK = true,
  DEMONHUNTER = true, EVOKER = true }
local MIN_INTERVAL = 10
local STATUS = { A = "ACTIVE", M = "MISSING", U = "UNAVAILABLE" }
local STATUS_RANK = { ACTIVE = 1, MISSING = 2, UNAVAILABLE = 3 }
local SHORT = { ACTIVE = "A", MISSING = "M", UNAVAILABLE = "U" }

local function me() return ns.Comm.Normalize((UnitName("player"))) end

local function version()
  local f = (C_AddOns and C_AddOns.GetAddOnMetadata) or GetAddOnMetadata
  if f then
    local ok, v = pcall(f, addonName, "Version")
    if ok and type(v) == "string" and v ~= "" then return (v:gsub("[|]", "")) end
  end
  return "?"
end

-- Roster -----------------------------------------------------------------

local function inGroup() return ns.Comm.Channel() ~= nil end

-- "Name" or "Name-Realm" of a unit (nil when unreadable).
local function unitFullName(unit)
  if GetUnitName then
    local ok, n = pcall(GetUnitName, unit, true)
    if ok and type(n) == "string" and n ~= "" then return n end
  end
  local n, realm = UnitName(unit)
  if type(n) ~= "string" then return nil end
  if type(realm) == "string" and realm ~= "" then return n .. "-" .. realm end
  return n
end

-- Other group members, cached per GROUP_ROSTER_UPDATE / PLAYER_ENTERING_WORLD.
local function readRoster()
  local set = {}
  if not inGroup() then return set end
  local mine = me()
  local n = GetNumGroupMembers and GetNumGroupMembers() or 0
  local raid = IsInRaid()
  local prefix = raid and "raid" or "party"
  local last = raid and n or (n - 1)
  for i = 1, last do
    local name = unitFullName(prefix .. i)
    if name and name ~= "" then
      -- same normalization as incoming senders (Comm.Normalize), so the names agree
      name = ns.Comm.Normalize(name)
      local base = name:match("^[^%-]+")
      if name ~= mine and base ~= "Unknown" and base ~= UNKNOWNOBJECT then set[name] = true end
    end
  end
  return set
end

local function rosterKey(set)
  local names = {}
  for name in pairs(set) do names[#names + 1] = name end
  table.sort(names)
  return table.concat(names, "\n")
end

local function roster()
  if not GroupSets.rosterSet then
    GroupSets.rosterSet = readRoster() -- rosterKey stays nil until the first roster event
  end
  return GroupSets.rosterSet
end

local lastReread
-- Is `name` a group member? An unknown name re-reads the roster once (throttled) before
-- giving up: a message can arrive before GROUP_ROSTER_UPDATE was processed.
local function inRoster(name)
  if roster()[name] == true then return true end
  local now = GetTime()
  if lastReread and now - lastReread < 1 then return false end
  lastReread = now
  GroupSets.rosterSet = readRoster()
  return GroupSets.rosterSet[name] == true
end

local function changed() ns.Events:Fire("FULLBUFF_GROUP") end

-- Own data ---------------------------------------------------------------

-- Encoded SET payload for the active set, or nil when there is no active set.
function GroupSets:BuildOwn()
  local _, set = ns.Sets:Active()
  if not set then return nil end
  local state = ns.PlayerState:Get()
  local catalog = ns.Catalog:Build(state)
  local tracked = ns.SetTracker:Evaluate(state, catalog, set)
  local rows, burst = {}, {}
  for _, r in ipairs(tracked.rows) do
    if type(r.buffId) == "number" then
      rows[#rows + 1] = { id = r.buffId, status = SHORT[r.status] or "U", bag = r.bagCount or 0 }
    end
  end
  for _, b in ipairs(tracked.burst) do
    if type(b.buffId) == "number" then burst[#burst + 1] = { id = b.buffId, bag = b.bagCount or 0 } end
  end
  return ns.Comm.Encode({
    class = state.class, spec = state.spec or 0, level = state.level or 0,
    name = set.name or "", rows = rows, burst = burst,
  })
end

function GroupSets:BuildEmpty()
  local ok, payload = pcall(function()
    local state = ns.PlayerState:Get()
    return ns.Comm.Encode({ class = state.class, spec = state.spec or 0, level = state.level or 0,
      name = "", rows = {}, burst = {} })
  end)
  return ok and payload or nil
end

local function sendSet()
  if GroupSets.pushPending then return end -- the pending send will carry fresh data
  local now = GetTime()
  if GroupSets.lastSent and now - GroupSets.lastSent < MIN_INTERVAL then
    GroupSets.pushPending = true
    C_Timer.After(MIN_INTERVAL - (now - GroupSets.lastSent), function()
      GroupSets.pushPending = false
      sendSet()
    end)
    return
  end
  if not inGroup() then return end
  local ok, payload = pcall(GroupSets.BuildOwn, GroupSets)
  if not ok then
    ns.Comm.lastError = tostring(payload)
    return
  end
  -- no active set: answer with an empty SET so viewers show "no set" instead of waiting
  payload = payload or GroupSets:BuildEmpty()
  if not payload then return end
  GroupSets.lastSent = now
  ns.Comm:Send("SET", payload)
end

local function hasWatcher()
  local now = GetTime()
  for name, t in pairs(GroupSets.watchers) do
    if now - t <= WATCH_TTL then return true end
    GroupSets.watchers[name] = nil
  end
  return false
end

-- Change-push: only while some member recently asked for our set.
local function schedulePush()
  if not inGroup() or not hasWatcher() then return end
  ns.Events:Debounce("FULLBUFF_GROUPSETS_PUSH", PUSH_DELAY + GroupSets.Rand(PUSH_JITTER), sendSet)
end

local function scheduleHello()
  if not inGroup() then return end
  ns.Events:Debounce("FULLBUFF_GROUPSETS_HELLO", HELLO_DELAY + GroupSets.Rand(HELLO_JITTER), function()
    if not inGroup() then return end
    GroupSets.lastHello = GetTime()
    ns.Comm:Send("HELLO", version())
  end)
end

-- Answer a newcomer's HELLO, unless we announced ourselves recently.
local function replyHello()
  local last = GroupSets.lastHello
  if last and GetTime() - last < HELLO_REPLY_GAP then return end
  scheduleHello()
end

-- Member data ------------------------------------------------------------

local function slotLabel(slot)
  local n = slot and ns.Slots and ns.Slots[slot] and ns.Slots[slot].name
  if not n then return slot and tostring(slot) or "" end
  local lang = ns.GetLanguage and ns.GetLanguage() or "en"
  return n[lang] or n.en or tostring(slot)
end

local function iconFor(buff)
  local ranks = buff and buff.ranks
  local last = ranks and ranks[#ranks]
  return ns.ViewModel.IconFor(last and last.spell)
end

-- Remove UI escape sequences (colors, textures, hyperlinks, ...) from received text.
local function clean(text, max)
  text = text:gsub("|c%x%x%x%x%x%x%x%x", ""):gsub("|T.-|t", ""):gsub("|H.-|h", "")
    :gsub("|K.-|k", ""):gsub("|A.-|a", ""):gsub("|", "")
  return (text:sub(1, max or 64))
end

local function clamp(n, lo, hi)
  n = tonumber(n)
  if not n then return nil end
  return math.max(lo, math.min(hi, n))
end

-- decoded SET -> data in the SetTracker row shape
local function build(dec)
  local buffs = ns.Buffs or {}
  local slots = ns.Slots or {}
  local rows, missing, unavailable = {}, 0, 0
  for k, r in ipairs(dec.rows) do
    if k > MAX_ROWS then break end
    local buff = buffs[r.id]
    local status = buff and STATUS[r.status] or "UNAVAILABLE"
    if status == "MISSING" then missing = missing + 1 end
    if status == "UNAVAILABLE" then unavailable = unavailable + 1 end
    rows[#rows + 1] = {
      slot = buff and buff.excl, slotName = slotLabel(buff and buff.excl), buffId = r.id,
      name = buff and buff.name or ("#" .. r.id),
      icon = iconFor(buff),
      -- base fx: the rank is not transmitted
      valueText = (buff and status ~= "UNAVAILABLE") and ns.ViewModel.FormatFx(buff.fx) or "",
      status = status, bagCount = clamp(r.bag, 0, 9999) or 0,
    }
  end
  table.sort(rows, function(a, b)
    if a.status ~= b.status then return STATUS_RANK[a.status] < STATUS_RANK[b.status] end
    local oa = slots[a.slot] and slots[a.slot].order or math.huge
    local ob = slots[b.slot] and slots[b.slot].order or math.huge
    if oa ~= ob then return oa < ob end
    if a.name ~= b.name then return a.name < b.name end
    return a.buffId < b.buffId
  end)
  local burst = {}
  for k, b in ipairs(dec.burst) do
    if k > MAX_BURST then break end
    local buff = buffs[b.id]
    local bag = clamp(b.bag, 0, 9999)
    if buff and bag == 0 then missing = missing + 1 end
    burst[#burst + 1] = {
      buffId = b.id, name = buff and buff.name or ("#" .. b.id), icon = iconFor(buff),
      bagCount = bag, unavailable = (not buff) or nil,
    }
  end
  return rows, burst, missing, unavailable
end

local function touch(name, version_)
  local u = GroupSets.users[name]
  local new = not u
  if new then
    u = {}
    GroupSets.users[name] = u
  end
  u.lastSeen = GetTime()
  if version_ then u.version = version_ end
  return u, new
end

-- Records a group member as a FullBuff user; answers a newcomer with our own HELLO.
local function register(sender, version_)
  local u, new = touch(sender, version_)
  if new then
    replyHello()
    changed()
  end
  return u
end

local function onHello(sender, payload)
  if not inRoster(sender) then return end
  local v = clean(payload, 16)
  register(sender, v ~= "" and v or "?")
end

local function onSet(sender, payload)
  if not inRoster(sender) then return end
  local dec = ns.Comm.Decode(payload)
  if not dec then return end
  local u, new = touch(sender)
  local rows, burst, missing, unavailable = build(dec)
  u.data = {
    class = CLASSES[dec.class] and dec.class or nil, spec = (function(n) return n and n >= 1 and n <= 3 and math.floor(n) == n and n or nil end)(tonumber(dec.spec)),
    level = clamp(dec.level, 0, 255), setName = clean(dec.name),
    rows = rows, burst = burst, missingCount = missing, unavailableCount = unavailable,
    updatedAt = GetTime(),
  }
  u.data.noSet = (u.data.setName == "" and #rows == 0 and #burst == 0) or nil
  if new then replyHello() end
  changed()
end

local function onReq(sender, payload)
  if not inRoster(sender) then return end
  register(sender)
  if ns.Comm.Normalize(payload) ~= me() then return end
  GroupSets.watchers[sender] = GetTime()
  sendSet()
end

ns.Comm:On("HELLO", onHello)
ns.Comm:On("SET", onSet)
ns.Comm:On("REQ", onReq)

-- API --------------------------------------------------------------------

-- FullBuff users in the current group, sorted by name.
function GroupSets:Members()
  local list = {}
  for name, u in pairs(self.users) do
    list[#list + 1] = {
      name = name, class = u.data and u.data.class or nil, version = u.version,
      hasData = u.data ~= nil, updatedAt = u.data and u.data.updatedAt or nil,
    }
  end
  table.sort(list, function(a, b) return a.name < b.name end)
  return list
end

-- Other group members as a set { [name] = true } (with or without FullBuff).
function GroupSets:Roster() return roster() end

function GroupSets:Get(name)
  local u = self.users[ns.Comm.Normalize(name)]
  return u and u.data or nil
end

-- Asks `name` to send their set now (only that player answers).
-- At most one REQ per REQ_GAP seconds per target.
function GroupSets:Request(name)
  if type(name) ~= "string" or name == "" then return false end
  name = ns.Comm.Normalize(name)
  local now = GetTime()
  local last = self.lastReq[name]
  if last and now - last < REQ_GAP then return false end
  self.lastReq[name] = now
  return ns.Comm:Send("REQ", name)
end

-- Start viewing `name`: request now and re-request every REWATCH seconds (timer, no
-- OnUpdate) so the target keeps pushing changes. Unwatch() stops it.
function GroupSets:Watch(name)
  if type(name) ~= "string" or name == "" then return end
  name = ns.Comm.Normalize(name)
  self.watching = name
  self.watchToken = (self.watchToken or 0) + 1
  local token = self.watchToken
  self:Request(name)
  local function tick()
    if GroupSets.watchToken ~= token or GroupSets.watching ~= name then return end
    GroupSets:Request(name)
    C_Timer.After(REWATCH, tick)
  end
  C_Timer.After(REWATCH, tick)
end

function GroupSets:Unwatch()
  self.watching = nil
  self.watchToken = (self.watchToken or 0) + 1
end

-- For /fullbuff debug: { {name, version, lastSeen} } sorted by name.
function GroupSets:Users()
  local list = {}
  for name, u in pairs(self.users) do
    list[#list + 1] = { name = name, version = u.version, lastSeen = u.lastSeen }
  end
  table.sort(list, function(a, b) return a.name < b.name end)
  return list
end

-- Events -----------------------------------------------------------------

-- Re-read the roster; drop departed members; HELLO only when the member set changed.
local function onRoster()
  local prevKey = GroupSets.rosterKey
  GroupSets.rosterSet = readRoster()
  GroupSets.rosterKey = rosterKey(GroupSets.rosterSet)
  local present, any = GroupSets.rosterSet, false
  for name in pairs(GroupSets.users) do
    if not present[name] then
      GroupSets.users[name] = nil
      any = true
    end
  end
  for name in pairs(GroupSets.watchers) do
    if not present[name] then GroupSets.watchers[name] = nil end
  end
  -- the View control also depends on non-FullBuff members, so a key change counts too
  if any or (prevKey or "") ~= GroupSets.rosterKey then changed() end
  if GroupSets.rosterKey ~= prevKey then scheduleHello() end
end

ns.Events:On("GROUP_ROSTER_UPDATE", onRoster)
ns.Events:On("PLAYER_ENTERING_WORLD", onRoster)
ns.Events:On("FULLBUFF_SET", schedulePush)
ns.Events:On("FULLBUFF_STATE", schedulePush)
ns.Events:On("FULLBUFF_BAGS", schedulePush)
