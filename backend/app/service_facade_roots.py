from __future__ import annotations

from .dtos.relink import RelinkCandidateDto, RelinkLocatedRootResult, RelinkScanResult
from .dtos.root import DirectoryListingDto, DirectoryPickDto, RootAvailabilityDto, RootRecordDto, RootRemoveResultDto, RootTreeItem
from .domains.relink.relink_service import (
    accept_relink_candidate as relink_accept_candidate,
    create_filename_relink_candidates as relink_create_filename_candidates,
    create_hash_relink_candidates as relink_create_hash_candidates,
    list_relink_candidates as relink_list_candidates,
    locate_root as relink_locate_root,
    reject_relink_candidate as relink_reject_candidate,
)


class ArchiveServiceRootsFacadeMixin:
    def root_service(self):
        return self._root_service()

    def add_root(self, path: str) -> RootRecordDto:
        return self._root_service().add_root(path)

    def list_roots(self) -> list[RootRecordDto]:
        return self._root_service().list_roots()

    def list_root_tree(self, media_types: list[str] | None = None) -> list[RootTreeItem]:
        return self._root_service().list_root_tree(media_types)

    def _ensure_asset_folder_index(self, conn, root_id: str, signature: tuple[int, str | None]) -> None:
        return self._root_service().ensure_asset_folder_index(conn, root_id, signature)

    def refresh_root_availability(self) -> RootAvailabilityDto:
        return self._root_service().refresh_root_availability()

    def locate_root(self, root_id: str, new_path: str, auto_update_children: bool = True) -> RelinkLocatedRootResult:
        with self._lock:
            return relink_locate_root(
                settings=self.settings,
                conn=self.require_conn(),
                root_id=root_id,
                new_path=new_path,
                auto_update_children=auto_update_children,
            )

    def create_filename_relink_candidates(
        self,
        *,
        root_id: str,
        search_path: str,
        folder_path: str | None = None,
    ) -> RelinkScanResult:
        with self._lock:
            return relink_create_filename_candidates(
                conn=self.require_conn(),
                root_id=root_id,
                search_path=search_path,
                folder_path=folder_path,
            )

    def create_hash_relink_candidates(
        self,
        *,
        root_id: str,
        search_path: str,
        algorithm: str = "xxhash64",
        folder_path: str | None = None,
    ) -> RelinkScanResult:
        with self._lock:
            return relink_create_hash_candidates(
                settings=self.settings,
                conn=self.require_conn(),
                root_id=root_id,
                search_path=search_path,
                algorithm=algorithm,
                folder_path=folder_path,
            )

    def list_relink_candidates(self, root_id: str | None = None, status: str = "pending") -> list[RelinkCandidateDto]:
        return relink_list_candidates(self.require_conn(), root_id=root_id, status=status)

    def accept_relink_candidate(self, candidate_id: str) -> RelinkCandidateDto:
        with self._lock:
            return relink_accept_candidate(self.require_conn(), candidate_id)

    def reject_relink_candidate(self, candidate_id: str) -> RelinkCandidateDto:
        with self._lock:
            return relink_reject_candidate(self.require_conn(), candidate_id)

    def remove_root(self, root_id: str, purge_generated: bool = False) -> RootRemoveResultDto:
        return self._root_service().remove_root(root_id, purge_generated)

    def list_directories(self, path: str | None = None) -> DirectoryListingDto:
        return self._root_service().list_directories(path)

    def pick_directory(self, initial_path: str | None = None) -> DirectoryPickDto:
        return self._root_service().pick_directory(initial_path)
