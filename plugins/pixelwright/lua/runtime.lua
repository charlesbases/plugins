-- 只由固定 Python 入口提供路径；调用方不能传入 Lua 程序。
local runtime = {}
local input_file = assert(io.open(app.params.input, "rb"))
runtime.input = json.decode(input_file:read("*a"))
input_file:close()
local function normalized(path)
  local value = path:gsub("\\", "/"):gsub("/+$", "")
  if app.os.name == "Windows" then value = value:lower() end
  return value
end
assert(normalized(app.fs.userConfigPath) == normalized(runtime.input.profile),
       "Aseprite userConfigPath is outside this asset job")

function runtime.finish(result)
  result.ok = true
  result.user_config_path = app.fs.userConfigPath
  result.aseprite_version = tostring(app.version)
  result.api_version = app.apiVersion
  local output = assert(io.open(runtime.input.job .. "/result.json", "wb"))
  output:write(json.encode(result))
  output:close()
end

function runtime.open_source()
  local sprite = assert(app.open(runtime.input.source), "Cannot open source ASE")
  assert(sprite.colorMode == ColorMode.RGB, "Only native RGBA sprites are supported")
  assert(#sprite.frames == 1, "Only static one-frame assets are supported")
  return sprite
end

function runtime.blank(width, height)
  local image = Image(width, height, ColorMode.RGB)
  image:clear(app.pixelColor.rgba(0, 0, 0, 0))
  return image
end

return runtime
