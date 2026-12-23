import type {
  components as OpenApiComponents,
  paths as OpenApiPaths,
} from "./generated/openapi";

export type ApiPaths = OpenApiPaths;
export type ApiPath = keyof ApiPaths;
export type ApiComponents = OpenApiComponents;
export type ApiSchemas = ApiComponents["schemas"];
export type ApiSchema<Name extends keyof ApiSchemas> = ApiSchemas[Name];
