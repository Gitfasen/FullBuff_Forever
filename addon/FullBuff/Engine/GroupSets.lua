local _, ns = ...

-- Group sets: who in the group runs FullBuff and what their buff set looks like.
-- Talks through ns.Comm (HELLO / REQ / SET). Members are read-only views; their rows
-- are rebuilt locally from the received buff ids in the shape SetTracker produces.
local GroupSets = { users = {}, lastSent = nil, pushPending = false }
ns.GroupSets = GroupSets

local HELLO_DELAY = 2
local PUSH_DELAY = 5
local MIN_INTERVAL = 10
local STATUS = { A = "ACTIVE", M = "MISSING", U = "UNAVAILABLE" }
local STATUS_RANK = { ACTIVE = 1, MISSING = 2, UNAVAILABLE = 3 }
local SHORT = { ACTIVE = "A", MISSING = "M", UNAVAILABLE = "U" }

local function me() return ns.Comm.Normalize((UnitName("player"))) end

local function version()
  local f = (C_AddOns and C_AddOns.GetAddOnMetadata) or GetAddOnMetadata
  if f then
    local ok, v = pcall(f, "FullBuff_Forever", "Version")
    if ok and type(v) == "string" and v ~= "" then return (v:gsub("[|]", "")) end
  end
  return "?"
end

-- Roster -----------------------------------------------------------------

local function inGroup() return ns.Comm.Channel() ~= nil end

-- name -> true for the other members of the current group.
local function roster()
  local set = {}
  if not inGroup() then return set end
  local mine = me()
  local n = GetNumGroupMembers and GetNumGroupMembers() or 0
  local raid = IsInRaid()
  local prefix = raid and "raid" or "party"
  local last = raid and n or (n - 1)
  for i = 1, last do
    local name = UnitName(prefix .. i)
    if name then
      name = ns.Comm.Normalize(name)
      if name ~= mine then set[name] = true end
    end
  end
  return set
end

local function inRoster(name)
  return roster()[name] == true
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
  if not payload then return end
  GroupSets.lastSent = now
  ns.Comm:Send("SET", payload)
end

local function hasOtherUsers()
  for _ in pairs(GroupSets.users) do return true end
  return false
end

local function schedulePush()
  if not inGroup() or not hasOtherUsers() then return end
  ns.Events:Debounce("FULLBUFF_GROUPSETS_PUSH", PUSH_DELAY, sendSet)
end

local function scheduleHello()
  if not inGroup() then return end
  ns.Events:Debounce("FULLBUFF_GROUPSETS_HELLO", HELLO_DELAY, function()
    if inGroup() then ns.Comm:Send("HELLO", version()) end
  end)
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

-- decoded SET -> data in the SetTracker row shape
local function build(dec)
  local buffs = ns.Buffs or {}
  local slots = ns.Slots or {}
  local rows, missing = {}, 0
  for _, r in ipairs(dec.rows) do
    local buff = buffs[r.id]
    local status = buff and STATUS[r.status] or "UNAVAILABLE"
    if status == "MISSING" then missing = missing + 1 end
    rows[#rows + 1] = {
      slot = buff and buff.excl, slotName = slotLabel(buff and buff.excl), buffId = r.id,
      name = buff and buff.name or ("#" .. r.id),
      icon = iconFor(buff),
      valueText = (buff and status ~= "UNAVAILABLE") and ns.ViewModel.FormatFx(buff.fx) or "",
      status = status, bagCount = r.bag or 0,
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
  for _, b in ipairs(dec.burst) do
    local buff = buffs[b.id]
    if buff and b.bag == 0 then missing = missing + 1 end
    burst[#burst + 1] = {
      buffId = b.id, name = buff and buff.name or ("#" .. b.id), icon = iconFor(buff),
      bagCount = b.bag, unavailable = (not buff) or nil,
    }
  end
  return rows, burst, missing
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

local function onHello(sender, payload)
  if not inRoster(sender) then return end
  local u, new = touch(sender, payload ~= "" and payload or "?")
  if new then
    scheduleHello() -- let the newcomer learn about us
    schedulePush()
    changed()
  end
end

local function onSet(sender, payload)
  if not inRoster(sender) then return end
  local dec = ns.Comm.Decode(payload)
  if not dec then return end
  local u, new = touch(sender)
  local rows, burst, missing = build(dec)
  u.data = {
    class = dec.class, spec = tonumber(dec.spec) or dec.spec, level = dec.level, setName = dec.name,
    rows = rows, burst = burst, missingCount = missing, updatedAt = GetTime(),
  }
  if new then
    scheduleHello()
    schedulePush()
  end
  changed()
end

local function onReq(sender, payload)
  if not inRoster(sender) then return end
  touch(sender)
  if ns.Comm.Normalize(payload) ~= me() then return end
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

function GroupSets:Get(name)
  local u = self.users[ns.Comm.Normalize(name)]
  return u and u.data or nil
end

-- Asks `name` to send their set now (only that player answers).
function GroupSets:Request(name)
  if type(name) ~= "string" or name == "" then return false end
  return ns.Comm:Send("REQ", (ns.Comm.Normalize(name)))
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

local function prune()
  local present = roster()
  local any = false
  for name in pairs(GroupSets.users) do
    if not present[name] then
      GroupSets.users[name] = nil
      any = true
    end
  end
  if any then changed() end
end

local function onRoster()
  prune()
  scheduleHello()
end

ns.Events:On("GROUP_ROSTER_UPDATE", onRoster)
ns.Events:On("PLAYER_ENTERING_WORLD", onRoster)
ns.Events:On("FULLBUFF_SET", schedulePush)
ns.Events:On("FULLBUFF_STATE", schedulePush)
ns.Events:On("FULLBUFF_BAGS", schedulePush)
