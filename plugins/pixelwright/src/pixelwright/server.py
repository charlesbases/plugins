"""Official MCP SDK stdio tools; domain decisions remain in workflow.py."""

import json
import logging
import sys
from pathlib import Path
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.types import CallToolResult, ImageContent, TextContent
from pydantic import Field, StrictBool, StrictFloat, StrictStr

from . import __version__, workflow
from .contracts import AssetConfig, AtlasSpec, LayerPlan, PixelwrightError, Rect, RequirementCheck, Revision, Target
from .storage import PLUGIN_ROOT

Result = Annotated[CallToolResult, dict[str, Any]]
PathArgument = Annotated[StrictStr, Field(description="Native absolute path. Never inferred from the plugin process working directory.")]
Role = Annotated[StrictStr, Field(min_length=1, max_length=256, description="Host agent/session audit label; not an authenticated identity.")]


def _result(value: dict) -> CallToolResult:
    encoded = value.pop("image_base64", None)
    content = [TextContent(text=json.dumps(value, ensure_ascii=False))]
    if encoded:
        content.append(ImageContent(data=encoded, mimeType="image/png"))
    return CallToolResult(content=content, structuredContent=value, isError=not value.get("ok", False))


def _invoke(function, *args, **kwargs) -> CallToolResult:
    try:
        return _result(function(*args, **kwargs))
    except PixelwrightError as exc:
        return _result(exc.result())
    except (OSError, ValueError, KeyError) as exc:
        return _result(PixelwrightError("tool_error", f"Operation could not complete: {exc}").result())


async def _strict_arguments(context, call_next):
    # SDK 负责协议；此中间件仅补充本插件“不忽略未知字段”的输入边界。
    if context.method == "tools/call" and isinstance(context.params, dict):
        name = context.params.get("name")
        arguments = context.params.get("arguments", {})
        if isinstance(arguments, dict):
            for tool in await server.list_tools():
                if tool.name != name:
                    continue
                unknown = set(arguments) - set(tool.input_schema.get("properties", {}))
                if unknown:
                    return _result(PixelwrightError("plan_invalid", f"Unsupported tool arguments: {sorted(unknown)}").result())
                break
    return await call_next(context)


server = MCPServer("pixelwright", version=__version__, log_level="WARNING", middleware=[_strict_arguments],
                   instructions="Read pixelwright://contract. Plan complete pixels before drawing. Use independent host agents for verification and visual review. Pass explicit project resource paths; retain one multi-layer ASE master.")


@server.tool()
def doctor(asset_path: PathArgument | None = None, aseprite_path: PathArgument | None = None,
           project_root: PathArgument | None = None) -> Result:
    """Use the game's absolute project_root on first use to prepare its .venv. Standalone checks dependencies and the Aseprite file. With asset_path, verify its recorded executable and profile. Do not combine asset_path and aseprite_path."""
    if project_root is not None and (not Path(project_root).is_absolute() or
                                     Path(sys.prefix).resolve() != (Path(project_root).resolve() / ".venv")):
        return _result(PixelwrightError("path_error", "Use the packaged project launcher to prepare this game's .venv.").result())
    return _invoke(workflow.doctor, asset_path, aseprite_path)


@server.tool()
def create_asset(project_root: PathArgument, resource_dir: Annotated[StrictStr, Field(description="Existing invoking-project resource convention, relative to project_root or absolute beneath it.")],
                 asset_name: StrictStr, config: AssetConfig, planner_id: Role, aseprite_path: PathArgument | None = None) -> Result:
    """Create an unoccupied owned resource directory and freeze native canvas, palette, layer order, requirements and guides. Optional aseprite_path binds an existing absolute executable before resource writes. Does not draw or copy the binary."""
    return _invoke(workflow.create_asset, project_root, resource_dir, asset_name, config, planner_id, aseprite_path)


@server.tool()
def submit_plan(asset_path: PathArgument, planner_id: Role, plan: LayerPlan | None = None, plan_file: PathArgument | None = None,
                revision: Revision | None = None, geometry_reason: StrictStr | None = None) -> Result:
    """Freeze complete native RLE for ONLY the next layer or a bounded accepted-layer revision. Supply exactly one inline plan or resource-contained JSON plan_file. Unknown fields, omitted pixels and out-of-rectangle edits fail."""
    return _invoke(workflow.submit_plan, asset_path, planner_id, plan, plan_file, revision, geometry_reason)


@server.tool()
def render_layer(asset_path: PathArgument, implementer_id: Role) -> Result:
    """Use fixed Aseprite Lua to blank-paint the frozen plan into one multi-layer candidate; never infer pixels, scale or use generative images. Rerender invalidates prior candidate evidence."""
    return _invoke(workflow.render_layer, asset_path, implementer_id)


@server.tool()
def verify(asset_path: PathArgument, target: Target, verifier_id: Role) -> Result:
    """Independently decode plan pixels in Python and inspect actual ASE layers/cels/composite, or verify every atlas pixel and metadata. Mechanical passing never grants visual approval."""
    return _invoke(workflow.verify, asset_path, target, verifier_id)


@server.tool()
def review(asset_path: PathArgument, target: Target, reviewer_id: Role, verdict: Literal["accept", "reject"],
           observations: Annotated[StrictStr, Field(min_length=1)], requirement_checks: list[RequirementCheck],
           clean_viewed: StrictBool, native_viewed: StrictBool, independent_session: Role) -> Result:
    """Record an independent visual verdict bound to current fingerprints and all relevant requirements. View clean composition then native details. Composite acceptance commits; atlas acceptance publishes. Role strings are audit labels, not isolation."""
    return _invoke(workflow.review, asset_path, target, reviewer_id, verdict, observations, requirement_checks,
                   clean_viewed, native_viewed, independent_session)


@server.tool()
def compose(asset_path: PathArgument) -> Result:
    """Reopen the layer-reviewed multi-layer candidate for composition. Requires passing mechanical and visual layer evidence; does not advance to the next layer until composite verify/review."""
    return _invoke(workflow.compose, asset_path)


@server.tool()
def export_atlas(asset_path: PathArgument, spec: AtlasSpec, implementer_id: Role) -> Result:
    """Build native PNG and metadata with Aseprite from all accepted source layers: named subsets, crops, anchors, state/direction labels and deterministic shelves. No rotation or scaling. Requires atlas verify/review to publish."""
    return _invoke(workflow.export_atlas, asset_path, spec, implementer_id)


@server.tool()
def status(asset_path: PathArgument) -> Result:
    """Read phase, required next action, error, identities/evidence summaries, lock and current fingerprints. Report inconsistent or interrupted states without advancing."""
    return _invoke(workflow.status, asset_path)


@server.tool()
def preview(asset_path: PathArgument, target: Target, crop: Rect | None = None,
            scale: Annotated[StrictFloat, Field(gt=0, le=16)] = 1.0, include_image: StrictBool = False) -> Result:
    """Read current owned layer/composite/atlas image and native metadata. Optional image content is <=500 KB; crops and nearest-neighbor scaling are labeled diagnostic. Never alter source pixels."""
    return _invoke(workflow.preview, asset_path, target, crop, scale, include_image)


@server.resource("pixelwright://contract", mime_type="text/markdown")
def contract() -> str:
    return (PLUGIN_ROOT / "skills" / "pixelwright" / "references" / "spec.md").read_text(encoding="utf-8")


def main() -> None:
    logging.basicConfig(stream=sys.stderr, level=logging.WARNING)
    server.run(transport="stdio")


if __name__ == "__main__":
    main()
