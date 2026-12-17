# Task 5 report

Shift+click search in UI/ItemSearch.lua (commit 4fe940e).

## Fix round 1
- AH search requires a visible SearchBar (tries AuctionHouseFrame:SetDisplayMode(Buy) via pcall when hidden, else falls to chat); classic requires visible BrowseName.
- pending is now a set of item ids; no second RequestLoadItemDataByID while pending; routes once.
- Removed AuctionatorShoppingTabFrame.

pytest tests/lua -q: 374 passed in 6.45s
