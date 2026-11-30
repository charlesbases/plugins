local runtime = dofile(app.params.library)
local request = runtime.input
local sprite = runtime.open_source()
local result = {width=sprite.width, height=sprite.height, frames=#sprite.frames, layers={}}
for index, layer in ipairs(sprite.layers) do
  assert(layer.isImage and not layer.isGroup and not layer.isTilemap, "Unsupported layer type")
  local cel = layer:cel(1)
  local image = runtime.blank(sprite.width, sprite.height)
  local metadata = {name=layer.name, index=index, opacity=layer.opacity,
                    normal_blend=layer.blendMode == BlendMode.NORMAL, visible=layer.isVisible,
                    background=layer.isBackground, cel_count=#layer.cels, cel_present=cel ~= nil,
                    x=0, y=0, cel_width=0, cel_height=0, cel_opacity=255, z_index=0}
  if cel then
    metadata.x = cel.position.x
    metadata.y = cel.position.y
    metadata.cel_width = cel.image.width
    metadata.cel_height = cel.image.height
    metadata.cel_opacity = cel.opacity
    metadata.z_index = cel.zIndex
    -- 复制实际 RGBA，不通过混合把隐藏的透明色或半透明错误归一化。
    for pixel in cel.image:pixels() do
      local x = pixel.x + cel.position.x
      local y = pixel.y + cel.position.y
      assert(x >= 0 and y >= 0 and x < sprite.width and y < sprite.height, "Cel extends beyond canvas")
      image:drawPixel(x, y, pixel())
    end
  end
  metadata.file = "layer-" .. index .. ".png"
  image:saveAs(request.job .. "/" .. metadata.file)
  table.insert(result.layers, metadata)
end
local composition = runtime.blank(sprite.width, sprite.height)
composition:drawSprite(sprite, 1)
composition:saveAs(request.job .. "/composite.png")
sprite:close()
runtime.finish(result)
