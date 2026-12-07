"""单次验证范围内复用已核验原字节；没有跨次缓存，也不信任时间戳。"""
from __future__ import annotations

from collections.abc import Mapping
import os
from pathlib import Path
import re

from .hashes import IntegrityError,ensure_unique_paths,is_reparse_point,raw_sha256,resolve_inside,validate_relative_path


class VerificationCache:
    """每次 verify 必须新建；完整清单首尾各做一次真实读取。"""

    def __init__(self,root,verified_files=None,*,ignored_paths=()):
        if is_reparse_point(Path(root)):raise IntegrityError("verification root is a reparse point")
        self.root=Path(root).resolve(strict=True)
        if not self.root.is_dir():raise IntegrityError("verification root is not a directory")
        self._entries={};self._aliases={};self._closed=False;self._hashes=0
        self._manifest_paths=None;self._ignored=()
        if verified_files is not None:self.prime_manifest(verified_files,ignored_paths=ignored_paths)

    def _active(self):
        if self._closed:raise IntegrityError("verification scope is closed; create a fresh scope")

    def _key(self,relative):
        self._active();key=validate_relative_path(relative);alias=key.casefold()
        if alias in self._aliases and self._aliases[alias]!=key:raise IntegrityError("platform-alias verification path")
        self._aliases[alias]=key
        return key

    def _fresh(self,key):
        path=resolve_inside(self.root,key)
        if not path.is_file():raise IntegrityError("verification artifact is missing or not a file: "+key)
        size=path.stat().st_size;digest=raw_sha256(path);self._hashes+=1
        if path.stat().st_size!=size:raise IntegrityError("artifact size changed while hashing: "+key)
        return dict(path=key,sha256=digest,bytes=size,absolute_path=str(path))

    def verify(self,relative,expected_sha256=None,expected_bytes=None):
        """同一严格逻辑路径只读一次；任何相冲突的声明都拒绝。"""
        key=self._key(relative)
        if expected_sha256 is not None and (type(expected_sha256) is not str or not re.fullmatch("[0-9a-f]{64}",expected_sha256)):
            raise IntegrityError("invalid expected SHA256")
        if expected_bytes is not None and (type(expected_bytes) is not int or expected_bytes<0):raise IntegrityError("invalid expected byte length")
        row=self._entries.get(key)
        if row is None:
            row=self._fresh(key);self._entries[key]=row
        if expected_sha256 is not None and row["sha256"]!=expected_sha256:raise IntegrityError("conflicting or mismatched SHA256: "+key)
        if expected_bytes is not None and row["bytes"]!=expected_bytes:raise IntegrityError("conflicting or mismatched byte length: "+key)
        return dict(row)

    def resolve(self,relative):
        """给需要读取 JSON 的上层返回已核验路径，不接受绝对路径。"""
        return Path(self.verify(relative)["absolute_path"])

    def _file_set(self):
        names=[]
        for directory,dirs,files in os.walk(self.root,followlinks=False):
            for name in dirs:
                if is_reparse_point(Path(directory)/name):raise IntegrityError("verification tree contains a reparse directory")
            for name in files:
                path=Path(directory)/name
                if is_reparse_point(path) or not path.is_file():raise IntegrityError("verification tree contains a nonordinary file")
                names.append(path.relative_to(self.root).as_posix())
        return set(ensure_unique_paths(names))

    def _check_file_set(self):
        if self._manifest_paths is not None and self._file_set()!=self._manifest_paths|set(self._ignored):
            raise IntegrityError("fresh manifest file set does not match")

    def prime_manifest(self,files,*,ignored_paths=()):
        """用一次 fresh 全清单核验填充缓存；不接受未经读取的布尔证明。"""
        self._active()
        if self._manifest_paths is not None:raise IntegrityError("manifest already primed in this scope")
        if isinstance(files,Mapping):
            rows=[]
            for key,value in files.items():
                row=dict(value)
                if "path" in row and row["path"]!=key:raise IntegrityError("manifest map key/path conflict")
                row["path"]=key;rows.append(row)
        else:rows=[dict(row) for row in files]
        paths=ensure_unique_paths(row["path"] for row in rows);ignored=ensure_unique_paths(ignored_paths)
        ensure_unique_paths([*paths,*ignored])
        self._manifest_paths=set(paths);self._ignored=tuple(ignored)
        self._check_file_set()
        for row in rows:self.verify(row["path"],row["sha256"],row["bytes"])
        self._check_file_set()
        return self.statistics

    def fresh_recheck(self):
        """结尾再次 fresh 核验文件集、重解析点和全部原字节，然后关闭范围。"""
        self._active()
        try:
            self._check_file_set()
            for key,expected in self._entries.items():
                actual=self._fresh(key)
                if actual["sha256"]!=expected["sha256"] or actual["bytes"]!=expected["bytes"]:raise IntegrityError("artifact changed during verification: "+key)
            self._check_file_set()
            return self.statistics
        finally:self._closed=True

    def close(self):
        """独立记录校验结束后禁用此缓存；没有隐式复用或时间戳捷径。"""
        self._closed=True

    @property
    def statistics(self):
        return dict(unique_files_verified=len(self._entries),fresh_hashes=self._hashes,manifest_primed=self._manifest_paths is not None)
