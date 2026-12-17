local _, ns = ...

-- Group addon-message protocol. No UI here.
--   single:  v1|<type>|<payload>
--   chunked: v1|<type>|<id>:<seq>/<total>|<part>   (id: per-sender counter 1-999)
-- Only the first two separators are structural, so a payload may contain "|".
local Comm = { lastError = nil, handlers = {}, partials = {}, nextId = 0 }
ns.Comm = Comm

local PREFIX = "FullBuff"
local VERSION = "v1"
local MAX = 255
local TTL = 30
local MAX_PARTIALS = 8
local CHANNELS = { PARTY = true, RAID = true, INSTANCE_CHAT = true }
Comm.PREFIX = PREFIX

do
  local ok, err = pcall(C_ChatInfo.RegisterAddonMessagePrefix, PREFIX)
  if not ok then Comm.lastError = tostring(err) end
end

-- Canonical player name (Ambiguate "none"): the realm part is dropped only for
-- same-realm names; other-realm names keep "-Realm". Roster names must go through this
-- too, so that they compare equal to normalized senders.
function Comm.Normalize(name)
  if type(name) ~= "string" then return name end
  if Ambiguate then
    local ok, short = pcall(Ambiguate, name, "none")
    if ok and type(short) == "string" then return short end
  end
  return (name:match("^([^%-]+)")) or name
end

function Comm:On(msgType, fn)
  local list = self.handlers[msgType]
  if not list then
    list = {}
    self.handlers[msgType] = list
  end
  list[#list + 1] = fn
end

-- Returns the addon-message channel for the current group, or nil when solo.
function Comm.Channel()
  local inst = LE_PARTY_CATEGORY_INSTANCE or 2
  if IsInGroup(inst) then return "INSTANCE_CHAT" end
  if IsInRaid() then return "RAID" end
  if IsInGroup() then return "PARTY" end
  return nil
end

local function transmit(msg, channel)
  local ok, res = pcall(C_ChatInfo.SendAddonMessage, PREFIX, msg, channel)
  if not ok then
    Comm.lastError = tostring(res)
    return false
  end
  -- Newer clients return an enum; 0 is Success. Older ones return nothing/true.
  if res ~= nil and res ~= true and res ~= 0 then
    Comm.lastError = "SendAddonMessage result " .. tostring(res)
    return false
  end
  return true
end

local CHUNK_LIKE = "^%d+:%d+/%d+|"

-- Sends one logical message, chunking when it exceeds 255 bytes.
-- Returns true when every part was handed to the client.
function Comm:Send(msgType, payload)
  if type(msgType) ~= "string" or msgType == "" or msgType:find("|", 1, true) then
    self.lastError = "invalid message type"
    return false
  end
  if type(payload) ~= "string" then
    self.lastError = "payload must be a string"
    return false
  end
  local channel = Comm.Channel()
  if not channel then return false end
  local single = VERSION .. "|" .. msgType .. "|" .. payload
  -- A payload that looks like a chunk marker must go out chunked to stay unambiguous.
  if #single <= MAX and not payload:find(CHUNK_LIKE) then
    return transmit(single, channel)
  end
  self.nextId = self.nextId % 999 + 1
  local id = self.nextId
  -- "nnn:nnn/nnn" reserves room for three digits per number.
  local room = MAX - #(VERSION .. "|" .. msgType .. "|" .. "nnn:nnn/nnn" .. "|")
  local total = math.max(1, math.ceil(#payload / room))
  if total > 999 then
    self.lastError = "payload too large"
    return false
  end
  for i = 1, total do
    local part = payload:sub((i - 1) * room + 1, i * room)
    local msg = ("%s|%s|%d:%d/%d|%s"):format(VERSION, msgType, id, i, total, part)
    if not transmit(msg, channel) then return false end
  end
  return true
end

-- Receive -------------------------------------------------------------

local function dispatch(msgType, sender, payload)
  local list = Comm.handlers[msgType]
  if not list then return end
  for i = 1, #list do
    local ok, err = pcall(list[i], sender, payload)
    if not ok then geterrorhandler()(err) end
  end
end

-- Drop expired partials; keep at most MAX_PARTIALS - 1 for `sender` so one can be added.
local function prunePartials(sender, now)
  local mine, oldest, oldestKey = 0, nil, nil
  for key, p in pairs(Comm.partials) do
    if now - p.t0 > TTL then
      Comm.partials[key] = nil
    elseif p.sender == sender then
      mine = mine + 1
      if not oldest or p.t0 < oldest then oldest, oldestKey = p.t0, key end
    end
  end
  if mine >= MAX_PARTIALS then Comm.partials[oldestKey] = nil end
end

local function onAddonMessage(prefix, text, channel, sender)
  if Comm.IsSecretAny(prefix, text, channel, sender) then return end
  if prefix ~= PREFIX or type(text) ~= "string" or type(sender) ~= "string" then return end
  if not CHANNELS[channel] then return end
  sender = Comm.Normalize(sender)
  if sender == "" or sender == Comm.Normalize(UnitName("player")) then return end

  local ver, msgType, rest = text:match("^([^|]*)|([^|]+)|(.*)$")
  if ver ~= VERSION or not Comm.handlers[msgType] then return end

  local id, seq, total, part = rest:match("^(%d+):(%d+)/(%d+)|(.*)$")
  if not id then
    dispatch(msgType, sender, rest)
    return
  end
  seq, total = tonumber(seq), tonumber(total)
  if total < 1 or total > 999 or seq < 1 or seq > total then return end

  local now = GetTime()
  local key = sender .. "\0" .. msgType .. "\0" .. id
  local p = Comm.partials[key]
  if p and (now - p.t0 > TTL or p.total ~= total) then
    Comm.partials[key] = nil
    p = nil
  end
  if not p then
    prunePartials(sender, now)
    p = { sender = sender, total = total, parts = {}, count = 0, t0 = now }
    Comm.partials[key] = p
  end
  if not p.parts[seq] then p.count = p.count + 1 end
  p.parts[seq] = part
  if p.count == total then
    Comm.partials[key] = nil
    dispatch(msgType, sender, table.concat(p.parts, "", 1, total))
  end
end

function Comm.IsSecretAny(...)
  for i = 1, select("#", ...) do
    if ns.Compat.IsSecret((select(i, ...))) then return true end
  end
  return false
end

ns.Events:On("CHAT_MSG_ADDON", onAddonMessage)

-- SET payload ----------------------------------------------------------
-- class,spec,level,name;id:status:bag,...;id:bag,...
local ESC = { ["%"] = "%25", ["|"] = "%7C", [";"] = "%3B", [","] = "%2C", [":"] = "%3A" }

local function esc(s) return (tostring(s):gsub("[%%|;,:]", ESC)) end
local function unesc(s)
  return (s:gsub("%%(%x%x)", function(h) return string.char(tonumber(h, 16)) end))
end

function Comm.Encode(set)
  local rows, burst = {}, {}
  for i, r in ipairs(set.rows or {}) do
    rows[i] = ("%d:%s:%d"):format(r.id, r.status, r.bag or 0)
  end
  for i, b in ipairs(set.burst or {}) do
    burst[i] = ("%d:%d"):format(b.id, b.bag or 0)
  end
  return ("%s,%s,%d,%s;%s;%s"):format(esc(set.class or ""), esc(set.spec or ""),
    set.level or 0, esc(set.name or ""), table.concat(rows, ","), table.concat(burst, ","))
end

-- Returns { class, spec, level, name, rows = {{id,status,bag}}, burst = {{id,bag}} }
-- or nil when the payload is malformed.
function Comm.Decode(str)
  if type(str) ~= "string" then return nil end
  local head, rowStr, burstStr = str:match("^([^;]*);([^;]*);([^;]*)$")
  if not head then return nil end
  local class, spec, level, name = head:match("^([^,]*),([^,]*),(%d+),([^,]*)$")
  if not class then return nil end
  local set = { class = unesc(class), spec = unesc(spec), level = tonumber(level),
                name = unesc(name), rows = {}, burst = {} }
  if rowStr ~= "" then
    for item in rowStr:gmatch("[^,]+") do
      local id, status, bag = item:match("^(%d+):([AMU]):(%d+)$")
      if not id then return nil end
      set.rows[#set.rows + 1] = { id = tonumber(id), status = status, bag = tonumber(bag) }
    end
  end
  if burstStr ~= "" then
    for item in burstStr:gmatch("[^,]+") do
      local id, bag = item:match("^(%d+):(%d+)$")
      if not id then return nil end
      set.burst[#set.burst + 1] = { id = tonumber(id), bag = tonumber(bag) }
    end
  end
  return set
end
