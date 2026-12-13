"""What a declaration is, for whoever reads one: the core, the CLI and the app.

An experiment, an analysis or a driver is one frozen spec class, the same one the
manifest is read into; its parameters are ``ParamSpec`` objects, and ``resolve``,
``check_values`` and ``check_each`` are the one place the ``when`` of a parameter is
followed. This module is the public door: the core imports declarations from here and
from no other module of the SDK's inside. Standard library only.
"""

from nanoapp_sdk.declare.analysis import InputRun
from nanoapp_sdk.declare.params import (
    File,
    ParamSpec,
    check_each,
    check_value,
    check_values,
    file_name_problem,
    resolve,
)
from nanoapp_sdk.errors import ParameterError
from nanoapp_sdk.tooling.manifest import Manifest
from nanoapp_sdk.tooling.manifest_model import (
    AnalysisSpec,
    ChannelSpec,
    ColumnSpec,
    DriverSpec,
    ExperimentSpec,
    KindSpec,
    ManifestError,
    RoleSpec,
    RunsSpec,
    Spec,
    spec_from_data,
)

__all__ = [
    "AnalysisSpec",
    "ChannelSpec",
    "ColumnSpec",
    "DriverSpec",
    "ExperimentSpec",
    "File",
    "InputRun",
    "KindSpec",
    "Manifest",
    "ManifestError",
    "ParamSpec",
    "ParameterError",
    "RoleSpec",
    "RunsSpec",
    "Spec",
    "check_each",
    "check_value",
    "check_values",
    "file_name_problem",
    "resolve",
    "spec_from_data",
]
