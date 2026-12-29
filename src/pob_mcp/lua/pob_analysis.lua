-- pob-mcp analysis methods: what-if evaluation, optimizer candidates, rare
-- crafting, trade searches and character import.
--
-- What-if evaluation uses PoB's own calculator (calcsTab:GetMiscCalculator, the
-- one behind item tooltips and the node power report), so trying a change costs
-- one calculation pass instead of a full build save + reload.

local json, methods, getBuild, ensureBuildLoaded, refreshBuild, StatReader, checkConfig = ...

local isScalar = StatReader.isScalar
local lookupStat = StatReader.lookupStat

local function requireNode(id)
	local node = getBuild().spec.nodes[tonumber(id)]
	if not node then error("unknown node id " .. tostring(id), 0) end
	return node
end

-- Parsing item text is much slower than evaluating it, and searches try the same
-- items repeatedly. Bounded so a long session can't grow it forever.
local itemCache, itemCacheSize = { }, 0
local function parseItem(raw)
	local item = itemCache[raw]
	if not item then
		item = new("Item"):Item(raw)
		if not item.base then
			error("could not parse item text (unrecognised base type or format)", 0)
		end
		item:BuildModList()
		if itemCacheSize >= 3000 then
			itemCache, itemCacheSize = { }, 0
		end
		itemCache[raw] = item
		itemCacheSize = itemCacheSize + 1
	end
	return item
end

-- ===========================================================================
-- What-if evaluation
-- ===========================================================================

-- Travel nodes have no stats until an attribute is chosen, which allocating them
-- does implicitly. Evaluate a copy with the same choice so what-ifs match reality.
local function withAttribute(node, attribute)
	local build = getBuild()
	local treeNode = build.spec.tree.nodes[node.id]
	local index = build.spec:GetAttributeIndexForNodeId(node.id, attribute or "Strength")
	if index == 0 then return node end
	local copy = copyTableSafe(treeNode, true, true)
	build.spec:ReplaceNode(copy, copy.options[index])
	build.spec.tree:ProcessStats(copy)
	return copy
end

local function nodeOverride(candidate)
	local addNodes, removeNodes
	for _, id in ipairs(candidate.remove or { }) do
		local node = requireNode(id)
		if not node.alloc then error("node " .. id .. " is not allocated", 0) end
		removeNodes = removeNodes or { }
		for _, dep in ipairs(node.depends) do
			removeNodes[dep] = true
		end
	end
	for _, id in ipairs(candidate.add or { }) do
		local node = requireNode(id)
		if not node.alloc then
			if not node.path then error("node " .. id .. " is not reachable", 0) end
			if removeNodes and removeNodes[node.pathRoot] then
				error("node " .. id .. " is only reachable through a removed node", 0)
			end
			addNodes = addNodes or { }
			for _, pathNode in ipairs(node.path) do
				addNodes[pathNode.isAttribute and withAttribute(pathNode, candidate.attribute) or pathNode] = true
			end
		end
	end
	return addNodes, removeNodes
end

-- Applies the parts of a candidate that need the build edited in place, and
-- returns a function that puts everything back.
local function applyInPlace(candidate)
	local build = getBuild()
	local undo = { }
	-- Checked before anything is changed, so a mistake can't leave half a candidate applied.
	for var, value in pairs(candidate.config or { }) do checkConfig(var, value) end
	if candidate.gem then
		local change = candidate.gem
		local group = build.skillsTab.socketGroupList[tonumber(change.group)]
		if not group then error("unknown socket group index " .. tostring(change.group), 0) end
		local gemData = build.data.gems[change.gemId]
		if not gemData then error("unknown gem id " .. tostring(change.gemId), 0) end
		local index = tonumber(change.index) or #group.gemList + 1
		local old = group.gemList[index]
		group.gemList[index] = {
			nameSpec = "", gemId = change.gemId, enabled = true, count = 1,
			enableGlobal1 = true, enableGlobal2 = true, statSet = { }, statSetCalcs = { },
			level = tonumber(change.level) or gemData.naturalMaxLevel, quality = tonumber(change.quality) or 0,
		}
		undo[#undo + 1] = function()
			group.gemList[index] = old
			build.skillsTab:ProcessSocketGroup(group)
		end
		build.skillsTab:ProcessSocketGroup(group)
	end
	if candidate.config then
		local configTab = build.configTab
		local input = configTab.configSets[configTab.activeConfigSetId].input
		local old = { }
		for var, value in pairs(candidate.config) do
			old[#old + 1] = { var, input[var] }
			if value == json.null then value = nil end
			input[var] = value
		end
		undo[#undo + 1] = function()
			for _, entry in ipairs(old) do
				input[entry[1]] = entry[2]
			end
			configTab:BuildModList()
		end
		configTab:BuildModList()
	end
	return function()
		for i = #undo, 1, -1 do undo[i]() end
	end
end

-- Stats that only exist when PoB runs its (slow) EHP estimation.
local ehpStats = { TotalEHP = true, SecondMinimalMaximumHitTaken = true }
local function needsEHP(fields)
	for _, field in ipairs(fields) do
		if ehpStats[field] or field:find("MaximumHitTaken") or field:find("TakenHit") then return true end
	end
	return false
end

local function pickFields(output, fields)
	local stats = { }
	for _, field in ipairs(fields) do
		local value = lookupStat(output, field)
		if isScalar(value) then stats[field] = value end
	end
	return stats
end

local function evaluate(candidate, fields)
	local build = getBuild()
	local calcFunc = build.calcsTab:GetMiscCalculator()
	local useFullDPS = false
	for _, field in ipairs(fields) do
		if field == "FullDPS" or field == "FullDotDPS" then useFullDPS = true end
	end
	local override = { }
	override.addNodes, override.removeNodes = nodeOverride(candidate)
	if candidate.item then
		local slotName = candidate.item.slot
		if not build.itemsTab.slots[slotName] then error("unknown slot " .. tostring(slotName), 0) end
		override.repSlotName = slotName
		-- No text means "what if this slot were empty".
		local text = candidate.item.text
		if candidate.item.rare then text = methods.build_rare(candidate.item.rare).text end
		override.repItem = text and parseItem(text) or nil
	end
	local undo = applyInPlace(candidate)
	local ok, result = pcall(function()
		return pickFields(calcFunc(override, useFullDPS, nil, not needsEHP(fields)), fields)
	end)
	undo()
	if not ok then error(result, 0) end
	return result
end

-- candidates: list of { add = {nodeId...}, remove = {nodeId...}, item = { slot, text },
-- gem = { group, index, gemId, level, quality }, config = { var = value } }
methods.evaluate = function(params)
	ensureBuildLoaded()
	local results = json.array({ })
	for i, candidate in ipairs(params.candidates) do
		local ok, stats = pcall(evaluate, candidate, params.fields)
		results[i] = ok and { stats = stats } or { error = tostring(stats) }
	end
	return { baseline = evaluate({ }, params.fields), results = results }
end

-- ===========================================================================
-- Points
-- ===========================================================================

methods.point_budget = function()
	ensureBuildLoaded()
	local build = getBuild()
	local used, ascUsed, _, _, set1, set2, set3 = build.spec:CountAllocNodes()
	-- A weapon set point is paid once per node across sets (same rule as PoB's own display).
	local shared = set1 + set2 + set3 - math.max(set1, set2, set3)
	local extra = build.calcsTab.mainOutput.ExtraPoints or 0
	local quest = build.acts[build.maxActs].questPoints
	local available = build.characterLevel - 1 + quest + extra
	return {
		level = build.characterLevel, used = used - shared, available = available,
		remaining = available - (used - shared),
		ascendancyUsed = ascUsed, ascendancyRemaining = 8 - ascUsed,
		weaponSetUsed = json.array({ set1, set2, set3 }),
		weaponSetMax = build.maxWeaponSets + (build.calcsTab.mainOutput.PassivePointsToWeaponSetPoints or 0),
		note = "available assumes every campaign quest point has been collected",
	}
end

-- ===========================================================================
-- Optimizer candidates
-- ===========================================================================

methods.tree_candidates = function(params)
	ensureBuildLoaded()
	local build = getBuild()
	local radius = tonumber(params.radius) or 8
	local maxRemove = tonumber(params.maxRemove) or radius
	local additions, removals = json.array({ }), json.array({ })
	for id, node in pairs(build.spec.nodes) do
		local isTarget = node.type == "Notable" or node.type == "Keystone" or node.type == "Socket"
		if isTarget and not node.alloc and node.path and #node.path > 0 and #node.path <= radius
			and not node.isOnlyWeaponSet and not node.isMultipleChoiceOption then
			additions[#additions + 1] = {
				id = id, name = node.dn, type = node.type, cost = #node.path,
				ascendancy = node.ascendancyName ~= nil,
			}
		elseif node.alloc and not node.isFreeAllocate and node.type ~= "ClassStart" and node.type ~= "AscendClassStart"
			and #node.depends > 0 and #node.depends <= maxRemove then
			local names, hasSocket = { }, false
			for _, dep in ipairs(node.depends) do
				if dep.type == "Notable" or dep.type == "Keystone" then names[#names + 1] = dep.dn end
				hasSocket = hasSocket or dep.type == "Socket"
			end
			if not hasSocket then
				removals[#removals + 1] = {
					id = id, name = #names > 0 and table.concat(names, ", ") or node.dn,
					refund = #node.depends, ascendancy = node.ascendancyName ~= nil,
				}
			end
		end
	end
	table.sort(additions, function(a, b) return a.cost == b.cost and a.id < b.id or a.cost < b.cost end)
	table.sort(removals, function(a, b) return a.refund == b.refund and a.id < b.id or a.refund < b.refund end)
	return { additions = additions, removals = removals }
end

-- Every bundled unique, parsed once.
local parsedUniques
local function getUniques()
	if not parsedUniques then
		parsedUniques = { }
		for _, list in pairs(data.uniques) do
			for _, raw in ipairs(list) do
				local ok, item = pcall(function() return new("Item"):Item(raw) end)
				if ok and item.base then
					parsedUniques[#parsedUniques + 1] = { name = item.title or item.name, base = item.baseName, raw = raw, item = item }
				end
			end
		end
		table.sort(parsedUniques, function(a, b) return a.name < b.name end)
	end
	return parsedUniques
end

methods.list_uniques_for_slot = function(params)
	ensureBuildLoaded()
	local build = getBuild()
	if not params or not params.slot then error("params.slot is required", 0) end
	if not build.itemsTab.slots[params.slot] then error("unknown slot " .. tostring(params.slot), 0) end
	local maxLevel = tonumber(params.maxLevel)
	local query = params.query and params.query:lower()
	local limit = tonumber(params.limit) or 60
	local out, total = json.array({ }), 0
	for _, entry in ipairs(getUniques()) do
		local levelReq = entry.item.requirements and entry.item.requirements.level or 0
		if (not maxLevel or levelReq <= maxLevel) and (not query or entry.name:lower():find(query, 1, true))
			and build.itemsTab:IsItemValidForSlot(entry.item, params.slot) then
			total = total + 1
			if #out < limit then
				out[#out + 1] = { name = entry.name, base = entry.base, levelRequirement = levelReq, raw = entry.raw }
			end
		end
	end
	return { items = out, total = total }
end

-- Allocated tree sockets, which behave as slots named "Jewel <nodeId>".
methods.list_jewel_sockets = function()
	ensureBuildLoaded()
	local build = getBuild()
	local out = json.array({ })
	for nodeId, slot in pairs(build.itemsTab.sockets) do
		if build.spec.allocNodes[nodeId] then
			local item = build.itemsTab.items[slot.selItemId]
			out[#out + 1] = { slot = slot.slotName, nodeId = nodeId, itemName = item and item.name or json.null }
		end
	end
	table.sort(out, function(a, b) return a.nodeId < b.nodeId end)
	return { sockets = out }
end

-- ===========================================================================
-- Rare crafting
-- ===========================================================================

local function findBase(params)
	local build = getBuild()
	if params.base then
		if not data.itemBasesByName[params.base] then error("unknown item base " .. tostring(params.base) .. " (use list_item_bases)", 0) end
		return params.base
	end
	local slot = build.itemsTab.slots[params.slot]
	if not slot then error("unknown slot " .. tostring(params.slot), 0) end
	local item = build.itemsTab.items[slot.selItemId]
	if not item then error("slot " .. params.slot .. " is empty; pass a base name", 0) end
	return item.baseName
end

methods.list_bases = function(params)
	ensureBuildLoaded()
	local build = getBuild()
	local maxLevel = tonumber(params.maxLevel) or 100
	local out = json.array({ })
	if not build.itemsTab.slots[params.slot] then error("unknown slot " .. tostring(params.slot), 0) end
	local seen = { }
	for _, base in pairs(data.itemBases) do
		local level = base.req and base.req.level or 0
		if not base.hidden and not seen[base.name] and not base.tags.not_for_sale and level <= maxLevel then
			-- The slot check only reads these fields, so there's no need to parse an item per base.
			local item = { type = base.type, base = base, baseName = base.name, rarity = "RARE" }
			if build.itemsTab:IsItemValidForSlot(item, params.slot) then
				seen[base.name] = true
				out[#out + 1] = { name = base.name, type = base.type, subType = base.subType, level = level }
			end
		end
	end
	table.sort(out, function(a, b) return a.level == b.level and a.name < b.name or a.level > b.level end)
	return { bases = out }
end

-- The best tier of each affix group that can roll on a base at an item level.
methods.list_affixes = function(params)
	ensureBuildLoaded()
	local baseName = findBase(params)
	local itemLevel = tonumber(params.itemLevel) or 82
	local item = parseItem("Rarity: RARE\nAffix Check\n" .. baseName)
	local best = { }
	for modId, mod in pairs(item.affixes or { }) do
		if (mod.type == "Prefix" or mod.type == "Suffix") and mod.level <= itemLevel and item:GetModSpawnWeight(mod) > 0 then
			local key = mod.type .. "|" .. tostring(mod.group)
			-- Several distinct mods can share a group; keep the top tier of each wording.
			key = key .. "|" .. mod[1]:gsub("%([%d%.%-]+%)", "#"):gsub("[%d%.]+", "#")
			if not best[key] or mod.level > best[key].level then
				best[key] = { modId = modId, type = mod.type, group = mod.group, level = mod.level, name = mod.affix, lines = json.array({ unpack(mod) }) }
			end
		end
	end
	local out = json.array({ })
	for _, entry in pairs(best) do out[#out + 1] = entry end
	table.sort(out, function(a, b) return a.modId < b.modId end)
	local isJewel = item.type == "Jewel"
	return { base = baseName, itemLevel = itemLevel, maxPrefixes = isJewel and 2 or 3, maxSuffixes = isJewel and 2 or 3, affixes = out }
end

-- Builds item text for a rare with the given affixes. roll: 0 = worst, 1 = best.
methods.build_rare = function(params)
	ensureBuildLoaded()
	local build = getBuild()
	local baseName = findBase(params)
	local item = new("Item"):Item("Rarity: RARE\n" .. (params.name or "Crafted Rare") .. "\n" .. baseName)
	local base = item.base
	-- Keep the implicits and quality of the item being replaced if it has the same base.
	local slot = params.slot and build.itemsTab.slots[params.slot]
	local current = slot and build.itemsTab.items[slot.selItemId]
	if current and current.baseName == baseName then
		item.implicitModLines = copyTable(current.implicitModLines)
		item.quality = current.quality
	elseif base.implicit then
		item.implicitModLines = { }
		local index = 1
		for line in base.implicit:gmatch("[^\n]+") do
			item.implicitModLines[#item.implicitModLines + 1] = { line = line, range = 0.5, modTags = base.implicitModTypes and base.implicitModTypes[index] or { } }
			index = index + 1
		end
	end
	item.itemLevel = tonumber(params.itemLevel) or 82
	item.crafted = true
	item.affixLimit = item.type == "Jewel" and 4 or 6
	item.prefixes, item.suffixes = { }, { }
	for _, modId in ipairs(params.modIds) do
		local mod = item.affixes[modId]
		if not mod then error("affix " .. tostring(modId) .. " cannot roll on " .. baseName, 0) end
		local list = mod.type == "Prefix" and item.prefixes or item.suffixes
		if #list >= item.affixLimit / 2 then error("too many " .. mod.type:lower() .. "es", 0) end
		list[#list + 1] = { modId = modId, range = tonumber(params.roll) or 0.5 }
	end
	for _, list in ipairs({ item.prefixes, item.suffixes }) do
		for i = #list + 1, item.affixLimit / 2 do list[i] = { modId = "None" } end
	end
	item:Craft()
	return { text = item:BuildRaw(), base = baseName }
end

-- ===========================================================================
-- Trade search (generated locally; nothing is sent to the trade site)
-- ===========================================================================

local tradeGenerator, tradeGeneratorTab
methods.trade_query = function(params)
	ensureBuildLoaded()
	local build = getBuild()
	local slot = build.itemsTab.slots[params.slot]
	if not slot then error("unknown slot " .. tostring(params.slot), 0) end
	if tradeGeneratorTab ~= build.itemsTab then
		tradeGenerator = new("TradeQueryGenerator"):TradeQueryGenerator({ itemsTab = build.itemsTab })
		tradeGeneratorTab = build.itemsTab
	end
	tradeGenerator.tradeTypeIndex = params.instantBuyoutOnly and 1 or 2
	local query, queryError
	tradeGenerator.requesterContext = { }
	tradeGenerator.requesterCallback = function(_, result, errMsg)
		query, queryError = result, errMsg
	end
	tradeGenerator:StartQuery(slot, {
		statWeights = params.statWeights, jewelType = params.jewelType or "Base",
		includeCorrupted = params.includeCorrupted or false, includeMirrored = false,
		maxPrice = tonumber(params.maxPrice), maxPriceType = params.maxPriceCurrency,
		maxLevel = tonumber(params.maxLevel),
	})
	if not tradeGenerator.calcContext.co then
		error("PoB cannot generate a weighted search for slot " .. params.slot, 0)
	end
	while tradeGenerator.calcContext.co do
		local ok, err = coroutine.resume(tradeGenerator.calcContext.co, tradeGenerator)
		if not ok then
			tradeGenerator.calcContext.co = nil
			main:ClosePopup()
			error("weighted search failed: " .. tostring(err), 0)
		end
		if coroutine.status(tradeGenerator.calcContext.co) == "dead" then
			tradeGenerator.calcContext.co = nil
			tradeGenerator:FinishQuery()
		end
	end
	if queryError then error(queryError, 0) end
	-- Links carry the bare query, without the { query, sort } wrapper the search API takes.
	return { query = require("dkjson").encode(query), weightedMods = #query.stats[1].filters }
end

-- ===========================================================================
-- Character import (the JSON returned by GGG's character API)
-- ===========================================================================

methods.import_character = function(params)
	-- dkjson, not our codec: PoB expects absent keys rather than a null sentinel.
	local charData, _, err = require("dkjson").decode(params.json)
	if type(charData) ~= "table" then error("invalid character JSON: " .. tostring(err), 0) end
	charData = charData.character or charData
	if not charData.passives or not charData.equipment then
		error("not a character API response (expected 'passives' and 'equipment')", 0)
	end
	charData.jewels = charData.jewels or { }
	charData.skills = charData.skills or { }
	for _, key in ipairs({ "hashes", "specialisations", "skill_overrides", "jewel_data", "quest_stats" }) do
		charData.passives[key] = charData.passives[key] or { }
	end
	if params.newBuild ~= false then
		methods.new_build({ name = charData.name })
	end
	local importTab = getBuild().importTab
	importTab:ImportPassiveTreeAndJewels(charData)
	importTab:ImportItemsAndSkills(charData)
	refreshBuild()
	return { ok = true, name = charData.name, class = charData.class, level = charData.level, league = charData.league }
end

-- ===========================================================================
-- Character level
-- ===========================================================================

methods.set_level = function(params)
	ensureBuildLoaded()
	local level = tonumber(params and params.level)
	if not level or level < 1 or level > 100 then error("level must be between 1 and 100", 0) end
	local build = getBuild()
	build.characterLevel = math.floor(level)
	build.characterLevelAutoMode = false
	build.controls.characterLevel:SetText(build.characterLevel)
	build.configTab:BuildModList()
	refreshBuild()
	return { ok = true, level = build.characterLevel }
end
