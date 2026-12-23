import { queryString, request } from "../../api/client";
import {
  toImageClusterActionBatch,
  toImageClusterBulkDecisionRequest,
  toImageClusterCreateRequest,
  toImageClusterDecisionRequest,
  toImageClusterDecisionResponse,
  toImageClusterExplanation,
  toImageClusterGroup,
  toImageClusterGroupPage,
  toImageClusterJob,
  toImageClusterRefreshRequest,
  toImageClusterRefreshResponse,
  toImageClusterResult,
  toImageClusterRun,
  toImageClusterRunGroups,
  toImageClusterSaveCollectionRequest,
  toImageClusterTagGroupRequest,
} from "./adapters";
import type {
  ImageClusterCreatePayload,
  ImageClusterDecision,
  ImageClusterRefreshMode,
  ImageClusterSaveCollectionPayload,
  ImageClusterTagGroupPayload,
} from "./models";
import type {
  WireImageClusterBulkAction,
  WireImageClusterDecisionResponse,
  WireImageClusterExplanation,
  WireImageClusterGroup,
  WireImageClusterGroupPage,
  WireImageClusterJob,
  WireImageClusterRefreshResponse,
  WireImageClusterResult,
  WireImageClusterRun,
  WireImageClusterRunGroups,
} from "./wire";

export const imageClustersApi = {
  createJob: (payload: ImageClusterCreatePayload) =>
    request<WireImageClusterJob>("/api/image-clusters/jobs", {
      method: "POST",
      body: JSON.stringify(toImageClusterCreateRequest(payload)),
    }).then(toImageClusterJob),
  getJob: (jobId: string) =>
    request<WireImageClusterResult>(`/api/image-clusters/jobs/${jobId}`).then(toImageClusterResult),
  getGroup: (jobId: string, clusterId: string, page = 1, pageSize = 80) =>
    request<WireImageClusterGroupPage>(
      `/api/image-clusters/jobs/${jobId}/clusters/${clusterId}${queryString({ page, page_size: pageSize })}`,
    ).then(toImageClusterGroupPage),
  getSingletons: (jobId: string, page = 1, pageSize = 80) =>
    request<WireImageClusterGroupPage>(
      `/api/image-clusters/jobs/${jobId}/singletons${queryString({ page, page_size: pageSize })}`,
    ).then(toImageClusterGroupPage),
  getRun: (runId: string) =>
    request<WireImageClusterRun>(`/api/image-clusters/runs/${runId}`).then(toImageClusterRun),
  listRunGroups: (runId: string, params: { status?: string; page?: number; page_size?: number } = {}) =>
    request<WireImageClusterRunGroups>(
      `/api/image-clusters/runs/${runId}/groups${queryString(params)}`,
    ).then(toImageClusterRunGroups),
  getGroupDetail: (runId: string, groupId: string) =>
    request<WireImageClusterGroup>(`/api/image-clusters/runs/${runId}/groups/${groupId}`).then(toImageClusterGroup),
  getGroupExplanation: (runId: string, groupId: string) =>
    request<WireImageClusterExplanation>(
      `/api/image-clusters/runs/${runId}/groups/${groupId}/explanation`,
    ).then(toImageClusterExplanation),
  setGroupDecision: (
    runId: string,
    groupId: string,
    decision: ImageClusterDecision,
    payload: Record<string, unknown> = {},
  ) =>
    request<WireImageClusterDecisionResponse>(
      `/api/image-clusters/runs/${runId}/groups/${groupId}/decisions`,
      {
        method: "POST",
        body: JSON.stringify(toImageClusterDecisionRequest(decision, payload)),
      },
    ).then(toImageClusterDecisionResponse),
  bulkGroupDecisions: (
    runId: string,
    groupIds: string[],
    decision: ImageClusterDecision,
    payload: Record<string, unknown> = {},
  ) =>
    request<WireImageClusterBulkAction>(`/api/image-clusters/runs/${runId}/groups/bulk-decisions`, {
      method: "POST",
      body: JSON.stringify(toImageClusterBulkDecisionRequest(groupIds, decision, payload)),
    }).then(toImageClusterActionBatch),
  saveGroupCollection: (runId: string, groupId: string, payload: ImageClusterSaveCollectionPayload) =>
    request<WireImageClusterBulkAction>(
      `/api/image-clusters/runs/${runId}/groups/${groupId}/save-collection`,
      {
        method: "POST",
        body: JSON.stringify(toImageClusterSaveCollectionRequest(payload)),
      },
    ).then(toImageClusterActionBatch),
  tagGroup: (runId: string, groupId: string, payload: ImageClusterTagGroupPayload) =>
    request<WireImageClusterBulkAction>(`/api/image-clusters/runs/${runId}/groups/${groupId}/tags`, {
      method: "POST",
      body: JSON.stringify(toImageClusterTagGroupRequest(payload)),
    }).then(toImageClusterActionBatch),
  refreshRun: (runId: string, mode: ImageClusterRefreshMode = "incremental") =>
    request<WireImageClusterRefreshResponse>(`/api/image-clusters/runs/${runId}/refresh`, {
      method: "POST",
      body: JSON.stringify(toImageClusterRefreshRequest(mode)),
    }).then(toImageClusterRefreshResponse),
};
