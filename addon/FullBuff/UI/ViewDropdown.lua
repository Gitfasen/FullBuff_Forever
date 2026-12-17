local _, ns = ...

-- "View" selector in the popover header: My set + FullBuff group members (+ group members
-- without the addon, greyed out). Create() returns nil when the dropdown template is
-- unavailable; the popover then falls back to a cycling button.
-- getView() -> current view name (nil = own), setView(name|nil) switches it.
ns.UI = ns.UI or {}
local ViewDropdown = {}
ns.UI.ViewDropdown = ViewDropdown

local function generate(get, set)
  return function(_, root)
    if root.CreateTitle then root:CreateTitle(ns.L.VIEW_LABEL) end
    root:CreateRadio(ns.L.VIEW_MY_SET, function() return get() == nil end, function() set(nil) end)
    for _, v in ipairs(ns.ViewModel:Views()) do
      local el = root:CreateRadio(v.text,
        function(n) return get() == n end,
        function(n) set(n) end, v.name)
      if not v.enabled and el and el.SetEnabled then pcall(el.SetEnabled, el, false) end
    end
  end
end

function ViewDropdown.Create(parent, width, get, set)
  local ok, dd = pcall(CreateFrame, "DropdownButton", nil, parent, "WowStyle1DropdownTemplate")
  if not ok or not dd or type(dd.SetupMenu) ~= "function" then return nil end
  if width and dd.SetWidth then dd:SetWidth(width) end
  if not pcall(dd.SetupMenu, dd, generate(get, set)) then return nil end
  return dd
end

function ViewDropdown.Refresh(dd)
  if dd and dd.GenerateMenu then pcall(dd.GenerateMenu, dd) end
end
