local runtime = dofile(app.params.library)
local request = runtime.input
local sprite = runtime.open_source()
local atlas = runtime.blank(request.layout.width, request.layout.height)
for index, entry in ipairs(request.spec.entries) do
  local selected = {}
  for _, id in ipairs(entry.layer_ids) do selected[id] = true end
  for _, layer in ipairs(sprite.layers) do layer.isVisible = selected[layer.name] == true end
  local composite = runtime.blank(sprite.width, sprite.height)
  composite:drawSprite(sprite, 1)
  local crop = entry.crop
  local region = Image(composite, Rectangle(crop.x, crop.y, crop.width, crop.height))
  local placement = request.layout.entries[index].rect
  atlas:drawImage(region, Point(placement.x, placement.y), 255, BlendMode.NORMAL)
end
atlas:saveAs(request.job .. "/atlas.png")
sprite:close()
runtime.finish({width=request.layout.width, height=request.layout.height})
