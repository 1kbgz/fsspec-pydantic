from dataclasses import dataclass
from functools import partial
from pathlib import Path as BasePath
from typing import Annotated, Any, Literal, TypeAlias

from fsspec import get_fs_token_paths
from fsspec.implementations.local import AbstractFileSystem
from pydantic.annotated_handlers import GetCoreSchemaHandler
from pydantic.json_schema import GetJsonSchemaHandler, JsonSchemaValue
from pydantic_core import CoreSchema
from pydantic_core.core_schema import any_schema, no_info_after_validator_function, plain_serializer_function_ser_schema

__all__ = (
    "DirectoryPath",
    "FilePath",
    "FileSystem",
    "Path",
)


@dataclass
class FSSpecFilesystemType:
    @classmethod
    def __get_pydantic_core_schema__(cls, source: type[Any], handler: GetCoreSchemaHandler) -> CoreSchema:
        assert isinstance(source, type) and issubclass(source, AbstractFileSystem)
        return no_info_after_validator_function(
            cls._validate,
            any_schema(),
            serialization=plain_serializer_function_ser_schema(
                cls._serialize,
                info_arg=False,
                return_schema=any_schema(),
            ),
        )

    @classmethod
    def __get_pydantic_json_schema__(cls, core_schema: CoreSchema, handler: GetJsonSchemaHandler) -> JsonSchemaValue:
        field_schema = handler(core_schema)
        field_schema.update(format="fsspec-fs", type="string")
        return field_schema

    @staticmethod
    def _validate(value: AbstractFileSystem | str) -> AbstractFileSystem:
        if isinstance(value, AbstractFileSystem):
            return value
        fs, _, _ = get_fs_token_paths(value)
        return fs

    @staticmethod
    def _serialize(value: AbstractFileSystem) -> str:
        return value.unstrip_protocol("")


FileSystem: TypeAlias = Annotated[AbstractFileSystem, FSSpecFilesystemType]
PathType = Literal["fsspec-file", "fsspec-dir"]


@dataclass
class Path:
    fs: FileSystem
    path: BasePath
    type: PathType

    def __init__(self, fs: AbstractFileSystem | str, path: BasePath | None = None, type: PathType | None = None) -> None:
        if isinstance(fs, str):
            self.fs, _, paths = get_fs_token_paths(fs)
            self.path = BasePath(paths[0])
            if self.fs.isdir(paths[0]):
                self.type = "fsspec-dir"
            else:
                self.type = "fsspec-file"
        else:
            self.fs = fs
            if path is None:
                raise TypeError("path is required when fs is a filesystem instance")
            self.path = BasePath(path)
            self.type = type if type else "fsspec-dir" if fs.isdir(path) else "fsspec-file"

    def isdir(self) -> bool:
        return self.type == "fsspec-dir"

    def isfile(self) -> bool:
        return self.type == "fsspec-file"

    def resolve(self) -> "Path":
        return Path(fs=self.fs, path=self.path.resolve())

    def __repr__(self) -> str:
        return f"{'DirectoryPath' if self.type == 'fsspec-dir' else 'FilePath'}(fs={self.fs.unstrip_protocol('')}, path={self.path!s})"

    def __str__(self) -> str:
        return self.fs.unstrip_protocol(self.path.as_posix())

    def __hash__(self) -> int:
        return hash(str(self))

    def __lt__(self, other) -> bool:
        return str(self) < str(other)


@dataclass
class FSSpecPathType:
    path_type: PathType
    exists: bool = True

    def __get_pydantic_core_schema__(self, source: type[Any], handler: GetCoreSchemaHandler) -> CoreSchema:
        assert source is Path
        validate = (
            self._validate_dir if self.path_type == "fsspec-dir" else self._validate_file if self.path_type == "fsspec-file" else self._validate_any
        )
        return no_info_after_validator_function(
            partial(validate, _raise=self.exists),
            any_schema(),
            serialization=plain_serializer_function_ser_schema(
                self._serialize,
                info_arg=False,
                return_schema=any_schema(),
            ),
        )

    def __get_pydantic_json_schema__(self, core_schema: CoreSchema, handler: GetJsonSchemaHandler) -> JsonSchemaValue:
        field_schema = handler(core_schema)
        format_conversion = {"fsspec-file": "file-path", "fsspec-dir": "directory-path"}
        field_schema.update(format=format_conversion[self.path_type] if self.exists else "path", type="string")
        return field_schema

    @staticmethod
    def _validate_dir(value: str, _raise: bool = True) -> "Path":
        if isinstance(value, Path):
            if value.type != "fsspec-dir" and _raise:
                raise ValueError("Not a dir")
            return value
        fs, _, paths = get_fs_token_paths(value)
        if _raise and not fs.isdir(paths[0]):
            raise ValueError("Not a dir")
        return Path(fs, BasePath(paths[0]), "fsspec-dir")

    @staticmethod
    def _validate_file(value: str, _raise: bool = True) -> "Path":
        if isinstance(value, Path):
            if value.type != "fsspec-file" and _raise:
                raise ValueError("Not a file")
            return value
        fs, _, paths = get_fs_token_paths(value)
        if _raise and not fs.isfile(paths[0]):
            raise ValueError("Not a file")
        return Path(fs, BasePath(paths[0]), "fsspec-file")

    @staticmethod
    def _validate_any(value: str, _raise: bool = True) -> "Path":
        if isinstance(value, Path):
            if value.type not in ("fsspec-file", "fsspec-dir") and _raise:
                raise ValueError("Not a file/dir")
            return value
        fs, _, paths = get_fs_token_paths(value)
        return Path(fs, BasePath(paths[0]), "fsspec-file" if fs.isfile(paths[0]) else "fsspec-dir")

    @staticmethod
    def _serialize(value: "Path") -> str:
        return str(value)


FilePath: TypeAlias = Annotated[Path, FSSpecPathType(path_type="fsspec-file")]
DirectoryPath: TypeAlias = Annotated[Path, FSSpecPathType(path_type="fsspec-dir")]
