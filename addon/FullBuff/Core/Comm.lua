local _, ns = ...

-- Group addon-message protocol. No UI here.
--   single:  v1|<type>|<payload>
--   chunked: v1|<type>|<seq>/<total>|<part>
-- Payloads must not contain "|" (Encode escapes it for SET).
local Comm = { lastError = nil, handlers = {}, partials = {} }
ns.Comm = Comm

local PREFIX = "FullBuff"
local VERSION = "v1"
local MAX = 255
Comm.PREFIX = PREFIX

pcall(C_ChatInfo.RegisterAddonMessagePrefix, PREFIX)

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
  local home = LE_PARTY_CATEGORY_HOME or 1
  local inst = LE_PARTY_CATEGORY_INSTANCE or 2
  if IsInRaid(inst) and IsInGroup(inst) then return "INSTANCE_CHAT" end
  if IsInRaid() then return "RAID" end
  if IsInGroup(home) then return "PARTY" end
  if IsInGroup(inst) then return "INSTANCE_CHAT" end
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

-- Sends one logical message, chunking when it exceeds 255 bytes.
-- Returns true when every part was handed to the client.
function Comm:Send(msgType, payload)
  payload = payload or ""
  local channel = Comm.Channel()
  if not channel then return false end
  local single = VERSION .. "|" .. msgType .. "|" .. payload
  if #single <= MAX then
    return transmit(single, channel)
  end
  -- "nnn/nnn" reserves room for up to three digits on each side.
  local room = MAX - #(VERSION .. "|" .. msgType .. "|" .. "nnn/nnn" .. "|")
  local total = math.ceil(#payload / room)
  for i = 1, total do
    local part = payload:sub((i - 1) * room + 1, i * room)
    local msg = ("%s|%s|%d/%d|%s"):format(VERSION, msgType, i, total, part)
    if not transmit(msg, channel) then return false end
  end
  return true
end

-- Receive -------------------------------------------------------------

local function cleanSender(sender)
  if Ambiguate then
    local ok, name = pcall(Ambiguate, sender, "none")
    if ok and name then return name end
  end
  return (sender:match("^([^%-]+)")) or sender
end

local function dispatch(msgType, sender, payload)
  local list = Comm.handlers[msgType]
  if not list then return end
  for i = 1, #list do
    local ok, err = pcall(list[i], sender, payload)
    if not ok then geterrorhandler()(err) end
  end
end

local function onAddonMessage(prefix, text, _, sender)
  if Comm.IsSecretAny(prefix, text, sender) then return end
  if prefix ~= PREFIX or type(text) ~= "string" or type(sender) ~= "string" then return end
  sender = cleanSender(sender)
  if sender == "" or sender == UnitName("player") then return end

  local ver, msgType, rest = text:match("^([^|]*)|([^|]+)|(.*)$")
  if ver ~= VERSION then return end

  local seq, total, part = rest:match("^(%d+)/(%d+)|(.*)$")
  if not seq then
    if rest:find("|", 1, true) then return end -- a bare payload never contains "|"
    dispatch(msgType, sender, rest)
    return
  end
  seq, total = tonumber(seq), tonumber(total)
  if total < 1 or total > 999 or seq < 1 or seq > total then return end

  local key = sender .. "\0" .. msgType
  local p = Comm.partials[key]
  if not p or p.total ~= total then
    p = { total = total, parts = {}, count = 0 }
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
