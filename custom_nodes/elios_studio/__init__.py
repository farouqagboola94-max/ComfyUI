"""
Elios Studio: a small custom node package that saves generated images and
videos into a date/project-organized library inside the ComfyUI output
folder, and exposes that library through an HTTP endpoint and a sidebar
panel so everything you generate stays browsable inside ComfyUI itself.
"""
import json
import os
import time
import uuid

from typing_extensions import override

import folder_paths
from comfy.cli_args import args
from comfy_api.latest import ComfyExtension, Input, Types, io, ui

WEB_DIRECTORY = "./web"

LIBRARY_DIR_NAME = "elios_studio"
MANIFEST_FILENAME = "library.json"


def _library_dir() -> str:
    path = os.path.join(folder_paths.get_output_directory(), LIBRARY_DIR_NAME)
    os.makedirs(path, exist_ok=True)
    return path


def _manifest_path() -> str:
    return os.path.join(_library_dir(), MANIFEST_FILENAME)


def _load_manifest() -> list[dict]:
    manifest_path = _manifest_path()
    if not os.path.exists(manifest_path):
        return []
    try:
        with open(manifest_path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return []


def _append_library_entries(entries: list[dict]) -> None:
    data = _load_manifest()
    data.extend(entries)
    with open(_manifest_path(), "w", encoding="utf-8") as f:
        json.dump(data, f)


def _make_entry(media_type: str, project: str, result: ui.SavedResult) -> dict:
    return {
        "id": uuid.uuid4().hex,
        "type": media_type,
        "project": project,
        "filename": result.filename,
        "subfolder": result.subfolder,
        "folder_type": result.type.value,
        "created_at": time.time(),
    }


def _sanitize_project(project: str) -> str:
    project = "".join(c for c in project.strip() if c.isalnum() or c in ("-", "_")) or "default"
    return project


class EliosStudioSaveImage(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return io.Schema(
            node_id="EliosStudioSaveImage",
            display_name="Elios Studio: Save Image",
            category="Elios Studio",
            description="Saves images into a date-organized Elios Studio library so they show up in the Elios Studio panel.",
            search_aliases=["elios", "studio save", "save to library"],
            inputs=[
                io.Image.Input("images", tooltip="The images to save."),
                io.String.Input("project", default="default", tooltip="Groups saved outputs together in the Elios Studio library."),
                io.String.Input("filename_prefix", default="ComfyUI", tooltip="Prefix for the saved filenames."),
            ],
            hidden=[io.Hidden.prompt, io.Hidden.extra_pnginfo],
            is_output_node=True,
            outputs=[io.Image.Output(display_name="images")],
        )

    @classmethod
    def execute(cls, images, project: str, filename_prefix: str) -> io.NodeOutput:
        project = _sanitize_project(project)
        prefix = f"{LIBRARY_DIR_NAME}/{project}/%year%-%month%-%day%/{filename_prefix}"
        results = ui.ImageSaveHelper.save_images(
            images,
            filename_prefix=prefix,
            folder_type=io.FolderType.output,
            cls=cls,
        )
        _append_library_entries([_make_entry("image", project, r) for r in results])
        return io.NodeOutput(images, ui=ui.SavedImages(results))


class EliosStudioSaveVideo(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return io.Schema(
            node_id="EliosStudioSaveVideo",
            display_name="Elios Studio: Save Video",
            category="Elios Studio",
            description="Saves a video into a date-organized Elios Studio library so it shows up in the Elios Studio panel.",
            search_aliases=["elios", "studio save video", "save to library"],
            inputs=[
                io.Video.Input("video", tooltip="The video to save."),
                io.String.Input("project", default="default", tooltip="Groups saved outputs together in the Elios Studio library."),
                io.String.Input("filename_prefix", default="ComfyUI", tooltip="Prefix for the saved filename."),
                io.Combo.Input("format", options=Types.VideoContainer.as_input(), default="auto", tooltip="The format to save the video as."),
                io.Combo.Input("codec", options=Types.VideoCodec.as_input(), default="auto", tooltip="The codec to use for the video."),
            ],
            hidden=[io.Hidden.prompt, io.Hidden.extra_pnginfo],
            is_output_node=True,
            outputs=[io.Video.Output("video")],
        )

    @classmethod
    def execute(cls, video: Input.Video, project: str, filename_prefix: str, format: str, codec) -> io.NodeOutput:
        project = _sanitize_project(project)
        prefix = f"{LIBRARY_DIR_NAME}/{project}/%year%-%month%-%day%/{filename_prefix}"
        width, height = video.get_dimensions()
        full_output_folder, filename, counter, subfolder, _ = folder_paths.get_save_image_path(
            prefix,
            folder_paths.get_output_directory(),
            width,
            height,
        )

        saved_metadata = None
        if not args.disable_metadata:
            metadata = {}
            if cls.hidden.extra_pnginfo is not None:
                metadata.update(cls.hidden.extra_pnginfo)
            if cls.hidden.prompt is not None:
                metadata["prompt"] = cls.hidden.prompt
            if len(metadata) > 0:
                saved_metadata = metadata

        file = f"{filename}_{counter:05}_.{Types.VideoContainer.get_extension(format)}"
        video.save_to(
            os.path.join(full_output_folder, file),
            format=Types.VideoContainer(format),
            codec=codec,
            metadata=saved_metadata,
        )

        result = ui.SavedResult(file, subfolder, io.FolderType.output)
        _append_library_entries([_make_entry("video", project, result)])
        return io.NodeOutput(video, ui=ui.PreviewVideo([result]))


def _register_routes():
    from aiohttp import web
    from server import PromptServer

    routes = PromptServer.instance.routes

    @routes.get("/elios_studio/library")
    async def get_library(request):
        project = request.rel_url.query.get("project")
        try:
            limit = int(request.rel_url.query.get("limit", "100"))
        except ValueError:
            limit = 100
        limit = max(1, min(limit, 500))

        entries = _load_manifest()
        if project:
            entries = [e for e in entries if e.get("project") == project]
        entries.sort(key=lambda e: e.get("created_at", 0), reverse=True)
        return web.json_response(entries[:limit])

    @routes.get("/elios_studio/projects")
    async def get_projects(request):
        entries = _load_manifest()
        projects = sorted({e.get("project", "default") for e in entries})
        return web.json_response(projects)


_register_routes()


class EliosStudioExtension(ComfyExtension):
    @override
    async def get_node_list(self) -> list[type[io.ComfyNode]]:
        return [
            EliosStudioSaveImage,
            EliosStudioSaveVideo,
        ]


async def comfy_entrypoint() -> EliosStudioExtension:
    return EliosStudioExtension()
