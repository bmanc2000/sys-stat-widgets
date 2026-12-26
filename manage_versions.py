"""Hatch metadata hook: sets the package version from ``build_version``, which bump-my-version keeps current."""

from hatchling.metadata.plugin.interface import MetadataHookInterface

build_version = "1.0.3-dev0"


class DynamicVersionMetadataHook(MetadataHookInterface):
    def update(self, metadata):
        metadata["version"] = build_version
